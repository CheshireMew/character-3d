"""Infer visible two-dimensional locks and forks from a vectorised HairLab drawing.

A colour cell is a candidate neighbourhood. The decision depends on the ink
between two flows, the direction of a divider and the labelled overpasses.
Only observed guide pieces vote. Extrapolated roots would be circular evidence.
"""

import json
from collections import defaultdict
from itertools import combinations, pairwise
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

from .correspondence import bezier, path, sample_path, unit
from .geometry import require
from .vector_hair import FORMAT, fair, read_sheet


def flatten(d, step=3.0):
    """Sample the M/C/Z subset written by Form3D, in image coordinates."""
    for s in d.split("M")[1:]:
        pts = np.fromstring(s.rstrip("Z").replace("C", " "), sep=" ").reshape(-1, 2)
        arcs = pts[np.arange(0, len(pts) - 1, 3)[:, None] + np.arange(4)]
        steps = np.maximum(2, (np.linalg.norm(np.diff(arcs, axis=1), axis=2).sum(1) / step).astype(int) + 1)
        which = np.repeat(np.arange(len(steps)), steps)
        t = (np.arange(len(which)) - np.repeat(steps.cumsum() - steps, steps)) / steps[which]
        w = np.column_stack([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3])
        yield np.vstack([np.einsum("ij,ijk->ik", w, arcs[which]), pts[-1]])


def sample(img, pts):
    x, y = np.moveaxis(pts.astype(int), -1, 0)
    return img[y.clip(0, img.shape[0] - 1), x.clip(0, img.shape[1] - 1)]


def mask_paths(img, paths, value):
    polys = [np.round((p - 0.5) * 16).astype(np.int32) for d in paths for p in flatten(d, 1.6)]
    if polys:
        cv2.fillPoly(img, polys, value, shift=4)


def length(pts):
    return np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()


def resample(pts, step=3):
    return sample_path(pts, max(3, int(length(pts) / step) + 1))


def directions(pts):
    v = np.gradient(pts, axis=0)
    return v / np.maximum(1e-7, np.linalg.norm(v, axis=1, keepdims=True))


class Guide:
    def __init__(self, key, g, obs):
        self.key = key
        self.meta = g
        self.track = obs["track"]
        self.region = g["region"]
        self.inner = "蓝色" in g["group"]
        self.runs = [resample(next(flatten(p["d"]))) for p in obs["pieces"] if p["kind"] == "visible"]
        self.route = np.vstack(
            [next(flatten(p["d"])) for p in obs["pieces"] if p["kind"] in ("visible", "gap")]
        )
        self.xy = np.vstack(self.runs)
        self.tan = np.vstack([directions(run) for run in self.runs])
        self.tree = cKDTree(self.xy)
        self.span = sum(length(p) for p in self.runs)
        self.start = self.xy[0]
        self.end = self.xy[-1]
        self.root = g["root"]
        self.tip = g["end"] == "发梢"
        self.low = self.xy.min(0)
        self.high = self.xy.max(0)
        self.rank = (self.root, round(self.span, 2), -self.start[1], key)


class Layout:
    def __init__(self, v, links):
        self.view = v
        self.guides = {k: Guide(k, g, links["observations"][k]) for k, g in v["guides"].items()}
        self.cross = {frozenset(c["pair"]) for c in v["contacts"] if c["over"] and c["under"]}
        self.cells = {r["id"]: i for i, r in enumerate(v["regions"], 1)}
        self.size = links["size"]
        shape = tuple(self.size[::-1])
        self.ink = np.zeros(shape, "uint8")
        mask_paths(self.ink, v["strokes"], 1)
        self.ink = cv2.dilate(self.ink, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))
        self.labels = np.zeros(shape, "int32")
        for r in v["regions"]:
            mask_paths(self.labels, [r["d"]], self.cells[r["id"]])
        self.wedges = []
        graph = v["graph"]
        # A divider can end freely inside a hair lock. An ordinary
        # T-junction on the silhouette is not evidence of branching.
        for e in graph["edges"]:
            if not e["left"] or e["left"] != e["right"]:
                continue
            for end in ("a", "b"):
                if graph["nodes"][str(e[end])]["degree"] != 1:
                    continue
                pts = next(flatten(e["d"]))
                if end == "b":
                    pts = pts[::-1]
                if length(pts) < 14:
                    continue
                self.wedges.append((e["left"], resample(pts)))
        self.wedge_map = np.zeros(shape, "int32")
        for i, (_, p) in enumerate(self.wedges, 1):
            cv2.polylines(self.wedge_map, [p.astype("int32")], False, i, 6)


