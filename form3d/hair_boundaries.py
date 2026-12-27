"""Rebuild inked, variable-width locks from a standalone two-dimensional flow score.

No source region, silhouette, image or outline mask is part of the solver.
An oriented cross-section uses +[dy,-dx] for the viewer's left when
travelling from root to tip in y-down image coordinates.
"""

import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from .correspondence import unit
from .geometry import require
from .hair_tree import directions, flatten, length, resample
from .vector_hair import drawpath, fair, fmt

PROFILE = "form3d.ribbon-input.1"
BOUNDARIES = "form3d.hair-boundaries.1"


def chain(d):
    return next(flatten(d, 2.5))


def profile(v, links):
    info = links["observations"]
    types = {t["id"]: t["zone"] for t in links["tracks"]}
    locks = {}
    for k, lock in v["locks"].items():
        require(k in info and info[k]["view"] == v["id"], f"{k} 找不到对应的视图走向")
        pieces = info[k]["pieces"]
        pre = pieces[0]["d"] if not lock["parent"] and pieces[0]["kind"] == "root" else ""
        post = pieces[-1]["d"] if pieces[-1]["kind"] == "tip" else ""
        if pre and np.linalg.norm(chain(pre)[-1] - chain(lock["d"])[0]) > 2:
            pre = ""
        if post and np.linalg.norm(chain(post)[0] - chain(lock["d"])[-1]) > 2:
            post = ""
        zone = types[lock["tracks"][0]]
        locks[k] = {
            "name": info[k]["name"],
            "parent": lock["parent"],
            "depth": lock["depth"],
            "zone": zone,
            "d": lock["d"],
            "root": pre,
            "tip": post,
            "width_scale": 1.0,
        }
    crosses = [
        {"over": v["owner"][x["over"]], "under": v["owner"][x["under"]], "at": x["at"]}
        for x in v["crossings"]
    ]
    return {
        "id": v["id"],
        "name": v["name"],
        "landmarks": {"part": links["frames"][v["id"]]["part"]},
        "locks": locks,
        "crossings": crosses,
    }


def read_guides(tree, links):
    require(
        tree["format"] == "form3d.hair-tree.1"
        and links["format"] == "form3d.hair-correspondence.1"
        and links["size"] == tree["size"],
        "需要配套的二维树和走向",
    )
    return {"format": PROFILE, "size": tree["size"], "views": [profile(v, links) for v in tree["views"]]}


def centre(s, landmarks):
    core = chain(s["d"])
    before = chain(s["root"]) if s["root"] else core[:1]
    after = chain(s["tip"]) if s["tip"] else core[-1:]
    line = np.vstack([before[:-1], core, after[1:]])
    part = np.array(landmarks["part"])
    z = s["zone"]
    if not s["parent"] and z == "nape":
        # Tuck the inner row underneath the longer outer locks.
        stem = (part - line[0]) * 0.21
        line = np.vstack([line[0] + stem, line])
    if (
        not s["parent"]
        and s["root"]
        and z == "fan"
        and np.dot(unit(core[min(8, len(core) - 1)] - core[0]), unit(core[0] - before[0])) < -0.2
    ):
        # A reversed guess for a hidden root can run right back along its own path.
        before = np.linspace(part, core[0], 12)
        line = np.vstack([before[:-1], core, after[1:]])
    if not s["parent"] and z == "back" and s["root"] and np.linalg.norm(line[0] - part) < 60:
        line = np.vstack([part, line])
    if not s["parent"] and z == "fringe" and np.linalg.norm(core[0] - part) < 63:
        line = np.vstack([part, core, after[1:]])
        before = line[:2]
    elif not s["parent"] and not s["root"]:
        p = line[0]
        if z == "back" and np.linalg.norm(p - part) < 62:
            line += np.maximum(0, 1 - np.linspace(0, 1, len(line)) / 0.21)[:, None] ** 2 * (part - p)
        elif z == "curl":
            line = np.vstack([p + [0, 31], line])
        elif z in ("fan", "outer"):
            # Bend the inside of each crown lock back under the part.
            u = unit(line[min(10, len(line) - 1)] - p)
            base = p + [0, 57]
            if np.linalg.norm(part - p) < 90 and part[1] - p[1] > 16:
                base = part + [0, 8]
            base[0] -= np.sign(u[0]) * 8
            line = np.vstack([base, p - 9 * u, line])
    span = length(line)
    sigma = np.clip(0.05 * span, 5, 23)
    points = resample(line, 2.6)
    p = fair(points, sigma / 2.6)
    if s["parent"]:
        # Preserve the inherited departure tangent as well as the join.
        t = np.linspace(0, 1, len(p))[:, None]
        w = np.minimum(t * 6, 1)
        p = p * w + (1 - w) * fair(points, 1.35)
    p = resample(p, 3.0)
    # A guessed root sitting above the part would read as a second tip.
    # Join it to the part with a soft arch, stopping at the first observed point.
    if (
        s["root"]
        and z in ("outer", "fringe")
        and p[0, 1] < part[1] - 25
        and np.linalg.norm(p[0] - part) < 180
    ):
        observed = np.argmin(np.linalg.norm(p - core[0], axis=1))
        i = min(observed, np.argmax(p[:, 1] > p[0, 1] + 38))
        if i > 0:
            t = np.linspace(0, 1, 40)[:, None]
            ctrl = p[0] + [0.19 * (part[0] - p[0, 0]), -14]
            arch = (1 - t) ** 2 * part + 2 * t * (1 - t) * ctrl + t**2 * p[i]
            p = resample(fair(resample(np.vstack([arch, p[i + 1 :]]), 3.0), 6.0), 3.0)
    first = int(np.argmin(np.linalg.norm(p - core[0], axis=1)))
    last = first + int(np.argmin(np.linalg.norm(p[first:] - core[-1], axis=1)))
    return p, first / (len(p) - 1), last / (len(p) - 1), length(core)


