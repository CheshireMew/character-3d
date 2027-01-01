"""Validate the layout and construct the guide panels before surface fitting."""

import numpy as np

from . import designer_axis_guard as guard
from . import designer_layers as layers
from .designer_axis_flow import Surface
from .designer_axis_loft import assemble, layout_rails, prepare, smooth_rail, split_stations
from .designer_axis_solid import section
from .designer_axis_types import identifier, number, vector
from .designer_groom import CurlPanel, DrapedPanel, Lining, Mantle, flow_panels
from .geometry import basis
from .hair.forked import loft
from .hair.geometry import length, smoother
from .validation import fields, require


def value(spec, key, default, low, high):
    x = spec.get(key, default)
    require(number(x) and low <= x <= high, f"{key} 应在 {low} 到 {high} 范围内")
    return x


def settings(layout):
    fields(
        layout,
        "panels seams step columns minimum clearance level maxTriangles seamTolerance seat surface guard mantle over cohesion fairDepth joinRoots",
    )
    value(layout, "seamTolerance", 1, 0, 50)
    value(layout, "seat", 0.2, 0.01, 10)
    value(layout, "cohesion", 0, 0, 1)
    value(layout, "fairDepth", 0, 0, 1)
    require(type(layout.get("joinRoots", False)) is bool, "joinRoots 需要布尔值")
    guard.limits(layout.get("guard", {}))
    if "mantle" in layout:
        Mantle(layout["mantle"])
        require("surface" in layout, "绕头曲面需要曲面模式")
    if "surface" in layout:
        Surface(layout["surface"])
        require(
            not {"panels", "seams", "seamTolerance"} & layout.keys(),
            "曲面模式按 flow 主轴从内到外排列，请勿混用手绘发面配置",
        )
        panels = []
    else:
        require("over" not in layout, "over 需要曲面模式")
        panels = layout.get("panels")
        require(isinstance(panels, list) and 1 <= len(panels) <= 64, "需要 1 到 64 组发面")
    seen = set()
    names = set()
    for p in panels:
        fields(p, "id roots view cuts lift cheek depth rootWidth arch groove")
        roots = p.get("roots")
        require(
            isinstance(roots, list)
            and roots
            and all(isinstance(x, str) for x in roots)
            and len(set(roots)) == len(roots)
            and not seen.intersection(roots),
            "发面需要互不重复的主轴",
        )
        seen.update(roots)
        name = p.get("id", roots[0])
        require(
            (identifier(name) or (isinstance(name, str) and name.endswith("~") and identifier(name[:-1])))
            and name not in names,
            "发面编号无效或重复",
        )
        names.add(name)
        require(p.get("view", "front") in ("front", "back", "side", "left"), "发面方向无效")
        require(isinstance(p.get("cuts", {}), dict), "cuts 需要按相邻轴编号指定")
        for ids, pair in p.get("cuts", {}).items():
            require(
                len(ids.split("/")) == 2 and vector(pair, 2) and 0.04 <= pair[0] < 1 and 0 <= pair[1] <= 40,
                "分缝使用 轴/轴: [开叉比例, 中段缝宽毫米]",
            )
        value(p, "lift", 0, -30, 45)
        value(p, "cheek", 0, -40, 40)
        value(p, "depth", 0, -100, 100)
        value(p, "rootWidth", 1, 0.2, 80)
        value(p, "arch", 0, -35, 35)
        value(p, "groove", 0, 0, 0.5)
    require(isinstance(layout.get("seams", []), list), "seams 需要数组")
    for row in layout.get("seams", []):
        require(
            isinstance(row, list)
            and len(row) in (4, 5)
            and all(isinstance(k, str) and k in names for k in row[:2])
            and row[0] != row[1]
            and vector(row[2:4], 2)
            and 0.03 < row[2] <= 1
            and 0 <= row[3] <= 20
            and (len(row) == 4 or number(row[4]) and 0 <= row[4] <= 1),
            "接缝需要 [左发面, 右发面, 覆盖比例, 重叠毫米, 可选左侧承担比例]",
        )
    for key, d, lo, hi in (
        ("step", 11, 3, 30),
        ("minimum", 1, 0.1, 25),
        ("clearance", 0.65, 0, 10),
        ("level", 1, 0, 1),
        ("columns", 3, 2, 10),
        ("maxTriangles", 20000, 64, 1000000),
    ):
        val = value(layout, key, d, lo, hi)
        if key in ("level", "columns", "maxTriangles"):
            require(type(val) is int, f"{key} 需要整数")
    return panels