def pair_info(a, b, layout):
    # Pair samples across the normal, not along the arc. Discard a clipped
    # endpoint which could otherwise claim many unrelated trailing samples.
    dist, i = a.tree.query(b.xy)
    signed = np.einsum("ij,ij->i", b.xy - a.xy[i], a.tan[i])
    agree = np.einsum("ij,ij->i", b.tan, a.tan[i])
    take = (dist < 112) & (np.abs(signed) < 9 + 0.17 * dist) & (agree > 0.50)
    if take.sum() < 6:
        return
    first = a.xy[i[take]]
    second = b.xy[take]
    line = first[:, None, :] + np.linspace(0.12, 0.88, 45)[None, :, None] * (second - first)[:, None, :]
    walls = sample(layout.ink, line)
    z = sample(layout.labels, line)
    # Do not count an endpoint sitting on a stroke as a wall.
    walls = walls * (dist[take, None] > 5)
    hits = (walls[:, 1:] & (walls[:, :-1] == 0)).sum(1)
    broken = walls.max(1) > 0
    good = (z > 0).mean(1) > 0.64
    cells = (z == layout.cells.get(a.region, -1)).mean(1)
    connected = (~broken) & good
    div = sample(layout.wedge_map, line)
    div[~broken] = 0
    # A fork usually has an open interval followed by a persistent
    # divider. A crossing produces a short peak or the reverse pattern.
    n = len(broken)
    turns = []
    if n >= 12:
        j = np.arange(5, n - 4)
        early = connected.cumsum()[j - 1] / j
        late = (broken.sum() - broken.cumsum()[j - 1]) / (n - j)
        one = ((broken & (hits < 2)).sum() - (broken & (hits < 2)).cumsum()[j - 1]) / (n - j)
        merit = 0.47 * early + 0.33 * late + 0.20 * one
        k = merit.argmax()
        pivot = j[k]
        if early[k] >= 0.68 and late[k] >= 0.66 and one[k] >= 0.44:
            turns = [
                round(float(merit[k]), 3),
                ((first[pivot] + second[pivot]) * 0.5).round(1).tolist(),
                int(pivot),
                int(n - pivot),
            ]
    cuts = []
    for n in np.unique(div):
        if n == 0:
            continue
        _, stroke = layout.wedges[n - 1]
        hit = (div == n).any(1)
        tip = stroke[0]
        tangent = unit(stroke[min(len(stroke) - 1, 7)] - tip)
        d1, j1 = a.tree.query(tip)
        d2, j2 = b.tree.query(tip)
        direction = tangent @ unit(a.tan[j1] + b.tan[j2])
        cuts.append(
            (
                int(hit.sum()),
                int(n),
                tip.astype(int).tolist(),
                round(float(direction), 2),
                round(d1),
                round(d2),
            )
        )
    return {
        "vis": int(take.sum()),
        "width": round(float(np.median(dist[take])), 1),
        "alignment": round(float(np.mean(agree[take])), 2),
        "open": round(float(connected.mean()), 2),
        "separated": round(float(broken.mean()), 2),
        "same": round(float((cells > 0.62).mean()), 2),
        "gaps": round(float((~good).mean()), 2),
        "multiple": round(float((hits > 1).mean()), 2),
        "cuts": sorted(cuts, reverse=True),
        "coverage": round(float(take.mean()), 2),
        "turn": turns,
    }