class Flow:
    def __init__(self, k, s, landmarks):
        self.key = k
        self.s = s
        self.zone = s["zone"]
        self.parent = s["parent"]
        if landmarks is None:
            self.p = resample(chain(s["d"]), 3.0)
            self.layer = s["priority"]
            self.palette = s["palette"]
        else:
            self.p, self.head, self.stop, self.exposed = centre(s, landmarks)
            self.part_distance = np.linalg.norm(self.p[0] - landmarks["part"])
            self.stem = not s["root"] and not self.parent
        self.refresh()
        if landmarks is not None:
            self.style()

    def refresh(self):
        self.span = length(self.p)
        require(np.isfinite(self.p).all() and self.span > 1e-5, f"{self.key} 主线退化")
        self.t = np.linspace(0, 1, len(self.p))
        self.tan = directions(self.p)
        self.left = self.tan[:, ::-1] * [1, -1]
        self.tree = cKDTree(self.p)

    def style(self):
        self.palette = "lilac"
        z = self.zone
        n = self.s["name"]
        m = self.exposed
        span = self.span
        anchor = self.stem
        if z == "curl":
            r = 30
            layer = 31
        elif z == "fan":
            r = 26 if span > 175 else 20
            layer = 37
        elif z == "fringe":
            r = np.clip(m * 0.096, 25, 54) if anchor else np.clip(m * 0.085, 10, 33)
            layer = 53 if anchor else 41
            if "横" in n and not anchor:
                r = 11
                layer = 71
            if "斜压" in n:
                layer = 66
            if "底" in n:
                layer = 42
            if "内片" in n:
                r *= 0.85
        elif z == "cheek":
            r = np.clip(0.058 * span + 0.026 * m, 20, 49)
            layer = 43 + 0.011 * m
            if "颌" in n or "鬓" in n:
                layer -= 8
        elif z == "back":
            r = np.clip(0.105 * m, 38, 76) if anchor else np.clip(0.060 * span + 0.020 * m, 19, 54)
            layer = 52 if anchor else 41
            if "横" in n or "细挑" in n:
                layer = 66
                r = 11
            if "回锋" in n or "挑" in n:
                r *= 0.72
            if "中心" in n:
                layer = 58
            if "中心" in n and "尖" in n:
                layer = 63
                r *= 1.3
            if "主束" in n and anchor:
                r *= 0.77
        elif z == "outer":
            r = np.clip(0.059 * span + 0.015 * m, 23, 52)
            layer = 31 + m * 0.009
            if "飘" in n or "横" in n or "宽" in n:
                layer += 9
            if anchor:
                layer = 38
            if "横掠" in n:
                r = 30
                layer = 56
        else:
            r = np.clip(span * 0.074 + 3, 17, 29)
            layer = 4 + 0.019 * m
        if any(w in n for w in ("细", "短", "窄", "小", "薄", "下挑", "耳后次")):
            r *= 0.64
        if any(
            w in n
            for w in (
                "外飘",
                "外翻",
                "外环",
                "飘束",
                "耳下外弧",
                "外掠",
                "环",
                "耳侧外",
                "外披",
                "外弧",
                "耳后横",
            )
        ):
            r *= 0.46
        if z == "outer" and not anchor and "横掠" not in n:
            r *= 0.82
        if z == "fringe" and anchor:
            r *= 0.86
        if self.parent:
            r = np.clip(0.077 * m + 5, 10, 39)
            layer -= 5
        self.width = float(r)
        self.layer = layer
        if z == "nape":
            self.palette = "blue"
        elif any(
            x in n
            for x in (
                "内片",
                "细",
                "底",
                "挑",
                "中束",
                "回锋",
                "内层",
                "短",
                "下颊",
                "长披",
                "内弯",
                "次弧",
                "次束",
                "中片",
            )
        ):
            self.palette = "peach"
        if (
            "桃尖" in n
            or z in ("back", "fringe")
            and any(x in n for x in ("拱", "底层", "侧束", "内束", "短尖", "右中回锋"))
        ):
            self.palette = "peach"