class Panel:
    def __init__(self, curves, p, sections):
        self.spec = p
        self.name = p.get("id", p["roots"][0])
        rows = [row for k in p["roots"] for row in curves if row["root"] == k]
        require({r["root"] for r in rows} == set(p["roots"]), f"{self.name} 包含无效的主轴")
        group = rows[0]["group"]
        default = "back" if group == "back" else "front"
        if group in ("side", "temple"):
            default = "side" if rows[0]["samples"][-1][0] >= 0 else "left"
        self.view = p.get("view", default)
        self.x, _, self.z = basis(self.view)
        self.sign = 1 if self.view in ("front", "side") else -1
        specs = {r["id"]: section(r, {**r["section"], **sections.get(r["id"], {})}) for r in rows}
        self.tracks, self.step = prepare(rows, specs)
        ids = [a.id for a in self.tracks]
        self.ids = ids
        for r in rows:
            validate_flow(np.asarray(r["samples"]), r["id"], self.x)
        overrides = {}
        self.gaps = {}
        for key, (u, gap) in p.get("cuts", {}).items():
            a, b = key.split("/")
            require(
                a in ids and b in ids and abs(ids.index(a) - ids.index(b)) == 1,
                f"{key} 不是相邻发尖，顺序为 {ids}",
            )
            k = max(ids.index(a), ids.index(b))
            n = min(t.end for t in self.tracks[k - 1 : k + 1])
            overrides[k] = max(4, min(n - 5, round(u * n)))
            self.gaps[k] = gap
        self.cuts = split_stations(self.tracks, overrides)
        self.rails = layout_rails(self.tracks, self.cuts, self.step)
        # Front and side drawing planes have the opposite handedness to
        # back and left. All subsequent silhouette operations use screen X.
        left, right = self.edge(-1), self.edge(1)
        width = p.get("rootWidth", max(1.6, (right[0] - left[0]) @ self.x))
        mid = (left[0] + right[0]) * 0.5
        for side, rail in [(-1, left), (1, right)]:
            t = np.linspace(0, 1, len(rail))
            rail += (mid + side * self.x * (width * 0.5) - rail[0]) * (1 - smoother(t / 0.22))[:, None]
        for (i, side), rail in self.rails.items():
            t = np.linspace(self.cuts[i if side < 0 else i + 1] / self.tracks[i].end, 1, len(rail))
            puff = np.sin(np.pi * np.minimum(1, t / 0.66)) ** 2
            depth = p.get("depth", 0) + p.get("lift", 0) * puff
            rail += np.asarray(depth)[:, None] * self.z
            rail -= (
                smoother((t - 0.58) / 0.42)[:, None]
                * np.sign(rail[-1, 0])
                * p.get("cheek", 0)
                * np.array([1, 0, 0])
            )

    def edge(self, side):
        side *= self.sign
        return self.rails[0 if side < 0 else len(self.tracks) - 1, side]

    def net(self, layout):
        config = assemble(self.tracks, self.cuts, self.rails, self.step, gaps=self.gaps)

        def sparse(node):
            a, b = node["guides_mm"]
            middle = 0.5 * (a + b)
            dist = length(np.diff(middle, axis=0)).sum()
            # A short strip may be highly curved. Bound the turn per row
            # independently of physical length.
            d = np.diff(middle, axis=0)
            tangent = d / np.maximum(1e-8, length(d)[:, None])
            turn = length(np.diff(tangent, axis=0)).sum()
            n = int(np.ceil(np.hypot(dist / layout.get("step", 11), turn / 0.39)))
            node["steps"] = min(512, max(2 if "forks" in node else 4, n))
            if "forks" in node:
                node["groove"] = self.spec.get("groove", 0.0)
            for sub in node.get("forks", []):
                sparse(sub)

        sparse(config)
        config["columns"] = layout.get("columns", 3)
        config["id"] = "hair." + self.name
        config["fair_mm"] = min(3.5, layout.get("step", 11) * 0.24)
        net = loft(config, match_depth=True, cage=True)
        # Curve broad sheets over the head without changing the silhouette.
        if self.spec.get("arch"):
            x = net.vertices @ self.x
            span = max(1, np.ptp(x))
            net.vertices[:] += self.spec["arch"] * (1 - ((x - x.mean()) * 2 / span) ** 2)[:, None] * self.z
        return net