def proposal(a, b, layout):
    """Return geometric evidence, without treating an annotation as a verdict."""
    same = bool(a.region and a.region == b.region)

    def candidate(kind, score, at=None, divider=None, measures=None):
        return {
            "a": a.key,
            "b": b.key,
            "kind": kind,
            "score": float(score),
            "at": at,
            "divider": divider,
            "same_region": same,
            "metrics": measures or {},
        }

    join = b.start - a.end
    gap = float(np.linalg.norm(join))
    if same and not a.tip and not b.root and 2 < gap < 149:
        align = min(a.tan[-1] @ unit(join), unit(join) @ b.tan[0], a.tan[-1] @ b.tan[0])
        if align > 0.64:
            return candidate(
                "continue",
                0.74 + 0.22 * align - 0.00052 * gap,
                measures={"gap_px": round(gap), "cos": round(float(align), 2)},
            )
    if a.rank < b.rank:
        return
    m = pair_info(a, b, layout)
    if m is None or m["alignment"] < 0.72:
        return
    cuts = m.pop("cuts")
    turn = m.pop("turn")
    near = m["same"]
    if not b.root and m["vis"] >= 10 and m["gaps"] < 0.51:
        for n, index, pt, align, d1, d2 in cuts:
            cell, stroke = layout.wedges[index - 1]
            if not (cell in (a.region, b.region) and align >= 0.72 and n >= 5):
                continue
            if max(d1, d2) > 99 or (not same and (near < 0.31 or m["multiple"] > 0.30)):
                continue
            if not same and m["width"] > 65:
                continue
            if float((np.array(pt) - a.start) @ unit(a.xy[min(len(a.xy) - 1, 9)] - a.start)) < -38:
                continue
            score = (
                0.50
                + 0.13 * same
                + 0.10 * align
                + 0.12 * min(1, n / 21)
                + 0.09 * min(1, length(stroke) / 100)
                - 0.0015 * (d1 + d2)
            )
            if m["multiple"] > 0.35:
                score -= 0.045
            if score > 0.55:
                m["divider_hits"] = n
                return candidate("fork", score, pt, index, m)
        if turn and (same or near > 0.27) and m["alignment"] > 0.82 and m["width"] < 62:
            fit, pt, pre, post = turn
            separation = np.linalg.norm(a.end - b.end)
            if separation > 12 and min(pre, post) >= 6 and m["coverage"] >= 0.21:
                score = (
                    0.36
                    + 0.36 * fit
                    + 0.085 * same
                    + 0.08 * min(1, min(pre, post) / 23)
                    - 0.13 * m["multiple"]
                )
                m["before"] = pre
                m["after"] = post
                return candidate("split", score, pt, None, m)
    # Parallel annotations without a separating stroke are one candidate
    # only when they share a cell and do not point to two distant tips.
    if same and m["open"] >= 0.76 and near >= 0.74 and m["coverage"] >= 0.49 and m["alignment"] >= 0.84:
        if a.tip and b.tip and np.linalg.norm(a.end - b.end) > 32:
            return
        if m["vis"] >= 12:
            score = (
                0.26
                + 0.29 * m["open"]
                + 0.17 * m["alignment"]
                + 0.16 * m["coverage"]
                + 0.10 * min(1, m["vis"] / 58)
            )
            if a.tip and b.tip:
                score -= 0.12
            return candidate("shared", score, measures=m)


def proposals(layout):
    rows = []
    for a, b in combinations(layout.guides.values(), 2):
        if (
            a.inner != b.inner
            or frozenset([a.key, b.key]) in layout.cross
            or (np.maximum(a.low - b.high, b.low - a.high) > 150).any()
        ):
            continue
        if a.rank < b.rank:
            a, b = b, a
        guess = proposal(a, b, layout)
        if not guess and not b.tip and not a.root and a.region == b.region:
            guess = proposal(b, a, layout)
        if guess:
            rows.append(guess)
    return rows