def build_profile(a, pool):
    # Interpolate a sparse asymmetric radius function. Sample the free
    # distance to the next compatible guide on each side of a normal.
    t = a.t
    z = a.zone
    left = a.left
    w = a.width
    dists = np.full((len(t), 2), np.inf)
    preserve = np.full_like(dists, np.inf)
    for b in pool:
        if a == b or (z == "nape") != (b.zone == "nape") or "curl" in (z, b.zone):
            continue
        if b.width < w * 0.25:
            continue
        if (np.maximum(a.p.min(0) - b.p.max(0), b.p.min(0) - a.p.max(0)) > w * 4).any():
            continue
        dist, j = b.tree.query(a.p)
        delta = b.p[j] - a.p
        along = np.sum(delta * a.tan, axis=1)
        across = np.sum(delta * left, axis=1)
        parallel = (b.tan[j] * a.tan).sum(1)
        ok = (np.abs(along) < 9 + 0.42 * dist) & (parallel > 0.45) & (dist < 4 * w) & (dist > 6)
        for k, s in enumerate((1, -1)):
            mask = ok & (s * across > 0)
            dists[mask, k] = np.minimum(
                dists[mask, k], (0.66 * dist[mask] + 4.0) * (2 * w / (b.width + w)) ** 0.48
            )
            if b.rank < a.rank:
                seen = mask & (b.t[j] > b.head + 0.045) & (b.t[j] < b.stop) & (t > 0.12) & (parallel > 0.72)
                preserve[seen, k] = np.minimum(preserve[seen, k], np.abs(across[seen]) * 0.82)
    # Let broad locks cover the inner mass. Reduce weight on the outer edge.
    desired = np.where(np.isfinite(dists), np.clip(dists, 0.67 * w, 1.49 * w), 0.95 * w)
    desired = np.minimum(desired, np.maximum(preserve, 0.48 * w))
    desired = gaussian_filter1d(desired, len(t) * 0.10, axis=0)
    stations = np.linspace(0.0, 1.0, 11)
    radii = np.column_stack([np.interp(stations, t, col) for col in desired.T])
    if z == "curl":
        taper = [0, 0.72, 0.95, 1, 1, 0.95, 0.81, 0.68, 0.53, 0.31, 0]
    elif a.parent:
        taper = [0, 0.52, 0.82, 0.98, 1, 1, 0.95, 0.89, 0.64, 0.36, 0]
    elif a.stem:
        taper = [0, 0.65, 1.0, 1.14, 1.14, 1.06, 0.95, 0.77, 0.52, 0.27, 0]
    else:
        taper = [0, 0.64, 0.94, 1.13, 1.17, 1.09, 0.98, 0.78, 0.55, 0.27, 0]
    if a.stem and z in ("fan", "outer"):
        taper = [0, 1.10, 1.19, 1.14, 1.06, 0.90, 0.77, 0.67, 0.54, 0.31, 0]
        if z == "outer":
            taper[:5] = [0, 1.65, 1.40, 1.21, 1.1]
    if z == "fan":
        radii[4:10] *= 1.15
    if z == "outer":
        radii[5:10] *= 0.81
    if z in ("fringe", "back", "cheek"):
        radii[6:10] *= [[0.90], [0.83], [0.80], [0.83]]
    if z == "nape" and not a.parent:
        # Keep neighbouring tips together until their last bend. The tucked
        # side can take up room without widening the exposed edge as much.
        space = np.where(np.isfinite(dists), dists, w)
        space = gaussian_filter1d(space, len(t) * 0.047, axis=0)
        reach = np.column_stack([np.interp(stations, t, col) for col in space.T])
        radii[4:10] = np.maximum(radii[4:10], np.clip(reach[4:10], 0.87 * w, 1.9 * w))
        taper = [0, 1.32, 1.45, 1.47, 1.44, 1.38, 1.23, 1.06, 0.81, 0.42, 0]
    if a.parent:
        # The daughter emerges inside the parent, close to its tangent.
        parent = a.mother
        j = a.join
        waist = np.interp(parent.t[j], stations, np.mean(parent.widths, 1))
        radii[:3] = np.minimum(radii[:3], np.maximum(waist * 0.85, 0.42 * w))
    widths = radii * np.array(taper)[:, None]
    # Spread the outgoing arcs across the top of a wide central part.
    if z == "fan" and a.part_distance < 24:
        widths *= 1.085
    if z == "fringe" and a.stem and a.part_distance < 12:
        rise = a.p[0, 1] - a.p[min(14, len(a.p) - 1), 1]
        if rise > -5 or ("内片" in a.s["name"] and abs(a.tan[2, 0]) > 0.7):
            widths[1:4] *= [[1.32], [1.14], [1.02]]
        if rise > 7:
            widths[1:3] = np.maximum(widths[1:3], [[23, 23], [29, 29]])
    return widths


