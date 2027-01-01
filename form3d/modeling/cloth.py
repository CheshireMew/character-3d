"""Flat sewing patterns, signed press folds and position-based cloth, in mm."""

from dataclasses import replace
import numpy as np
import igl
from scipy.spatial import cKDTree
from ..geometry import Part, basis
from ..validation import require, fields, vec, positive
from . import fabric_mesh, fabric_finish
from .deform import unit
from .selectors import key_of, ids
from .topology import closest, interp, control
from .assembly import frame

PATTERN = "part [width_mm height_mm hem_mm cols rows | flat_mm triangles edges] [origin_mm right down wrap_deg gather folds flip color]"
DRAPE = "id panels [seams supports gravity_mm_s2 dt steps iterations self_collision max_seam_mm limit_mm preserve_view couple_mm relax_mm max_surface_strain prevent_new auto]"
PANEL = "part pins target_faces max_distance_mm weld_mm stretch bend density thickness_mm drag friction bounce ease follow"


def pattern(ctx, r):
    fields(
        r,
        "kind part width_mm height_mm hem_mm cols rows flat_mm triangles edges origin_mm right down wrap_deg gather folds flip color",
    )
    name = r["part"]
    require(name not in ctx.scene, "裁片名称已存在", "conflict")
    cols, rows = r.get("cols", 16), r.get("rows", 16)
    if "flat_mm" in r:
        xy = np.asarray(r["flat_mm"], float)
        require(xy.ndim == 2 and xy.shape[1] == 2, "裁片需要二维坐标")
        f = np.asarray(r["triangles"])
        edges = r.get("edges", {})
        for edge in edges:
            ids(edges, len(xy), edge)
    else:
        require(all(type(i) is int and i >= 2 for i in (cols, rows)), "裁片行列数至少为 2")
        w, h = positive(r["width_mm"], "width_mm"), positive(r["height_mm"], "height_mm")
        u, t = np.meshgrid(np.linspace(-0.5, 0.5, cols + 1), np.linspace(0, 1, rows + 1))
        xy = np.column_stack(
            ((u * (w + t * (positive(r.get("hem_mm", w), "hem_mm") - w))).ravel(), (t * h).ravel())
        )
        grid = np.arange(len(xy)).reshape(rows + 1, cols + 1)
        a, b, c, d = [x.ravel() for x in (grid[:-1, :-1], grid[:-1, 1:], grid[1:, 1:], grid[1:, :-1])]
        f = np.vstack((np.c_[a, d, c], np.c_[a, c, b]))
        edges = {
            k: x.tolist()
            for k, x in dict(top=grid[0], bottom=grid[-1], left=grid[:, 0], right=grid[:, -1]).items()
        }
    flat = Part(name, np.c_[xy, np.zeros(len(xy))], f)
    require(
        igl.is_edge_manifold(f)[0] and np.all(igl.doublearea(flat.v, f) > 1.0e-8),
        "版型有退化或非流形三角面",
    )
    uv = (xy - xy.min(0)) / np.ptp(xy, axis=0)
    x, y = xy.T
    right = unit(vec(r.get("right", [1, 0, 0])))
    down = vec(r.get("down", [0, 0, -1]))
    down = unit(down - right * np.dot(right, down))
    front = np.cross(down, right)
    require(np.linalg.norm(front) > 0.99, "裁片水平和垂直方向不能共线")
    x = x * (1 + (positive(r.get("gather", 1), "gather") - 1) * (1 - uv[:, 1]))
    z = np.zeros(len(x))
    for rule in r.get("folds", []):
        fields(rule, "axis at_mm angle_deg")
        axis = rule.get("axis", "x")
        require(axis in ("x", "y") and -180 <= rule["angle_deg"] <= 180, "折线方向或折角无效")
        s = x if axis == "x" else y
        s = s.copy()
        mask = xy[:, 0 if axis == "x" else 1] > rule["at_mm"]
        a = np.deg2rad(rule["angle_deg"])
        d = s[mask] - rule["at_mm"]
        s[mask], z[mask] = (
            rule["at_mm"] + np.cos(a) * d - np.sin(a) * z[mask],
            np.sin(a) * d + np.cos(a) * z[mask],
        )
        if axis == "x":
            x = s
        else:
            y = s
    if r.get("wrap_deg"):
        angle = np.deg2rad(r["wrap_deg"])
        require(0 < abs(angle) <= 2 * np.pi, "包围角度超出范围")
        if "flat_mm" not in r:
            radius = (
                (w + uv[:, 1] * (r.get("hem_mm", w) - w))
                * (1 + (r.get("gather", 1) - 1) * (1 - uv[:, 1]))
                / angle
            )
        else:
            radius = np.ptp(x) / angle
        theta = x / radius
        x, z = (radius + z) * np.sin(theta), (radius + z) * np.cos(theta)
    v = vec(r.get("origin_mm", [0, 0, 0])) + x[:, None] * right + y[:, None] * down + z[:, None] * front
    ctx.scene[name] = Part(
        name,
        v,
        f[:, ::-1] if r.get("flip") else f,
        r.get("color", "#dae1ee"),
        origin={"kind": "mesh", "region": "clothing"},
        art=np.c_[uv, np.ones((len(v), 4))],
    )
    ctx.state["recipes"]["pattern." + name] = dict(
        kind="pattern", part=name, source=r, flat_mm=xy.tolist(), edges=edges
    )
    return dict(
        part=name, vertices=len(v), edges=edges, area_mm2=float(igl.doublearea(flat.v, f).sum() / 2)
    )


