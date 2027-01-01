"""Associate entire drawn strands with existing 3-D bundles before moving geometry."""

import base64
import json
import zlib
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from ..geometry import basis
from ..hair.rays import first_depth, foreground, ray_directions
from ..reconstruction_check import measure_order, recover
from ..reconstruction_data import manifest
from ..serialization import b64
from ..strand_cards import resample
from ..validation import fields, positive, require, vec

N = 33
OPTIONS = (
    "id [source drawings | parts cameras center_mm curves marks mapping tracks] "
    "[fixed match_mm match rounds limit_mm max_stretch spacing_mm layers passes radius_mm rebuild details]"
)


def dataset(row):
    """Load raw vector evidence, never the result of a previous visibility test."""
    from ..hair_boundaries import chain

    info = manifest(row["source"])
    directory = Path(row.get("drawings", info.get("frozen") or ""))
    require(
        row.get("drawings") or info.get("frozen"), "请指定原始发束描线目录 drawings"
    )

    def document(suffix, kind, optional=False):
        files = list(directory.rglob("*-" + suffix + ".json"))
        if optional and not files:
            return {}
        require(len(files) == 1, "描线目录应包含唯一的 " + suffix + " 文件")
        doc = json.loads(files[0].read_text("utf-8-sig"))
        require(doc["format"] == kind, "发束描线版本不匹配")
        return doc

    curves, marks = {}, []
    for view in document("Boundaries", "form3d.hair-boundaries.1")["views"]:
        for k, item in view["locks"].items():
            require(k not in curves, "二维发束标识重复")
            curves[k] = dict(
                view=view["id"],
                points_px=resample(chain(item["guide"]), N).tolist(),
                zone=item.get("zone"),
            )
        marks.extend(dict(m, view=view["id"]) for m in view["crossings"])

    def signature(items):
        return sorted((m["over"], m["under"], tuple(m["at"])) for m in items)

    require(
        signature(marks) == signature(info["projected_contacts"])
        and set(curves) == set(info["observations"]) | set(info["unassigned"]),
        "原始曲线、遮挡标记与模型不属于同一批数据",
        "mapping",
    )
    links = document("Links", "form3d.hair-correspondence.1", True)
    tree = document("Tree", "form3d.hair-tree.1", True)
    owners = {k: v for view in tree.get("views", []) for k, v in view["owner"].items()}
    tracks = [
        [owners.get(k, k) for k in t["members"]]
        for t in links.get("tracks", [])
        if t["grade"] == "strong"
    ]
    # Preserve original mark IDs, including non-alphabetic camera order.
    marks = [
        dict(
            over=m["over"], under=m["under"], at=m["at"], view=curves[m["over"]]["view"]
        )
        for m in info["projected_contacts"]
    ]
    return dict(
        parts={
            k: dict(rings=True, zone=s.get("zone"), parent=s.get("parent"))
            for k, s in info["locks"].items()
        },
        cameras=info["cameras"],
        center_mm=info["head_center_mm"],
        curves=curves,
        marks=marks,
        mapping=info["observations"],
        tracks=tracks,
    )


def prepare(row):
    if "source" in row:
        require(
            not set(row)
            & set("cameras center_mm parts mapping marks curves tracks".split()),
            "重建目录与直接输入的曲线不能混用",
        )
        return dataset(row)
    parts = row["parts"]
    if isinstance(parts, list):
        parts = {k: {} for k in parts}
    for opt in parts.values():
        fields(opt, "vertices zone parent axis")
    return dict(
        parts=parts,
        cameras=row["cameras"],
        center_mm=row["center_mm"],
        curves=row["curves"],
        marks=row.get("marks", []),
        mapping=row.get("mapping", {}),
        tracks=row.get("tracks", []),
    )