def offset(a, widths, trim):
    p = a.p
    t = a.t
    radii = PchipInterpolator(np.linspace(0, 1, len(widths)), widths, axis=0)(t)
    h = a.span / (len(p) - 1)
    curvature = (np.gradient(a.tan, axis=0) * a.left).sum(1) / h
    # On the inside of a bend an excessive offset would turn backwards.
    limit = 0.79 / np.maximum(np.column_stack([curvature, -curvature]), 0.00001)
    radii = gaussian_filter1d(radii, min(3, len(p) * 0.035), axis=0)
    # Bound how quickly a sharp bend can pinch either edge.
    steps = np.arange(len(p))[:, None] * h * 0.66
    limit = np.minimum(
        np.minimum.accumulate(limit - steps, axis=0) + steps,
        np.minimum.accumulate((limit + steps)[::-1], axis=0)[::-1] - steps,
    )
    radii = np.minimum(limit, radii * trim[:, None])
    radii = np.minimum(limit, gaussian_filter1d(radii, 2.0, axis=0))
    radii[[0, -1]] = 0
    return [
        fair(p + s * a.left * radius[:, None], max(1.4, min(4, len(p) * 0.035)))
        for s, radius in zip((1, -1), radii.T)
    ]


def order(view, pool):
    blockers = {k: set() for k in pool}
    for c in view["crossings"]:
        blockers[c["over"]].add(c["under"])
    out = []
    while blockers:
        ready = [k for k in blockers if not blockers[k]]
        require(ready, "遮挡顺序有环")
        k = min(ready, key=lambda k: (pool[k].layer, k))
        out.append(k)
        del blockers[k]
        for pending in blockers.values():
            pending.discard(k)
    return out


def setup(view):
    pool = {}
    for k, s in sorted(view["locks"].items(), key=lambda item: item[1]["depth"]):
        a = pool[k] = Flow(k, s, view.get("landmarks"))
        if a.parent:
            require(a.parent in pool and a.parent != k, f"{k} 父束或层级有误")
            parent = a.mother = pool[a.parent]
            _, i = parent.tree.query(a.p[0])
            a.join = i
            if "join" in s:
                require(0 <= s["join"] <= 1, f"{k} 分叉参数应在 0 与 1 之间")
                i = a.join = round(s["join"] * (len(parent.p) - 1))
            dist = a.t * a.span
            aligned = parent.p[i] + dist[:, None] * parent.tan[i]
            effect = np.exp(-((dist / min(24, a.span * 0.19)) ** 2))
            if "join" in s:
                effect = np.exp(-((dist / min(12, a.span * 0.11)) ** 2))
            a.p = resample(a.p + (aligned - a.p) * effect[:, None], 3.0)
            a.refresh()
    for i, k in enumerate(order(view, pool)):
        pool[k].rank = i
    return pool