def hinges(f):
    e = np.vstack([np.roll(f, i, axis=1) for i in range(3)])
    keys = np.sort(e[:, :2], axis=1)
    i = np.lexsort(keys.T)
    # A crease needs exactly two incident faces. Branch edges still carry tension.
    same = (keys[i[1:]] == keys[i[:-1]]).all(1)
    j = np.flatnonzero(same & ~np.r_[False, same[:-1]] & ~np.r_[same[1:], False])
    return np.c_[e[i[j]], e[i[j + 1], 2]]


def scatter(x, indices, delta):
    for k in range(3):
        x[:, k] += np.bincount(indices, weights=delta[:, k], minlength=len(x))


def press(x, h, inv, stiff, cosine, sine):
    # Rotate opposite flap vertices about the moving common edge toward the
    # rest dihedral. Balance translations with a reaction at the two ends.
    if not len(h):
        return
    a, b, c, d = h.T
    axis = unit(x[b] - x[a])

    def radial(idx):
        v = x[idx] - x[a]
        return v - axis * np.sum(v * axis, axis=1)[:, None]

    u, v = radial(c), radial(d)
    du = unit(-v * cosine + np.cross(axis, v) * sine) * np.linalg.norm(u, axis=1)[:, None] - u
    dv = unit(-u * cosine - np.cross(axis, u) * sine) * np.linalg.norm(v, axis=1)[:, None] - v
    scale = stiff[:, None] * 0.18 / np.maximum(1e-9, (inv[c] + inv[d] + 0.5 * (inv[a] + inv[b])))[:, None]
    i = np.r_[a, b, c, d]
    reaction = -(du + dv) * 0.5
    delta = np.vstack([reaction * scale, reaction * scale, du * scale, dv * scale]) * inv[i, None]
    scatter(x, i, delta)


def contacts(x, prev, obstacle, thickness, friction, bounce, free):
    # Cull distant vertices before exact closest-triangle queries.
    margin = thickness[:, None] + np.abs(x - prev)
    ok = free & np.all((x >= obstacle.v.min(0) - margin) & (x <= obstacle.v.max(0) + margin), axis=1)
    if not ok.any():
        return 0
    i = np.flatnonzero(ok)
    hit, w, q, _ = closest(obstacle, x[i])
    norm = unit(interp(obstacle.geometric_normals, obstacle.f[hit], w))
    signed = ((x[i] - q) * norm).sum(1)
    mask = signed < thickness[i]
    i, n = i[mask], norm[mask]
    v = x[i] - prev[i]
    normal = (n * v).sum(1)[:, None] * n
    x[i] += (thickness[i] - signed[mask])[:, None] * n - friction[i, None] * (v - normal)
    prev[i] = x[i] - (1 - friction[i, None]) * (v - normal) + bounce[i, None] * normal
    return len(i)