def spine(p, opt):
    if opt.get("rings"):
        from ..hair_solid import SIDES
        from ..hair_solid import N as stations

        require(
            len(p.v) == (stations - 2) * SIDES + 2,
            "重建发束的截面拓扑已变化",
            "mapping",
        )
        rings = recover(p.v)
        axis = (rings[:, 0] + rings[:, rings.shape[1] // 2]) * 0.5
    elif "vertices" in opt:
        ids = np.asarray(opt["vertices"])
        require(
            ids.ndim == 1
            and len(ids) > 1
            and ids.dtype.kind in "iu"
            and ids.min() >= 0
            and ids.max() < len(p.v),
            "发流索引越界",
            "mapping",
        )
        axis = p.v[ids]
    else:
        # Do not re-estimate the principal direction on the deformed mesh.
        # Keep the same material cross-sections even when two axes swap rank.
        if "_stations" not in opt:
            if "axis" in opt:
                direction = vec(opt["axis"])
            else:
                direction = np.linalg.eigh(np.cov(p.v.T))[1][:, -1]
                if direction[2] > 0:
                    direction = -direction
            t = p.v @ direction
            require(np.ptp(t) > 1.0e-6, "发束没有可测的轴向长度")
            idx = np.rint((t - t.min()) / np.ptp(t) * (N - 1)).astype("u1")
            opt["_stations"] = b64(zlib.compress(idx.tobytes()))
        else:
            idx = np.frombuffer(
                zlib.decompress(base64.b64decode(opt["_stations"])), "u1"
            )
            require(len(idx) == len(p.v), "发束点序已变化，请重新指定轴线", "mapping")
        axis = np.array([p.v[idx == k].mean(0) for k in np.unique(idx)])
    return resample(axis, N)


class Evidence:
    def __init__(self, data, scene):
        self.data = data
        self.parts = list(data["parts"])
        self.cams = data["cameras"]
        self.center = vec(data["center_mm"])
        self.marks = data["marks"]
        self.prior = data["mapping"]
        self.curves = data["curves"]
        require(
            self.parts and self.curves and set(self.parts) <= scene.keys(),
            "发束或二维描线缺失",
            "mapping",
        )
        self.reach = max(
            410.0,
            max(
                np.linalg.norm(p.bounds - self.center, axis=1).max()
                for p in scene.values()
            )
            * 3,
        )
        self.views = defaultdict(list)
        self.obs = {}
        self.axes = {}
        for name, c in self.curves.items():
            fields(c, "view points_px zone weight")
            vid = c["view"]
            raw = np.asarray(c["points_px"], float)
            require(
                raw.ndim == 2
                and raw.shape[1] == 2
                and len(raw) > 1
                and np.isfinite(raw).all()
                and vid in self.cams,
                "需要有效机位和二维发流",
            )
            angle, x, y, scale = self.cams[vid]
            self.axes[vid] = basis(angle)
            self.views[vid].append(name)
            self.obs[name] = resample(
                (raw - [x, y]) * [1, -1] / positive(scale, "pixels_per_mm"), N
            )
            positive(c.get("weight", 1.0), "weight")
        require(
            set(self.prior) <= self.curves.keys()
            and set(self.prior.values()) <= set(self.parts),
            "原对应关系中存在缺失部件或描线",
            "mapping",
        )
        for m in self.marks:
            fields(m, "over under at view")
            vec(m["at"], 2)
            require(
                m["over"] != m["under"]
                and all(
                    self.curves[k]["view"] == m["view"] for k in (m["over"], m["under"])
                ),
                "遮挡发束必须来自同一机位",
            )
        self.initial = self.lines(scene)

    def lines(self, scene):
        return {k: spine(scene[k], v) for k, v in self.data["parts"].items()}

    def project(self, line, vid):
        return (line - self.center) @ self.axes[vid][:2].T

    def evaluate(self, scene, mapping):
        return measure_order(
            self.cams, mapping, self.marks, scene, self.center, reach=self.reach
        )

    def errors(self, lines, mapping):
        byview = {}
        for vid, keys in self.views.items():
            errors = []
            for k in keys:
                if k not in mapping:
                    continue
                q = self.project(lines[mapping[k]], vid)
                d = cdist(self.obs[k], q)
                errors.append(
                    float((d.min(1).mean() + d.min(0).mean()) * 0.5 * self.cams[vid][3])
                )
            byview[vid] = dict(
                count=len(errors),
                median_px=round(float(np.median(errors)), 3) if errors else None,
                mean_px=round(float(np.mean(errors)), 3) if errors else None,
            )
        return byview

    def costs(self, scene, vid, keys):
        # Project actual vertices around the centreline. Two unrelated locks
        # can pass through one pixel, so use both ends and the entire curve.
        proj = np.stack([self.project(line, vid) for line in self.initial.values()])
        ax = self.axes[vid]
        origins = (
            self.center + proj[:, ::4].reshape(-1, 2) @ ax[:2] + ax[2] * self.reach
        )
        ray = ray_directions(-ax[2], len(origins))
        owner, _ = foreground(scene, origins, ray)
        visible = (owner.reshape(len(proj), -1) == np.array(self.parts)[:, None]).mean(
            axis=1
        )
        # Rank by actual camera-facing surface and retain the depth of each
        # sample. A line on the far side can be a perfect silhouette match.
        depth = (np.stack(list(self.initial.values())) - self.center) @ ax[2]
        far = np.maximum(0, -np.median(depth, axis=1))
        marks = [m for m in self.marks if m["view"] == vid]
        joints = defaultdict(list)
        if marks:
            _, cx, cy, scale = self.cams[vid]
            xy = (np.array([m["at"] for m in marks]) - [cx, cy]) * [1, -1] / scale
            origin = self.center + xy @ ax[:2] + ax[2] * self.reach
            rays = ray_directions(-ax[2], len(xy))
            hits = np.stack([first_depth(scene[k], origin, rays) for k in self.parts])
            front = np.min(hits, axis=0)
            gap = np.zeros_like(hits)
            for j, k in enumerate(self.parts):
                uv = self.project(scene[k].v, vid)
                gap[j] = np.where(np.isfinite(hits[j]), 0, cdist(xy, uv).min(axis=1))
            for i, m in enumerate(marks):
                joints[m["under"]].append(gap[:, i])
                joints[m["over"]].append(
                    gap[:, i] + np.where(hits[:, i] <= front[i] + 1e-5, 0, 5)
                )
        costs = []
        error = []
        for k in keys:
            uv = self.obs[k]
            dist = cdist(proj.reshape(-1, 2), uv).reshape(len(proj), N, N)
            shape = 0.5 * (dist.min(1).mean(1) + dist.min(2).mean(1))
            aligned = np.linalg.norm(proj - uv, axis=2)
            flow = (
                0.65 * shape
                + 0.25 * aligned.mean(1)
                + 0.10 * aligned[:, [0, -1]].mean(1)
            )
            zone = self.curves[k].get("zone")
            cost = flow + np.array(
                [
                    5 if zone and s.get("zone") and s["zone"] != zone else 0
                    for s in self.data["parts"].values()
                ]
            )
            cost += np.minimum(0.42 * far, 25.0) + 8.0 * (1.0 - visible)
            if joints[k]:
                cost += 1.75 * np.mean(joints[k], axis=0)
            if k in self.prior:
                cost[self.parts.index(self.prior[k])] -= 3.0
            costs.append(cost)
            error.append(flow)
        return np.array(costs), np.array(error)

    def refine_layers(self, scene, vid, keys, mat, cols, avail, free, mapping):
        """Resolve ambiguous neighbours jointly using their depth order across an area."""
        edges = [
            m
            for m in self.marks
            if m["view"] == vid and m["over"] in mapping and m["under"] in mapping
        ]
        if not edges:
            return
        angle, cx, cy, scale = self.cams[vid]
        axes = self.axes[vid]
        xy = (np.array([m["at"] for m in edges]) - [cx, cy]) * [1, -1] / scale
        grid = np.mgrid[-7:8, -7:8].reshape(2, -1).T * 2.0
        grid = grid[np.linalg.norm(grid, axis=1) <= 14]
        dist = np.linalg.norm(grid, axis=1)
        origin = (
            self.center
            + (xy[:, None, :] + grid).reshape(-1, 2) @ axes[:2]
            + axes[2] * self.reach
        )
        rays = ray_directions(-axes[2], len(origin))
        depths = np.array(
            [first_depth(scene[k], origin, rays) for k in self.parts]
        ).reshape(len(self.parts), len(edges), -1)
        names, _ = foreground(scene, origin, rays)
        winner = names.reshape(len(edges), -1)
        free_rows = {keys[i]: j for j, i in enumerate(free) if cols[j] < len(avail)}
        indexes = {k: self.parts.index(mapping[k]) for k in keys if k in mapping}
        valid = {}
        unary = {}
        for k, j in indexes.items():
            valid[k] = [j]
            unary[k] = {j: 0.0}
            if k in free_rows:
                scores = mat[free_rows[k]]
                candidates = [
                    a
                    for a in np.argsort(scores)
                    if scores[a] < min(1.0e7, scores[cols[free_rows[k]]] + 28.0)
                ]
                valid[k] = list(
                    dict.fromkeys([j] + [avail[a] for a in candidates[:10]])
                )
                unary[k] = {avail[a]: scores[a] for a in range(len(avail))}
        pairs = []
        related = defaultdict(list)
        for e, m in enumerate(edges):
            a, b = m["over"], m["under"]
            table = {}
            for j in valid[a]:
                z = depths[j, e]
                for k in valid[b]:
                    back = depths[k, e]
                    common = np.isfinite(z) & np.isfinite(back)
                    good = common & (back > z + 1.0e-5)
                    seen = good & (winner[e] == self.parts[j])
                    if seen.any():
                        penalty = 1.55 * dist[seen].min()
                    elif good.any():
                        penalty = 18.0 + 0.8 * dist[good].min()
                    elif common.any():
                        penalty = 46.0
                    else:
                        penalty = 30.0
                    table[j, k] = penalty
            pairs.append((a, b, table))
            related[a].append(e)
            related[b].append(e)

        def price(group):
            affected = {e for k in group for e in related[k]}
            return sum(unary[k][indexes[k]] for k in group) + sum(
                pairs[e][2][indexes[pairs[e][0]], indexes[pairs[e][1]]]
                for e in affected
            )

        for _ in range(5):
            updates = 0
            for a, b, _table in pairs:
                if a not in free_rows and b not in free_rows:
                    continue
                used = {j for k, j in indexes.items() if k != a and k != b}
                best = price((a, b))
                old = choice = (indexes[a], indexes[b])
                for j in valid[a]:
                    if j in used and j != old[0]:
                        continue
                    for k in valid[b]:
                        if k == j or (k in used and k != old[1]):
                            continue
                        indexes[a], indexes[b] = j, k
                        score = price((a, b))
                        if score < best - 1.0e-6:
                            best, choice = score, (j, k)
                indexes[a], indexes[b] = choice
                updates += int(old != choice)
            if not updates:
                break
        for k in free_rows:
            mapping[k] = self.parts[indexes[k]]

    def assign(self, scene, row, before):
        fixed = dict(row.get("fixed", {}))
        require(
            set(fixed) <= self.curves.keys() and set(fixed.values()) <= set(self.parts),
            "固定对应无效",
        )
        tol = positive(row.get("match_mm", 40), "match_mm")
        for item in before:
            if item["at_mark"] == "visible" or item["status"] == "matched":
                for key in (item["over"], item["under"]):
                    require(
                        key not in fixed or fixed[key] == self.prior[key],
                        "已验证的遮挡与指定对应冲突",
                        "constraint",
                    )
                    fixed[key] = self.prior[key]
        # Trust only internally consistent tracks. A proposal that would occupy
        # two different locks in one view is reported and never silently fused.
        tracks = self.data.get("tracks", [])
        scores = {vid: self.costs(scene, vid, keys) for vid, keys in self.views.items()}
        locations = {
            key: (vid, i)
            for vid, keys in self.views.items()
            for i, key in enumerate(keys)
        }
        proposals = {}

        def suggest(k, j, margin):
            part = self.parts[j]
            vid, i = locations[k]
            if self.prior.get(k) != part:
                proposals[k] = dict(
                    previous=self.prior.get(k),
                    part=part,
                    curve_mm=round(float(scores[vid][1][i, j]), 3),
                    margin_mm=round(float(margin), 3) if margin < 1.0e7 else None,
                )

        for group in sorted(tracks, key=len, reverse=True):
            require(group and set(group) <= self.curves.keys(), "跨视图配对缺少描线")
            vids = {locations[k][0] for k in group}
            require(len(vids) == len(group), "同一条跨视图轨迹在每个机位只能有一条描线")
            prior = {self.prior[k] for k in group if k in self.prior}
            decided = {fixed[k] for k in group if k in fixed}
            require(len(decided) <= 1, "轨迹与固定对应冲突", "mapping", group=group)
            used = {
                v
                for k, v in fixed.items()
                if locations[k][0] in vids and k not in group
            }
            cost = np.mean(
                [scores[locations[k][0]][0][locations[k][1]] for k in group], axis=0
            )
            peak = np.max(
                [scores[locations[k][0]][1][locations[k][1]] for k in group], axis=0
            )
            available = [
                j
                for j in np.argsort(cost)
                if self.parts[j] not in used and peak[j] <= tol
            ]
            if decided or len(prior) == 1:
                part = next(iter(decided or prior))
                j = self.parts.index(part)
                if part in used and not all(self.prior.get(k) == part for k in group):
                    continue
            elif available:
                j = available[0]
            else:
                continue
            for k in group:
                fixed[k] = self.parts[j]
                suggest(
                    k,
                    j,
                    min(
                        (cost[a] - cost[j] for a in available if a != j), default=np.inf
                    ),
                )
        mapping = dict(fixed)
        for vid, keys in self.views.items():
            cost, error = scores[vid]
            held = {fixed[k] for k in keys if k in fixed}
            avail = [j for j, n in enumerate(self.parts) if n not in held]
            free = [i for i, k in enumerate(keys) if k not in fixed]
            if not free:
                continue
            mat = cost[np.ix_(free, avail)].copy()
            for a, i in enumerate(free):
                key = keys[i]
                invalid = error[i, avail] > tol
                if key in self.prior:
                    old = self.parts.index(self.prior[key])
                    invalid |= error[i, avail] > error[i, old] + 2.0
                    invalid |= cost[i, avail] > cost[i, old] + 12.0
                    if old in avail:
                        invalid[avail.index(old)] = False
                mat[a, invalid] = 1.0e8
            # An uncertain observation may remain unassigned. A missing line
            # never displaces a good established assignment.
            skip = np.array([1.0e5 if keys[i] in self.prior else tol * 3 for i in free])
            _, cols = linear_sum_assignment(
                np.c_[mat, np.broadcast_to(skip[:, None], (len(free), len(free)))]
            )
            for a, c in enumerate(cols):
                i = free[a]
                k = keys[i]
                if c >= len(avail):
                    if k in self.prior:
                        mapping[k] = self.prior[k]
                    continue
                j = avail[c]
                mapping[k] = self.parts[j]
            self.refine_layers(scene, vid, keys, mat, cols, avail, free, mapping)
            for a, c in enumerate(cols):
                k = keys[free[a]]
                if c >= len(avail):
                    continue
                j = self.parts.index(mapping[k])
                c = avail.index(j)
                if self.prior.get(k) != mapping[k]:
                    second = np.delete(mat[a], c).min(initial=1.0e8)
                    suggest(k, j, second - mat[a, c])
        return mapping, proposals, fixed