def join(a, b, until, overlap, share=0.5):
    """Meet the two projected shoulders up to a specified parting height."""
    require(a.view == b.view, "同一接缝需要相同的视角")
    left, right = a.edge(1), b.edge(-1)
    height = min(left[0, 2] - left[-1, 2], right[0, 2] - right[-1, 2])
    require(height > 0.1, "接缝两侧需要从上向下的外轮廓")
    top = max(left[0, 2], right[0, 2])

    def at(edge, z):
        order = np.argsort(edge[:, 2])
        return np.interp(z, edge[order, 2], edge[order] @ a.x)

    moves = []
    for edge, side in ((left, 1), (right, -1)):
        u = (top - edge[:, 2]) / height
        f = 1 - smoother((u - until + 0.045) / 0.18)
        gap = at(right, edge[:, 2]) - at(left, edge[:, 2])
        amount = (share if side > 0 else 1 - share) * np.maximum(gap + overlap, 0) * f
        amount *= 1 - smoother((u - 0.88) / 0.12)
        moves.append(smooth_rail((amount * side)[:, None] * a.x, max(0.8, len(edge) * 0.03)))
    left += moves[0]
    right += moves[1]


def validate_flow(path, name, horizontal):
    """Reject rapid alternating bends and isolated terminal kinks, not long curls."""
    from .hair.geometry import arc

    u = arc(path)
    n = int(np.clip(np.ceil(length(np.diff(path, axis=0)).sum() / 3), 10, 80))
    s = np.linspace(0, 1, n + 1)
    pts = np.array([np.interp(s, u, x) for x in path.T]).T
    delta = np.diff(pts, axis=0)
    flat = np.c_[delta @ horizontal, -delta[:, 2]]
    if np.min(length(flat)) < 0.15 * np.mean(length(delta)):
        return
    angles = np.unwrap(np.arctan2(flat[:, 1], flat[:, 0]))
    turning = np.diff(angles)
    require(
        np.max(abs(turning[-max(2, n // 6) :])) < np.radians(62),
        f"{name} 末端急折，请提前开始回弯",
    )
    for k in range(max(1, n - 13)):
        segment = turning[k : k + 12]
        runs = np.split(segment, np.flatnonzero(np.diff(np.signbit(segment))) + 1)
        large = [r for r in runs if abs(r.sum()) > np.radians(23)]
        require(len(large) < 3, f"{name} 局部连续来回弯折，请拉开波峰间距")


def seam_gap(a, b, model, until):
    """Measure the actual facing outlines in the registered view after subdivision."""
    ea, eb = a.edge(1), b.edge(-1)
    z0 = min(ea[0, 2], eb[0, 2])
    h = min(ea[0, 2] - ea[-1, 2], eb[0, 2] - eb[-1, 2])
    z = np.linspace(z0 - 0.01, z0 - h * until, 80)

    def edge(panel, sign):
        mesh = model["hair." + panel.name]
        pairs = mesh.f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
        x = mesh.v @ a.x
        y = mesh.v[:, 2]
        lo, hi = pairs.T
        result = []
        for height in z:
            hit = (y[lo] <= height) & (height < y[hi])
            i, j = lo[hit], hi[hit]
            if not len(i):
                continue
            result.append(max(sign * (x[i] + (x[j] - x[i]) * (height - y[i]) / (y[j] - y[i]))))
        require(len(result) == len(z), f"{panel.name} 缺少连续根部截面")
        return np.asarray(result)

    return round(float(np.max(-edge(a, 1) - edge(b, -1), initial=0)), 3)


def layout_panels(curves, layout, sections, bob):
    mantle = None
    specs = settings(layout)
    chosen = {k for s in specs for k in s["roots"]}
    require(
        isinstance(sections, dict) and sections.keys() <= {r["id"] for r in curves if r["root"] in chosen},
        "截面编号无效",
    )
    for opts in sections.values():
        fields(opts, "width thickness taper twist")
    if "surface" in layout:
        surface = Surface(layout["surface"])
        panels, mantle = flow_panels(layout, (r for r in curves if "flow" in r), surface, bob=bob)
        require(panels, "曲面模式至少需要一条含 flow 参数的主轴")
        panels = layers.stack(panels, layout.get("over", []))
        if layout.get("mantle", {}).get("lining") is not None:
            require(all(p.name != Lining.name for p in panels), "underlayer 已用于连续底层")
            pos = next(
                (i for i, p in enumerate(panels) if isinstance(p, (DrapedPanel, CurlPanel))),
                len(panels),
            )
            if "part" in layout["mantle"]:
                pos = 0
            panels.insert(pos, Lining(mantle))
    else:
        panels = [Panel(curves, p, sections) for p in specs]
    index = {p.name: p for p in panels}
    for a, b, *seam in layout.get("seams", []):
        join(index[a], index[b], *seam)
    return panels, mantle, index