class Fabric:
    """One compiled cloth system can advance through arbitrary sampled poses."""

    def __init__(self, scene, recipes, r):
        fields(r, "kind " + DRAPE.replace("[", "").replace("]", ""))
        self.rule = r
        self.blocks = {}
        self.drivers = {}
        self.fixed = {}
        self.proxies = {}
        self.info = {}
        self.axis = basis(r["preserve_view"])[2] if "preserve_view" in r else None
        self.couple = positive(r["couple_mm"], "couple_mm") if "couple_mm" in r else None
        start = 0
        vertices = []
        mass = []
        lengths = []
        hinges_all = []
        pairs = []
        ks = []
        kb = []
        properties = []
        for panel in r["panels"]:
            fields(panel, PANEL)
            name = panel["part"]
            p = scene[name]
            require(name not in self.blocks and not p.locked and p.guide is None, "裁片重复或不可编辑")
            pattern = recipes.get("pattern." + name)
            flat = np.c_[pattern["flat_mm"], np.zeros(len(p.v))] if pattern else p.v
            low = p
            mapping = None
            if (
                "weld_mm" in panel
                or not igl.is_edge_manifold(p.f)[0]
                or (not pattern and "target_faces" in panel and len(np.unique(p.v, axis=0)) < len(p.v))
            ):
                require(not pattern, "已制版裁片请用缝合线连接，避免合并独立的版片")
                low, driver, nearest, self.info[name] = fabric_mesh.simulation_mesh(p, panel)
                self.proxies[name] = driver
                flat = low.v
            elif "target_faces" in panel:
                low = control(p, panel["target_faces"])[0]
                hit, w, _, _ = closest(p, low.v)
                self.drivers[name] = p.f[hit], w
                flat = interp(flat, p.f[hit], w)
                hit, w, at, _ = closest(low, p.v, panel.get("max_distance_mm"))
                tri = low.f[hit]
                mapping = tri, w, np.einsum("ijk,ik->ij", frame(low, tri), p.v - at)
            n = len(low.v)
            end = start + n
            section = slice(start, end)
            if name not in self.proxies:
                nearest = cKDTree(low.v).query(p.v)[1] if mapping else np.arange(n)
            self.blocks[name] = (section, low, nearest, mapping, pattern)
            vertices.append(low.v)
            e = igl.edges(low.f)
            pairs.append(e + start)
            lengths.append(
                np.linalg.norm(flat[e[:, 0]] - flat[e[:, 1]], axis=1)
                * positive(panel.get("ease", 1), "ease")
            )
            h = hinges(low.f)
            hinges_all.append(h + start)
            ks.extend([panel.get("stretch", 0.96)] * len(e))
            kb.extend([panel.get("bend", 0.24)] * len(h))
            weights = np.bincount(
                low.f.ravel(), np.repeat(igl.doublearea(flat, low.f) / 6, 3), minlength=n
            )
            require(np.all(weights > 0), "裁片含孤立点或退化面")
            density = positive(panel.get("density", 180), "density")
            weights *= density
            self.fixed[name] = np.zeros(len(p.v), bool)
            if panel.get("pins") is not None:
                pins = panel["pins"]
                idx = (
                    fabric_mesh.pin_indices(p, pins)
                    if isinstance(pins, dict) and "edge" not in pins
                    else self.edge(name, pins)
                )
                self.fixed[name][idx] = True
                weights[nearest[idx]] = 0.0
            mass.append(weights)
            properties.extend(
                [
                    [
                        panel.get("thickness_mm", 0.8),
                        panel.get("drag", 0.1),
                        panel.get("friction", 0.35),
                        panel.get("bounce", 0.05),
                        panel.get("follow", 0),
                        density,
                    ]
                ]
                * n
            )
            start = end
        require(
            self.blocks and set(self.blocks).isdisjoint(r.get("supports", [])), "裁片不能作为自身的支撑物"
        )
        self.x = np.vstack(vertices)
        self.previous = self.x.copy()
        self.mass = np.concatenate(mass)
        self.free = self.mass > 0
        self.inv = np.divide(1, self.mass, out=np.zeros_like(self.mass), where=self.free)
        self.h = np.vstack(hinges_all)
        a, b, c, d = self.h.T
        axis = unit(self.x[b] - self.x[a])
        u = unit(np.cross(axis, self.x[c] - self.x[a]))
        v = unit(np.cross(axis, self.x[a] - self.x[d]))
        self.cos = (u * v).sum(1)[:, None]
        self.sin = (np.cross(u, v) * axis).sum(1)[:, None]
        self.kb = np.array(kb)
        self.edges = len(ks)
        for seam in r.get("seams", []):
            fields(seam, "a b reverse gap_mm strength")
            left, right = [self.index(*seam[k]) for k in ("a", "b")]
            require(len(left) == len(right) and seam.get("gap_mm", 0) >= 0, "接缝点数量或间距无效")
            pairs.append(np.c_[left, right[::-1] if seam.get("reverse") else right])
            lengths.append(np.full(len(left), seam.get("gap_mm", 0)))
            ks.extend([seam.get("strength", 1)] * len(left))
        self.i, self.j = np.vstack(pairs).T
        self.rest = np.concatenate(lengths)
        self.ks = np.array(ks)
        self.thick, self.drag, self.mu, self.bounce, self.follow, self.density = np.asarray(properties).T
        require(
            all(
                np.all((x >= 0) & (x <= 1))
                for x in (self.drag, self.mu, self.bounce, self.follow, self.ks, self.kb)
            )
            and np.all(self.thick >= 0),
            "弹性、阻尼、摩擦和刚度需在 0 到 1 之间，厚度不能为负",
        )
        self.groups = []
        # Graph colouring permits exact, vectorised Gauss-Seidel length projection.
        for ids0 in (np.arange(self.edges), np.arange(self.edges, len(ks))):
            while len(ids0):
                chosen = np.zeros(len(ids0), bool)
                used = set()
                for k, (a, b) in enumerate(zip(self.i[ids0], self.j[ids0])):
                    if a not in used and b not in used:
                        chosen[k] = True
                        used.update((a, b))
                self.groups.append(ids0[chosen])
                ids0 = ids0[~chosen]
        self.exclude = set((np.minimum(self.i, self.j) * start + np.maximum(self.i, self.j)).tolist())
        self.last = self.x.copy()
        self.steps = 0

    def edge(self, name, edge):
        sl, low, nearest, _, pattern = self.blocks[name]
        require(pattern or isinstance(edge, list), "普通网格需要显式指定边缘顶点", "mapping", part=name)
        idx = pattern["edges"][edge] if isinstance(edge, str) else edge
        if isinstance(idx, dict):
            idx = pattern["edges"][idx["edge"]][slice(*idx["span"])]
        return ids(dict(vertices=idx), len(nearest))

    def index(self, name, edge):
        sl, _, nearest, _, _ = self.blocks[name]
        return nearest[self.edge(name, edge)] + sl.start

    def project(self, i, j, rest, k):
        d = self.x[j] - self.x[i]
        diff = (np.linalg.norm(d, axis=1) - rest) * k / np.maximum(self.inv[i] + self.inv[j], 1.0e-12)
        dv = unit(d) * diff[:, None]
        self.x[i] += self.inv[i, None] * dv
        self.x[j] -= self.inv[j, None] * dv

    def advance(self, scene, steps=1, dt=None):
        r = self.rule
        x = self.x
        dt = positive(dt or r.get("dt", 1 / 90), "dt")
        gravity = vec(r.get("gravity_mm_s2", [0, 0, -9810]))
        iterations = r.get("iterations", 10)
        require(all(isinstance(k, int) and k > 0 for k in (steps, iterations)), "模拟步数须为正整数")
        target = x.copy()
        for key, (sl, low, nearest, mapping, _) in self.blocks.items():
            if key in self.proxies:
                target[sl] = self.proxies[key] @ scene[key].v
            else:
                target[sl] = interp(scene[key].v, *self.drivers[key]) if mapping else scene[key].v
        count = 0
        for step in range(steps):
            anchor = self.last + (target - self.last) * ((step + 1) / steps)
            velocity = (x - self.previous) * (1 - self.drag[:, None]) ** (
                dt * 60 * 180 / self.density[:, None]
            )
            self.previous = x.copy()
            x += velocity + dt * dt * gravity
            x[~self.free] = anchor[~self.free]
            x[self.free] += ((anchor - x) * self.follow[:, None])[self.free]
            for _ in range(iterations):
                press(x, self.h, self.inv, self.kb, self.cos, self.sin)
                for g in self.groups:
                    self.project(self.i[g], self.j[g], self.rest[g], self.ks[g])
                if r.get("self_collision") and self.thick.max() > 0:
                    i, j = cKDTree(x).query_pairs(self.thick.max() * 2, output_type="ndarray").T
                    use = np.array([k not in self.exclude for k in i * len(x) + j], dtype=bool)
                    i, j = i[use], j[use]
                    dv = x[i] - x[j]
                    delta = np.maximum(0, self.thick[i] + self.thick[j] - np.linalg.norm(dv, axis=1))
                    correction = (
                        unit(dv) * (delta / np.maximum(1e-12, self.inv[i] + self.inv[j]))[:, None]
                    )
                    scatter(x, i, correction * self.inv[i, None])
                    scatter(x, j, -correction * self.inv[j, None])
                for name in r.get("supports", []):
                    count += contacts(
                        x, self.previous, scene[name], self.thick, self.mu, self.bounce, self.free
                    )
                if self.axis is not None:
                    x[:] = anchor + ((x - anchor) @ self.axis)[:, None] * self.axis
            self.steps += 1
        self.last = target
        self.contacts = count

    def reconcile(self, points, measure_only=False):
        seams = []
        for seam in self.rule.get("seams", []):
            (a, left), (b, right) = seam["a"], seam["b"]
            i, j = self.edge(a, left), self.edge(b, right)
            if seam.get("reverse"):
                j = j[::-1]
            seams.append((a, i, b, j, seam.get("gap_mm", 0.0), seam.get("strength", 1)))

        def delta(a, i, b, j, rest):
            d = points[b][j] - points[a][i]
            return d - unit(d) * rest

        if (self.drivers or self.couple or self.proxies) and seams and not measure_only:
            # A decimated edge and its high resolution counterpart need not
            # sample the same stations. Close the actual output seam too.
            for _ in range(6):
                for a, i, b, j, rest, k in seams:
                    first = (~self.fixed[a][i]).astype(float)[:, None]
                    second = (~self.fixed[b][j]).astype(float)[:, None]
                    correction = delta(a, i, b, j, rest) * k / np.maximum(1, first + second)
                    points[a][i] += first * correction
                    points[b][j] -= second * correction
        return max(
            (
                float(np.abs(np.linalg.norm(points[b][j] - points[a][i], axis=1) - rest).max())
                for a, i, b, j, rest, k in seams
            ),
            default=0.0,
        )

    def result(self, scene):
        points = {}
        out = {}
        coupled = {}
        if self.couple:
            query = np.vstack([scene[k].v for k in self.blocks])
            shifts = fabric_mesh.field(self.last, self.x - self.last, query, self.couple)
            limits = np.cumsum([len(scene[k].v) for k in self.blocks])[:-1]
            coupled = dict(zip(self.blocks, np.split(shifts, limits)))
        for name, (sl, low, nearest, mapping, _) in self.blocks.items():
            v = self.x[sl].copy()
            p = scene[name]
            if self.couple:
                v = p.v + coupled[name]
            elif name in self.proxies:
                spacing = self.info[name]["cell_mm"]
                move = v - self.last[sl]
                v = p.v + (
                    fabric_mesh.field(self.last[sl], move, p.v, 1.6 * spacing)
                    if spacing
                    else move[nearest]
                )
            elif mapping:
                tri, w, local = mapping
                v = interp(v, tri, w) + np.einsum("ijk,ij->ik", frame(replace(low, v=v), tri), local)
            if mapping or self.couple or name in self.proxies:
                fixed = self.fixed[name]
                v[fixed] = p.v[fixed]
                for key in self.rule.get("supports", []):
                    contacts(
                        v,
                        v.copy(),
                        scene[key],
                        self.thick[sl][nearest],
                        self.mu[sl][nearest],
                        self.bounce[sl][nearest],
                        ~fixed,
                    )
            if self.axis is not None:
                v = p.v + ((v - p.v) @ self.axis)[:, None] * self.axis
            points[name] = v
        self.reconcile(points)
        points, checks = fabric_finish.finish(self, scene, points)
        gap = self.reconcile(points, measure_only=True)
        metrics = {}
        for name, v in points.items():
            p = scene[name]
            peak = float(np.linalg.norm(v - p.v, axis=1).max())
            require(peak <= self.rule.get("limit_mm", np.inf), "布料位移超限", "constraint", peak_mm=peak)
            check = metrics[name] = dict(
                self.info.get(name, {}), peak_mm=peak, pinned=int(self.fixed[name].sum())
            )
            check["inverted_faces"] = int(len(fabric_finish.inversions(p, v)))
            e = igl.edges(p.f)
            length, now = [np.linalg.norm(x[e[:, 0]] - x[e[:, 1]], axis=1) for x in (p.v, v)]
            strain = np.abs(now - length) / np.maximum(1.0e-8, length)
            check["strain_p95"] = float(np.percentile(strain, 95))
            check["peak_strain"] = float(strain.max())
            check["axis_peak_mm"] = np.abs(v - p.v).max(axis=0).tolist()
            if self.axis is not None:
                check["protected_mm"] = float(
                    np.linalg.norm((v - p.v) @ basis(self.rule["preserve_view"])[:2].T, axis=1).max()
                )
                require(check["protected_mm"] < 1.0e-6, "接缝与投影约束不相容", "conflict", part=name)
            out[name] = replace(p, v=v)
        error = np.abs(np.linalg.norm(self.x[self.i] - self.x[self.j], axis=1) - self.rest)
        particle_gap = float(error[self.edges :].max(initial=0))
        require(gap <= self.rule.get("max_seam_mm", np.inf), "缝合间隙超限", "constraint", gap_mm=gap)
        strain = error[: self.edges] / np.maximum(self.rest[: self.edges], 1e-9)
        free = (self.free[self.i] | self.free[self.j])[: self.edges]
        return out, dict(
            steps=self.steps,
            particles=len(self.x),
            contacts=self.contacts,
            panels=metrics,
            intersections=checks,
            seam_error_mm=gap,
            particle_seam_mm=particle_gap,
            max_strain=float(strain[free].max(initial=0)),
            fixed_strain=float(strain[~free].max(initial=0)),
        )