def relation(row):
    return "same" if row["kind"] in ("continue", "shared") else "branch"


def exchange(layouts, links, choices):
    """Check another angle only if both observations were matched there.

    Two compatible views can strengthen local evidence but cannot invent
    an unseen split. A conflicting crossing is retained for review.
    """
    obs = links["observations"]
    tracks = {t["id"]: t for t in links["tracks"]}
    pairs = {frozenset([r["a"], r["b"]]): r for pool in choices.values() for r in pool}

    def other(key):
        t = tracks[obs[key]["track"]]
        if t["grade"] not in ("strong", "likely"):
            return {}
        return {obs[k]["view"]: k for k in t["members"] if k != key}

    for row in pairs.values():
        left, right = other(row["a"]), other(row["b"])
        refs = []
        clash = []
        for vid in sorted(left.keys() & right.keys()):
            keys = [left[vid], right[vid]]
            pair = frozenset(keys)
            if pair in layouts[vid].cross:
                clash.append(keys)
            elif pair in pairs:
                peer = pairs[pair]
                if relation(row) == relation(peer) and (relation(row) == "same" or peer["a"] == keys[0]):
                    refs.append(keys)
                else:
                    clash.append(keys)
        row["confirm"] = refs
        row["conflict"] = clash
        row["score"] = round(min(0.99, row["score"] + 0.085 * bool(refs) - 0.22 * bool(clash)), 3)


def choose(layout, rows):
    """Select one owner per observation and one parent per visible lock."""
    owner = {key: key for key in layout.guides}
    groups = {k: {k} for k in owner}
    next_piece = {}
    accepted = []
    review = []

    def reject(r, why):
        review.append({**r, "reason": why})

    def conflict(left, right):
        return any(frozenset([x, y]) in layout.cross for x in left for y in right)

    def order(row):
        return (-row["score"], row["a"], row["b"])

    for r in sorted(rows, key=order):
        if relation(r) != "same":
            continue
        a, b = r["a"], r["b"]
        m, n = owner[a], owner[b]
        if r["conflict"] or r["score"] < 0.75:
            reject(r, "weak")
            continue
        if m == n:
            continue
        if conflict(groups[m], groups[n]):
            reject(r, "crossing")
            continue
        if r["kind"] == "continue":
            if a in next_piece or b in next_piece.values():
                reject(r, "competing")
                continue
            next_piece[a] = b
        else:
            if layout.guides[n].rank > layout.guides[m].rank:
                m, n = n, m
        groups[m].update(groups.pop(n))
        for item in groups[m]:
            owner[item] = m
        accepted.append(r)
    locks = {
        k: {"id": k, "members": sorted(ids), "parent": None, "children": []} for k, ids in groups.items()
    }
    forest = {k: {k} for k in groups}
    used = set()
    for r in sorted(rows, key=order):
        if relation(r) != "branch":
            continue
        m, n = owner[r["a"]], owner[r["b"]]
        left, right = forest[m], forest[n]
        if r["score"] < 0.73 or r["conflict"]:
            reject(r, "weak")
            continue
        if left == right or locks[n]["parent"]:
            reject(r, "competing")
            continue
        if r["divider"] and r["divider"] in used:
            reject(r, "same_divider")
            continue
        if conflict({k for x in left for k in groups[x]}, {k for y in right for k in groups[y]}):
            reject(r, "crossing")
            continue
        if any(layout.guides[z].root for z in groups[n]):
            reject(r, "root")
            continue
        locks[n].update(parent=m, divider_tip=r["at"], source_pair=[r["a"], r["b"]])
        locks[m]["children"].append(n)
        used.add(r["divider"])
        joined = left | right
        for item in joined:
            forest[item] = joined
        accepted.append(r)
    for lock in locks.values():
        root = lock["id"]
        depth = 0
        while locks[root]["parent"]:
            root = locks[root]["parent"]
            depth += 1
        lock.update(family=root, depth=depth)
    return owner, locks, next_piece, accepted, review