def expose(view, pool):
    """Promote buried guides only when their neighbours stay readable.

    A 32-bit mask records which samples of a guide a candidate layer covers.
    Explicit crossings are inviolable. Hidden root and tip guesses cannot
    earn visibility, although their drawn widths can obscure another lock.
    """
    seq = sorted(pool, key=lambda k: pool[k].rank)
    stops = {(c["under"], c["over"]) for c in view["crossings"]}
    covered = {k: {} for k in seq}
    for k, a in pool.items():
        ind = np.rint(np.linspace(a.head, a.stop, 34)[1:-1] * (len(a.p) - 1)).astype(int)
        xy = a.p[ind]
        for j, b in pool.items():
            if k == j:
                continue
            if (np.maximum(xy.min(0) - b.p.max(0), b.p.min(0) - xy.max(0)) > b.widths.max()).any():
                continue
            d, idx = b.tree.query(xy)
            side = np.sum((xy - b.p[idx]) * b.left[idx], axis=1)
            w = np.where(
                side > 0, *[np.interp(b.t[idx], np.linspace(0, 1, len(col)), col) for col in b.widths.T]
            )
            if np.any(d < w):
                covered[k][j] = int.from_bytes(np.packbits(d < w).tobytes(), "little")

    def occluded(k, near):
        mask = 0
        for j in near:
            mask |= covered[k].get(j, 0)
        return mask

    def utility(mask):
        return (1 - mask.bit_count() / 32) ** 0.5

    for k in list(seq):
        a = pool[k]
        if a.zone in ("fan", "curl"):
            continue
        i = seq.index(k)
        base = utility(occluded(k, seq[i + 1 :]))
        if base > 0.42:
            continue
        best = 0.12
        target = i
        cost = 0.0
        for m in range(i + 1, len(seq)):
            j = seq[m]
            b = pool[j]
            if j == a.parent or (k, j) in stops or (a.zone == "nape") != (b.zone == "nape"):
                break
            near = seq[m + 1 :]
            mask = occluded(j, near)
            cost += utility(mask) - utility(mask | covered[j].get(k, 0))
            cost += 0.004 + 0.006 * max(0, b.layer - a.layer - 4)
            gain = utility(occluded(k, near)) - base - cost
            if gain > best:
                target = m
                best = gain
        if target != i:
            seq.insert(target, seq.pop(i))
    for i, k in enumerate(seq):
        pool[k].rank = i


def fill_nape(pool):
    """Reserve coverage across the inner row at equal image heights.

    Two curls bending towards each other can be close at the tips but
    far apart higher up. Nearest-guide distance alone misses that space.
    """
    rows = [a for a in pool.values() if a.zone == "nape" and not a.parent]
    for a in rows:
        for station in (5, 6, 7, 8):
            j = round((len(a.p) - 1) * station / 10)
            x, y = a.p[j]
            if a.tan[j, 1] < 0.45:
                continue
            reach = np.full(2, np.inf)
            for b in rows:
                if a == b:
                    continue
                yy = b.p[:, 1]
                ok = np.flatnonzero((yy[:-1] <= y) & (yy[1:] > y))
                if not len(ok):
                    continue
                i = ok[0]
                q = b.p[i, 0] + (y - yy[i]) / (yy[i + 1] - yy[i]) * (b.p[i + 1, 0] - b.p[i, 0])
                dx = q - x
                if abs(dx) < 5:
                    continue
                side = int(dx < 0)
                reach[side] = min(reach[side], abs(dx))
            room = (reach > 32) & (reach < 125) & (reach[::-1] < 125)
            target = reach * a.tan[j, 1] * (0.62 if station < 8 else 0.55)
            target = np.minimum(target, np.minimum(1.68 * a.widths[station], a.widths[station - 1] * 1.06))
            a.widths[station, room] = np.maximum(a.widths[station, room], target[room])


def prepare(tree, links):
    """Calibrate guides once, dropping all source references before drawing."""
    spec = read_guides(tree, links)
    for view in spec["views"]:
        pool = setup(view)
        for a in pool.values():
            a.widths = build_profile(a, pool.values())
        expose(view, pool)
        for a in pool.values():
            # Re-estimate margins against the definitive paint order.
            a.widths = build_profile(a, pool.values())
        fill_nape(pool)
        for a in pool.values():
            s = a.s
            row = {
                "name": s["name"],
                "zone": a.zone,
                "palette": a.palette,
                "priority": a.rank,
                "parent": a.parent,
                "depth": s["depth"],
                "d": drawpath(a.p, 0.12),
                "widths": a.widths.round(2).tolist(),
                "width_scale": 1.0,
            }
            if a.parent:
                row["join"] = round(float(a.mother.t[a.join]), 6)
            view["locks"][a.key] = row
        view.pop("landmarks")
    return spec