def drape(ctx, r):
    key = key_of(r)
    for pair in r.get("prevent_new", []):
        for name in pair:
            ctx.part(name)
    for name in list(r.get("supports", [])) + [p["part"] for p in r["panels"]]:
        ctx.part(name)
    sim = Fabric(ctx.scene, ctx.state["recipes"], r)
    sim.advance(ctx.scene, r.get("steps", 36))
    out, stats = sim.result(ctx.scene)
    ctx.scene.update(out)
    ctx.state["recipes"]["cloth." + key] = r
    return dict(id=key, **stats)


def refit(before, scene, state, skip=None):
    """Replay only garments whose body, support or anchored seam has moved."""
    from ..topology import same_topology

    for entry in state["recipes"].values():
        if entry.get("kind") != "drape" or not entry.get("auto", True) or entry["id"] == skip:
            continue
        parts = {p["part"] for p in entry["panels"]}
        dependencies = set(entry.get("supports", []))
        dependencies.update(k for pair in entry.get("prevent_new", []) for k in pair if k not in parts)
        dependencies.update(link["parent"] for link in state["links"].values() if link["part"] in parts)
        require(
            (parts | dependencies) <= scene.keys(), "已保存的布料规则缺少部件", "mapping", id=entry["id"]
        )
        if not any(
            k in before
            and (not same_topology(before[k], scene[k]) or not np.array_equal(before[k].v, scene[k].v))
            for k in dependencies
        ):
            continue
        sim = Fabric(scene, state["recipes"], entry)
        sim.advance(scene, entry.get("steps", 36))
        updated, _ = sim.result(scene)
        scene = {**scene, **updated}
    return scene