def reconcile(layouts, links, choices):
    """Veto a merge if it would turn a fork seen elsewhere into one strand."""
    tracks = {t["id"]: t for t in links["tracks"]}

    def reliable(key):
        t = tracks[links["observations"][key]["track"]]
        return t["id"] if t["grade"] in ("strong", "likely") else None

    constrained = {}
    for vid, l in layouts.items():
        _, locks, _, accepted, _ = choose(l, choices[vid])
        by_pair = {tuple(z.get("source_pair", ())): z for z in locks.values() if z["parent"]}
        for r in accepted:
            if relation(r) != "branch":
                continue
            child = by_pair[(r["a"], r["b"])]
            for a in locks[child["parent"]]["members"]:
                for b in child["members"]:
                    pair = frozenset((reliable(a), reliable(b)))
                    if None not in pair:
                        constrained[pair] = [a, b]
    for rows in choices.values():
        for r in rows:
            pair = frozenset((reliable(r["a"]), reliable(r["b"])))
            if relation(r) == "same" and pair in constrained:
                r["conflict"].append(constrained[pair])


def spine(lock, layout, successor):
    """Fuse internal directions into one backbone, retaining the visible tips."""
    key = lock["id"]
    members = layout.guides
    chain = [key]
    while chain[-1] in successor:
        chain.append(successor[chain[-1]])
    pieces = [members[key].route]
    for k in chain[1:]:
        left = pieces[-1]
        right = members[k].route
        link = bezier(left[-1], right[0], unit(left[-1] - left[-2]), unit(right[1] - right[0]))
        pieces.extend([next(flatten(path([link]))), right])
    primary = resample(np.vstack(pieces))
    tree = cKDTree(primary)
    accum = primary.copy()
    mass = np.ones((len(primary), 1))
    for alias in lock["members"]:
        if alias in chain:
            continue
        secondary = members[alias].route
        _, ends = tree.query(secondary[[0, -1]])
        if ends[1] - ends[0] < 4:
            continue
        start, stop = map(int, ends)
        if members[key].root and members[alias].root:
            start = 0
            # A short direction inside an unbroken panel tapers toward
            # the visible terminal. Do not pull the mean abruptly across it.
            if not members[alias].tip and members[key].tip and stop < len(primary) - 2:
                delta = primary[-1] - secondary[-1]
                direction = unit(secondary[-1] - secondary[-2])
                if direction @ unit(delta) > 0.65:
                    bridge = bezier(secondary[-1], primary[-1], direction, unit(delta))
                    secondary = np.vstack([secondary, next(flatten(path([bridge])))])
                    stop = len(primary) - 1
        part = slice(start, stop + 1)
        sub = sample_path(secondary, stop - start + 1)
        weight = np.ones((len(sub), 1))
        fade = min(65, len(sub) // 2)
        ease = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fade))
        if start > 0:
            weight[:fade, 0] = ease
        if stop < len(primary) - 1:
            weight[-fade:, 0] = ease[::-1]
        accum[part] += weight * sub
        mass[part] += weight
    return fair(accum / mass, 2.2)