def edges(left_points, right_points, tol=0.38):
    left = drawpath(left_points, tol)
    right = drawpath(right_points, tol)
    pts = np.fromstring(right[1:].replace("C", " "), sep=" ").reshape(-1, 2)
    return left, right, left + "C" + fmt(pts[-2::-1].ravel()) + "Z"


def intersections(points):
    a, b = points[:-1], points[1:]
    lo = np.minimum(a, b)
    hi = np.maximum(a, b)
    box = (lo[:, None, 0] <= hi[None, :, 0]) & (lo[:, None, 1] <= hi[None, :, 1])
    i, j = np.nonzero(np.triu(box & box.T, 2))

    def cross(x, y):
        return x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0]

    def spans(u, v):
        return cross(b[u] - a[u], a[v] - a[u]) * cross(b[u] - a[u], b[v] - a[u]) < 0

    ok = spans(i, j) & spans(j, i)
    return np.stack([i[ok], j[ok]], 1)


def outline(a):
    w = np.asarray(a.s["widths"], float) * float(a.s["width_scale"])
    require(
        w.ndim == 2
        and len(w) >= 3
        and w.shape[1] == 2
        and np.isfinite(w).all()
        and not w[[0, -1]].any()
        and np.all(w[1:-1] > 0),
        f"{a.key} 半宽需要首尾为零，中间为正",
    )
    # Check the actual fitted paths, not just the polygon before fitting.
    trim = np.ones(len(a.p))
    for attempt in range(7):
        left_points, right_points = offset(a, w, trim)
        left, right, shape = edges(left_points, right_points, 0.32 if not attempt else 0.13)
        samples = next(flatten(shape, 1.6))
        require(np.array_equal(samples[0], samples[-1]), f"{a.key} 两侧端点不重合")
        hits = intersections(samples)
        if not len(hits):
            return (
                {
                    "name": a.s["name"],
                    "zone": a.zone,
                    "parent": a.parent,
                    "palette": a.palette,
                    "depth": a.s["depth"],
                    "guide": drawpath(a.p, 0.14),
                    "left": left,
                    "right": right,
                    "d": shape,
                    "repairs": attempt,
                },
                left_points,
                right_points,
            )
        _, indices = a.tree.query(samples[hits[:, 0]])
        for i in np.unique(indices):
            trim *= 1 - 0.32 * np.exp(-(((a.t - a.t[i]) / 0.075) ** 2))
    raise ValueError(f"{a.key} 边界回折，请检查急弯或减小半宽")


def solve(spec, decoration=None):
    """Read only centreline, hierarchy, widths and depth data, without any artwork."""
    require(spec["format"] == PROFILE, "需要二维发束主线和宽度表")
    result = {"format": BOUNDARIES, "size": spec["size"], "coordinates": "image_px", "views": []}
    for view in spec["views"]:
        require("landmarks" not in view, "需要已经完成估宽的主线")
        pool = setup(view)
        locks = {}
        for a in sorted(pool.values(), key=lambda a: a.rank):
            lock, left_points, right_points = outline(a)
            locks[a.key] = lock
            if decoration is not None:
                decoration[a.key] = left_points, right_points
        result["views"].append(
            {
                "name": view["name"],
                "id": view["id"],
                "order": list(locks),
                "crossings": view["crossings"],
                "locks": locks,
            }
        )
    return result


def load_data(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def run(q):
    out = Path(q["out"])
    if q["op"] == "hair_widths":
        spec = prepare(load_data(q["tree"]), load_data(q["links"]))
        save(out, spec)
        return {"out": str(out), "profiles": sum(len(v["locks"]) for v in spec["views"])}
    from .hair_boundary_sheet import publish

    coords = {}
    result = solve(load_data(q["source"]), coords)
    publish(out, result, coords, q.get("references"), q.get("portrait"))
    return {
        "out": str(out),
        "views": [
            {
                "id": v["id"],
                "locks": len(v["order"]),
                "branches": sum(bool(s["parent"]) for s in v["locks"].values()),
                "crossings": len(v["crossings"]),
                "refitted": sum(s["repairs"] > 0 for s in v["locks"].values()),
            }
            for v in result["views"]
        ],
    }