def connect(locks, layout, successor):
    """Insert shared knots, with exactly the same tangent on both curves."""
    spines = {}
    joints = defaultdict(dict)
    for key, lock in sorted(locks.items(), key=lambda item: item[1]["depth"]):
        p = spine(lock, layout, successor)
        parent = lock["parent"]
        if parent:
            q = spines[parent]
            corner = np.array(lock["divider_tip"])
            i = int(np.argmin(np.linalg.norm(q - corner, axis=1)))
            j = int(np.argmin(np.linalg.norm(p - corner, axis=1)))
            # Start slightly upstream from the actual ink notch, so the
            # child departs the main flow smoothly and spans the notch.
            width = np.linalg.norm(q[i] - p[j])
            start = max(1, i - int(np.clip(width * 1.25, 14, 52) / 3))
            end = min(len(p) - 2, j + int(np.clip(width * 1.38, 14, 57) / 3))
            joint = q[start].copy()
            u = unit(q[start + 1] - q[start - 1])
            v = unit(p[end + 1] - p[end - 1])
            mid = bezier(joint, p[end], u, v)
            steps = max(5, round(length(np.array(mid)) / 3))
            t = np.linspace(0, 1, steps, endpoint=False)[:, None]
            bridge = (
                (1 - t) ** 3 * mid[0]
                + 3 * t * (1 - t) ** 2 * mid[1]
                + 3 * t * t * (1 - t) * mid[2]
                + t**3 * mid[3]
            )
            p = np.vstack([bridge, p[end:]])
            lock["join"] = joint.round(2).tolist()
            joints[parent][start] = u
            joints[key][0] = u
        spines[key] = p
    for key, p in spines.items():
        # Preserve split positions and tangents exactly when simplifying.
        indices = np.unique([0, len(p) - 1, *range(0, len(p), 6), *joints[key]])
        nodes = p[indices]
        t = directions(p)[indices]
        for i, j in enumerate(indices):
            if j in joints[key]:
                t[i] = joints[key][j]
        locks[key]["d"] = path([bezier(a, b, t[i], t[i + 1]) for i, (a, b) in enumerate(pairwise(nodes))])


def analyse(sheet, links):
    require(
        links["format"] == "form3d.hair-correspondence.1" and links["size"] == sheet["size"],
        "走向和分区的尺寸或格式不一致",
    )
    keys = {k for v in sheet["views"] for k in v["guides"]}
    require(keys == links["observations"].keys(), "走向和分区的编号不一致")
    for view in sheet["views"]:
        for k, g in view["guides"].items():
            record = links["observations"][k]
            require(
                record["view"] == view["id"] and record["region"] == g["region"], f"{k} 分区与走向不匹配"
            )
    layouts = {v["id"]: Layout(v, links) for v in sheet["views"]}
    choices = {vid: proposals(l) for vid, l in layouts.items()}
    exchange(layouts, links, choices)
    reconcile(layouts, links, choices)
    result = []
    for vid, l in layouts.items():
        owner, locks, seq, accepted, review = choose(l, choices[vid])
        connect(locks, l, seq)
        for item in locks.values():
            item["tracks"] = [l.guides[k].track for k in item["members"]]
        result.append(
            {
                "id": vid,
                "name": l.view["name"],
                "owner": owner,
                "locks": locks,
                "relations": accepted,
                "unresolved": review,
                "crossings": [c for c in l.view["contacts"] if c["over"] and c["under"]],
            }
        )
    return {
        "format": "form3d.hair-tree.1",
        "size": sheet["size"],
        "coordinates": "image_px",
        "views": result,
    }, layouts


def run(q):
    from .hair_tree_sheet import publish

    sheet = read_sheet(Path(q["source"]), FORMAT)
    links = json.loads(Path(q["links"]).read_text(encoding="utf-8-sig"))
    result, layouts = analyse(sheet, links)
    out = Path(q["out"])
    publish(layouts, result, links, out, Path(q["atlas"]), q.get("examples", []))
    return {
        "out": str(out),
        "views": [
            {
                "id": v["id"],
                "guides": len(v["owner"]),
                "locks": len(v["locks"]),
                "combined": sum(len(lock["members"]) > 1 for lock in v["locks"].values()),
                "branches": sum(bool(lock["parent"]) for lock in v["locks"].values()),
                "crossings": len(v["crossings"]),
                "unresolved": len(v["unresolved"]),
            }
            for v in result["views"]
        ],
    }
