"""Associate visible HairLab guide observations across 2-D views.

The Nyxie layout is expressed in image landmarks, not a camera model. No
individual guide ids, previous hairstyle routes or mesh data enter the fit.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from .geometry import require
from .vector_hair import FORMAT, read_sheet

TITLES = {
    "curl": "弯月呆毛",
    "fan": "发顶",
    "fringe": "刘海",
    "cheek": "脸侧",
    "outer": "外披",
    "back": "后脑",
    "nape": "内卷",
}
FRONT = {"F", "Q"}

ORDER = "FQSHB"


def unit(v):
    return v / max(1e-9, np.linalg.norm(v))


def sample_path(p, n=21):
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    return np.array([np.interp(np.linspace(0, t[-1], n), t, col) for col in p.T]).T


def role(g):
    group, name = g["group"], g["name"]
    if "呆毛" in name:
        return "curl"
    if "蓝色" in group:
        return "nape"
    if group == "发顶" and not ("外披" in name or "侧上" in name):
        return "fan"
    if group in {"前额刘海", "额前与交叉"} or ("鬓角" in group and g["root"]):
        return "fringe"
    if "颊" in group or "贴脸" in group or any(k in name for k in ("上颊", "下颊", "颌", "月饰")):
        return "cheek"
    if "后脑" in group or "收锋" in group:
        return "back"
    return "outer"


@dataclass
class Strand:
    key: str
    view: str
    g: dict
    runs: list
    zone: str
    side: int
    shore: str
    base: np.ndarray
    scale: np.ndarray
    palette: str
    order: float = 0
    neighbours: dict = field(default_factory=dict)

    def __post_init__(self):
        self.raw = np.vstack(self.runs)
        self.p = sample_path((self.raw - self.base) / self.scale)
        self.root = self.g["root"]
        self.tip = self.g["end"] == "发梢"
        self.length = np.linalg.norm(np.diff(self.p, axis=0), axis=1).sum()

    def from_peer(self, peer, pts):
        return (pts - peer.base) / peer.scale * self.scale + self.base


def extract(view):
    """Construct local coordinates from the part, crown, rim and hem.

    The cheek bearing the pendant is on opposite image sides in front
    and back. A profile sees only the pendant side. A lower curl seen at
    the chin is distinct from one seen near the back of the neck.
    """
    vid = view["id"]
    guides = view["guides"]
    paint = {r["id"]: r["fill"] for r in view["regions"]}
    coords = {key: [np.asarray(run, float) for run in g["visible"]] for key, g in guides.items()}
    require(
        all(
            len(run) >= 2 and run.ndim == 2 and run.shape[1] == 2 and np.isfinite(run).all()
            for runs in coords.values()
            for run in runs
        ),
        "走向缺少二维端点",
    )
    root = np.array([coords[k][0][0] for k, g in guides.items() if g["root"]])
    require(len(root) > 0, "视图缺少发根标记")
    parts = np.array([coords[k][0][0] for k, g in guides.items() if g["root"] and "旋" in g["start"]])
    part = np.median(parts if len(parts) else root, axis=0)
    top = [coords[k][0][0] for k, g in guides.items() if g["root"] and "顶心" == g["start"]]
    crown = np.median(top if top else root[root[:, 1] <= np.median(root[:, 1])], axis=0)
    pts = np.vstack([p for runs in coords.values() for p in runs])
    lo, hi = np.percentile(pts[:, 0], [0.3, 99.7])
    hem = float(np.percentile(pts[:, 1], 99))
    center = (lo + hi) / 2
    ornament = [coords[k][0][0, 0] for k, g in guides.items() if "月饰" in g["start"]]
    sign = (1 if np.median(ornament) > center else -1) if ornament else (1 if vid in FRONT else -1)
    # The profile is divided near the ear, using the visible parting and rim.
    ear = center if not ornament else np.median(ornament)
    level = hem - crown[1]
    require(level > 0 and hi - lo > 0, "缺少可用的发型范围")
    frame = {
        "part": part.tolist(),
        "crown": crown.tolist(),
        "hem": hem,
        "rim": [float(lo), float(hi)],
        "ornament": int(sign),
        "ear": float(ear),
    }
    strands = []
    for k, g in guides.items():
        zone = role(g)
        runs = coords[k]
        path = np.vstack(runs)
        x = np.median(path[len(path) // 3 :, 0])
        shore = "front" if vid in FRONT else "back"
        if vid == "S":
            shore = "front" if x < ear else "back"
        side = 1 if vid == "S" else (sign if x > center else -sign)
        if vid == "Q" and zone in ("cheek", "outer"):
            if "近侧" in g["group"]:
                side = -1
            if "远侧" in g["group"]:
                side = 1
        ox, oy = crown
        sx, sy = level, level
        if zone in ("curl", "fringe", "back"):
            side = 0
            if zone == "curl":
                ox, oy = path[0]
                sx = np.sign(path[-1, 0] - ox or 1) * level
            else:
                ox, oy = part
                if vid == "S" and zone == "back":
                    ox = hi - 0.15 * level
                if zone == "fringe":
                    sy = (hem - oy) * (0.92 if vid == "S" else 1.0)
                    sx = sy
                if vid == "H" and zone == "back":
                    sx *= 0.91
        elif zone == "fan":
            side = 0 if vid == "S" else (sign if x > ox else -sign)
        elif zone == "cheek":
            # Work in the direction away from the centre of the face.
            if vid == "S":
                ox = part[0] - 0.126 * level
                sx = 0.90 * level
            elif vid == "H":
                ox = lo - 0.04 * level
                sx = 0.84 * level
                side = 1
            else:
                ox = part[0]
                sx = side * sign * level * (0.82 if vid == "Q" and side == 1 else 1)
        elif zone in ("outer", "nape"):
            toward = sign * side
            if vid == "S":
                toward = -1 if shore == "front" else 1
            ox = hi if toward > 0 else lo
            if vid == "S" and shore == "front":
                ox = part[0] - 0.06 * level
            sx = -toward * level
            if vid == "Q":
                sx *= 0.64 if side == 1 else 1.12
            if vid == "H":
                sx *= 1.13 if side == 1 else 0.81
            if zone == "nape":
                oy = hem
        strands.append(
            Strand(
                k,
                vid,
                g,
                runs,
                zone,
                side,
                shore,
                np.array([ox, oy]),
                np.array([sx, sy]),
                paint.get(g["region"]),
            )
        )
    by_key = {a.key: a for a in strands}
    for hit in view["contacts"]:
        if not hit["over"] or not hit["under"]:
            continue
        a, b = by_key[hit["over"]], by_key[hit["under"]]
        a.neighbours[b.key] = 1
        b.neighbours[a.key] = -1
    pools = defaultdict(list)
    for a in strands:
        pools[(a.zone, a.side, a.shore)].append(a)
    for pool in pools.values():
        for i, a in enumerate(sorted(pool, key=lambda s: s.p[-1, 0])):
            a.order = (i + 0.5) / len(pool)
    return frame, strands


def compatible(a, b):
    if a.view == b.view or a.zone != b.zone or a.side != b.side:
        return False
    if a.zone == "nape" and a.shore != b.shore:
        return False
    if a.zone == "back" and "S" in (a.view, b.view) and "B" in (a.view, b.view):
        return False
    if a.zone == "fan" and a.shore != b.shore:
        return False
    return not (a.zone == "outer" and "S" in (a.view, b.view) and (a.view in FRONT or b.view in FRONT))


def compare(a, b):
    if not compatible(a, b):
        return np.inf
    if a.zone == "curl":
        # The loop can be reversed in the drawing. Compare height, opening
        # and sweep after placing the apex at the same side.
        shapes = [np.r_[np.ptp(x.p, axis=0), x.p[-1, 1], x.length * 0.35] for x in (a, b)]
        return np.linalg.norm(shapes[0] - shapes[1]) * 0.8
    p, q = a.p, b.p
    # When a root or a tip is hidden, compare the common visible interval.
    # Never crop both ends of a flat curl just to obtain a better fit.
    cut = 0.0
    if a.zone not in ("nape", "fan"):

        def trim(x, y, free):
            if not free or y[0, 1] - x[0, 1] < 0.065:
                return x, 0.0
            steps = int(np.argmin(np.linalg.norm(x[:12] - y[0], axis=1)))
            if not steps or x[steps, 1] - x[0, 1] < 0.045:
                return x, 0.0
            return sample_path(x[steps:]), steps * 0.018

        p, c = trim(p, q, not b.root)
        cut += c
        q, c = trim(q, p, not a.root)
        cut += c
        # At a truncated end the earlier observation is the missing one.
        p, c = trim(-p[::-1], -q[::-1], not b.tip)
        p = -p[::-1]
        cut += c
        q, c = trim(-q[::-1], -p[::-1], not a.tip)
        q = -q[::-1]
        cut += c
    base_dist = np.linalg.norm(p[0] - q[0])
    end_dist = np.linalg.norm(p[-1] - q[-1])
    shape = np.linalg.norm(p - q, axis=1).mean()
    # Relative deviations from the chord help distinguish an S sweep
    # and a hook, even when the two tips have similar positions.
    bow = (p - q) - np.linspace(p[0] - q[0], p[-1] - q[-1], len(p))
    bent = np.linalg.norm(bow, axis=1).mean()

    def direction(i, j):
        return 1 - unit(p[j] - p[i]) @ unit(q[j] - q[i])

    orientation = 0.47 * direction(0, 5) + 0.53 * direction(-5, -1)
    order = abs(a.order - b.order)
    # Side-by-side observations can be clipped differently.
    both = a.tip and b.tip
    name_a = a.g["name"].translate(str.maketrans("左右近远", "侧侧侧侧"))
    name_b = b.g["name"].translate(str.maketrans("左右近远", "侧侧侧侧"))
    common = (set(name_a) & set(name_b)) - set("侧下上束片前外内中")
    label = min(0.21, 0.085 * len(common))
    if name_a == name_b:
        label = 0.27
    for cue in ("上颊", "下颊", "横掠", "斜压", "额心", "颌", "鬓", "长钩", "外弧"):
        if cue in name_a and cue in name_b:
            label += 0.22 if cue in ("上颊", "下颊", "横掠", "斜压") else 0.055
    if (
        any(c in name_a for c in ("上颊", "下颊"))
        and any(c in name_b for c in ("上颊", "下颊"))
        and ("上颊" in name_a) != ("上颊" in name_b)
    ):
        label -= 0.34
    palette = 0.085 if a.palette and b.palette and a.palette != b.palette else 0
    mismatch = 0.14 * (a.root != b.root) + 0.09 * (a.tip != b.tip)
    cost = (
        cut
        + shape * 3.20
        + base_dist * 1.60
        + end_dist * (2.40 if both else 1.55)
        + bent * 2.60
        + orientation * 0.26
        + order * 0.25
        + palette
        + mismatch
        - label
    )
    if a.zone == "nape":
        cost += 0.10 + 1.95 * end_dist
    if a.zone == "back" and "S" in (a.view, b.view):
        cost += 0.16
    if a.zone == "fan":
        cost += 0.07
    if a.zone == "cheek" and ("颌" in name_a) != ("颌" in name_b):
        cost += 0.13
    return max(0.015, cost)


LIMIT = 1.03


def associate(panels):
    items = {s.key: s for pool in panels.values() for s in pool}
    table = {}
    choices = defaultdict(list)
    links = []
    for one, two in combinations(panels.values(), 2):
        cost = np.array([[compare(a, b) for b in two] for a in one])
        # First identify unambiguous neighbours, then check which side of
        # their crossing the candidate is on. Unknown contacts give no vote.
        known = {}
        for i, j in zip(*np.where(cost < 0.65)):
            if cost[:, j].argmin() == i and cost[i].argmin() == j:
                known[one[i].key] = two[j].key
        for i, j in zip(*np.where(cost < 1.65)):
            a, b = one[i], two[j]
            for nb, order in a.neighbours.items():
                vote = b.neighbours.get(known.get(nb))
                if vote:
                    cost[i, j] += -0.09 if vote == order else 0.23
            cost[i, j] = max(cost[i, j], 0)
            for x, y in ((a, b), (b, a)):
                table[x.key, y.key] = float(cost[i, j])
                choices[x.key, y.view].append((float(cost[i, j]), y.key))
        # Dummy columns allow unmatched observations. Each other guide
        # can be used at most once within a view.
        assignment = np.hstack((cost, np.full((len(one), len(one)), LIMIT)))
        rows, cols = linear_sum_assignment(assignment)
        for i, j in zip(rows, cols):
            if j >= len(two):
                continue
            a, b = one[i], two[j]
            c = float(cost[i, j])
            alternative = min(
                np.delete(assignment[i], j).min(), np.delete(cost[:, j], i).min(initial=LIMIT)
            )
            margin = float(alternative - c)
            # A better local alternative may already be claimed by a more
            # distinctive stroke. Measure the cost of the best reassignment.
            if margin < 0:
                forbidden = assignment.copy()
                forbidden[i, j] = np.inf
                rr, cc = linear_sum_assignment(forbidden)
                regret = forbidden[rr, cc].sum() - assignment[rows, cols].sum()
                if c > 0.74 or (margin < -0.16 and regret < 0.16):
                    continue
            if c > 0.90 and margin < 0.11:
                continue
            links.append((c - 0.29 * margin, c, margin, a.key, b.key))
    # Multi-view consistency. Do not take the transitive closure blindly:
    # require support for every observable pair before merging two groups.
    group = {k: {k} for k in items}
    edges = []
    for _, c, gap, k, l in sorted(links):
        left, right = group[k], group[l]
        if left != right:
            if {items[u].view for u in left} & {items[v].view for v in right}:
                continue
            cross = [
                table.get((u, v), np.inf) for u in left for v in right if compatible(items[u], items[v])
            ]
            if max(cross) > 1.32 or np.mean(cross) > 0.90:
                continue
            joined = left | right
            for u in joined:
                group[u] = joined
        edges.append({"a": k, "b": l, "cost": round(c, 3), "margin": round(gap, 3)})

    def sort_key(k):
        return (ORDER.index(items[k].view), k)

    results = []
    for k, strand in items.items():
        keys = sorted(group[k], key=sort_key)
        if keys[0] != k:
            continue
        support = [e for e in edges if e["a"] in group[k] and e["b"] in group[k]]
        strong = all(e["cost"] < 0.58 and e["margin"] > 0.10 for e in support)
        weak = any(e["cost"] > 0.76 or e["margin"] < 0.035 for e in support)
        zone = strand.zone
        if (
            zone == "cheek"
            and len(keys) == 2
            and not any(
                cue in items[keys[0]].g["name"] and cue in items[keys[1]].g["name"]
                for cue in ("颊", "颌", "鬓")
            )
        ):
            strong = False
        if any(e["cost"] > 0.4 and e["margin"] < 0.16 for e in support):
            strong = False
        if len(keys) > 2 and len(support) == len(keys) - 1 and any(e["cost"] > 0.4 for e in support):
            strong = False
        if zone == "back" and "S" in [items[key].view for key in keys]:
            weak = True
            strong = False
        if (
            zone == "fringe"
            and len(keys) == 2
            and any((not items[j].root and items[j].length < 0.39) for j in keys)
        ):
            strong = False
        if len(keys) < 2:
            grade = "single"
        elif strong and zone not in {"nape", "fan"}:
            grade = "strong"
        elif weak:
            grade = "tentative"
        else:
            grade = "likely"
        results.append(
            {
                "id": f"T{len(results) + 1:03d}",
                "members": keys,
                "grade": grade,
                "zone": zone,
                "side": strand.side,
                "links": support,
            }
        )
    return results, {
        key: {v: sorted(choices[key, v])[:2] for v in ORDER if (key, v) in choices} for key in items
    }


def bezier(p, q, u, v, hint=None):
    """Minimise the integral of squared acceleration with fixed end tangents.

    In normalised chord units the only unknowns are the lengths of the two
    handles. A matching, uninterrupted stroke supplies a soft shape prior.
    """
    length = max(1e-8, np.linalg.norm(q - p))
    d = (q - p) / length
    A = np.array([[2.0, u @ v], [u @ v, 2.0]])
    b = np.array([d @ u, d @ v])
    if hint is not None:
        t = np.linspace(0, 1, len(hint))[1:-1, None]
        shape = hint[1:-1] - ((1 - t) * hint[0] + t * hint[-1])
        reference = (p + t * (q - p) + shape) - (p + (t * t * (3 - 2 * t)) * (q - p))
        design = np.stack((3 * (1 - t) ** 2 * t * u, -3 * (1 - t) * t**2 * v), axis=-1).reshape(-1, 2)
        weight = 4 / len(t)
        A += weight * design.T @ design
        b += weight * design.T @ reference.reshape(-1) / length
    x, y = np.clip(np.linalg.solve(A, b), 0.16, 0.58)
    return [p, p + x * length * u, q - y * length * v, q]


def cut_tangent(first, second):
    # Nonuniform central difference for the tangent shared by the two
    # cubics. Limit the correction if the two legs nearly double back.
    u, v = unit(first), unit(second)
    a, b = np.linalg.norm(first), np.linalg.norm(second)
    if u @ v < -0.4:
        return unit(first + second) if np.linalg.norm(first + second) > 1e-6 else u
    return unit(b * u + a * v)


def through(pts, start=None, end=None):
    p = np.asarray(pts, float)
    directions = np.array([unit(d) for d in np.diff(p, axis=0)])
    tangents = [directions[0], *(unit(a + b) for a, b in pairwise(directions)), directions[-1]]
    if start is not None:
        tangents[0] = start
    if end is not None:
        tangents[-1] = end
    return [bezier(p[i], p[i + 1], tangents[i], tangents[i + 1]) for i in range(len(p) - 1)]


def project_observation(a, b, run):
    return sample_path(a.from_peer(b, run), max(32, 7 * len(run)))


def between(a, p, q, u, v, peers):
    # Look for a single uninterrupted run covering the interval.
    d = np.linalg.norm(q - p)
    best = None
    for b in peers:
        for run in b.runs:
            other = project_observation(a, b, run)
            i, j = [int(np.linalg.norm(other - point, axis=1).argmin()) for point in (p, q)]
            if j < i + 2:
                continue
            part = other[i : j + 1]
            if not 0.44 * d < np.linalg.norm(np.diff(part, axis=0), axis=1).sum() < 1.8 * d:
                continue
            miss = max(np.linalg.norm(p - part[0]), np.linalg.norm(q - part[-1]))
            aligned = unit(part[-1] - part[0]) @ unit(q - p)
            if (
                miss > 82
                or aligned < 0.67
                or min(unit(part[1] - part[0]) @ u, unit(part[-1] - part[-2]) @ v) < 0.24
            ):
                continue
            cost = miss + 40 * (1 - aligned)
            if best is None or cost < best[0]:
                best = cost, b.key, sample_path(part, 9)
    return bezier(p, q, u, v, best[2] if best else None), best[1] if best else None


def support(a, point, tan, peers, head):
    """Find an actually visible continuation beyond the cut in another view."""
    best = None
    for b in peers:
        if not head and not b.tip:
            continue
        run = b.runs[0][::-1] if head else b.runs[-1]
        path = project_observation(a, b, run)
        idx = int(np.linalg.norm(path - point, axis=1).argmin())
        if idx >= len(path) - 3:
            continue
        sub = path[idx:]
        x = unit(sub[2] - sub[0])
        alignment = x @ tan
        miss = np.linalg.norm(sub[0] - point)
        length = np.linalg.norm(np.diff(sub, axis=0), axis=1).sum()
        if miss > 100 or alignment < 0.38 or length < 18 or (sub[-1] - point) @ tan < -8:
            continue
        # Register at the cut, not at the absolute donor endpoint. Rotate
        # only the local 2-D tangent. A large position offset must not
        # turn a short descending tip into a sideways hook.
        angle = 0.78 * np.arctan2(x[0] * tan[1] - x[1] * tan[0], alignment)
        c, s = np.cos(angle), np.sin(angle)
        sub = point + (sub - sub[0]) @ np.array([[c, s], [-s, c]])
        if (sub[-1] - point) @ tan < 0.22 * np.linalg.norm(sub[-1] - point):
            continue
        if np.linalg.norm(sub[-1] - point) < 14:
            continue
        cost = miss + 60 * (1 - alignment) - min(48, length * 0.2)
        if best is None or cost < best[0]:
            best = cost, b, sub
    return best


def root_guess(a, p, tangent, frame):
    top = np.array(frame["crown"])
    part = np.array(frame["part"])
    height = frame["hem"] - top[1]
    lo, hi = frame["rim"]
    mid = (lo + hi) / 2
    # Conditional origin bands. Do not collapse the lower bob into a
    # common spike at the parting. These are hypotheses, not drawn roots.
    if a.zone == "nape":
        return np.array(
            [
                mid + 0.76 * (p[0] - mid),
                min(p[1] - 0.09 * height, top[1] + 0.665 * height + 0.11 * abs(p[0] - mid)),
            ]
        )
    if a.zone in ("back", "fringe"):
        anchor = part.copy()
        if a.view == "S" and a.zone == "back":
            anchor = top + [0.19 * height, 0]
        anchor += np.array([0.10 * (p[0] - anchor[0]), 0.045 * height])
    else:
        base = part if a.zone == "cheek" and a.view != "H" else top
        pos = p[0] - 0.16 * height * tangent[0]
        shift = np.clip((pos - base[0]) * 0.53, -0.31 * height, 0.31 * height)
        anchor = base + [shift, 0.10 * height + abs(shift) * 0.19]
    if anchor[1] > p[1] - 0.047 * height:
        anchor = top + 0.24 * (p - top)
    return anchor


def start_piece(a, frame, peers):
    p = a.raw[0]
    v = unit(a.raw[1] - p)
    other = support(a, p, -v, peers, True)
    root = root_guess(a, p, v, frame)
    hint = None
    source = None
    if other:
        _, b, section = other
        if b.root and np.linalg.norm(section[-1] - root) < 160:
            q = section[-1]
            return [bezier(q, p, unit(section[-2] - q), v, sample_path(section[::-1], 9))], b.key
        if (
            not b.root
            and root[1] + 12 < section[-1, 1] < p[1] - 28
            and np.linalg.norm(section[-1] - root) < np.linalg.norm(p - root)
        ):
            hint = section
            source = b.key
    target = hint[-1] if hint is not None else p
    delta = target - root
    if a.zone == "nape":
        u = unit(np.array([delta[0] * 0.67, max(15, delta[1])]))
    else:
        sign = np.sign(delta[0] or v[0] or 1)
        u = unit(
            np.array(
                [
                    sign * (abs(delta[0]) + 30),
                    max(-0.36 * abs(delta[0]), 0.19 * delta[1] - abs(delta[0]) * 0.26),
                ]
            )
        )
    if hint is not None:
        t = unit(hint[-2] - hint[-1])
        return [bezier(root, target, u, t), bezier(target, p, t, v, sample_path(hint[::-1], 9))], source
    if v @ unit(delta) < -0.28:
        elbow = p - v * min(78, np.linalg.norm(delta) * 0.29)
        t = unit(unit(elbow - root) + v)
        return [bezier(root, elbow, u, t), bezier(elbow, p, t, v)], source
    return [bezier(root, p, u, v)], source


def finish_piece(a, frame, peers, pool):
    p = a.raw[-1]
    u = unit(p - a.raw[-2])
    other = support(a, p, u, peers, False)
    if other:
        _, b, pts = other
        sub = sample_path(pts, 9)
        if np.linalg.norm(pts[-1] - p) < 0.77 * np.linalg.norm(np.diff(pts, axis=0), axis=1).sum():
            t = unit(sub[5] - sub[3])
            return [
                bezier(p, sub[4], u, t, sub[:5]),
                bezier(sub[4], sub[8], t, unit(sub[-1] - sub[-2]), sub[4:]),
            ], b.key
        return [bezier(p, sub[-1], u, unit(sub[-1] - sub[-2]), sub)], b.key
    # In the absence of a visible tip transfer only a local bending trend.
    # Give priority to a neighbouring tip in the same unsplit colour cell.
    best = None
    for b in pool:
        if not b.tip or b.zone != a.zone or b.side != a.side:
            continue
        d = b.raw[-1] - p
        span = np.linalg.norm(d)
        if not 24 < span < 210 or d @ u < 0.52 * span:
            continue
        aligned = unit(b.raw[-1] - b.raw[-2])
        if aligned @ u < -0.2:
            continue
        same = b.g["region"] and a.g["region"] == b.g["region"]
        cost = span - 65 * bool(same) + 52 * (1 - aligned @ u)
        if best is None or cost < best[0]:
            best = (cost, b, d, aligned)
    if best:
        _, b, d, v = best
        q = p + 0.67 * d + 0.27 * np.linalg.norm(d) * u
        return [bezier(p, q, u, v)], b.key
    level = frame["hem"] - frame["crown"][1]
    # A short free end is intentionally an alternative to claiming an
    # entire unseen second sweep. Limit it by local turn, rim and hem.
    step = np.clip(np.linalg.norm(np.diff(a.raw, axis=0), axis=1).sum() * 0.40, 0.062 * level, 0.17 * level)
    if len(a.raw) > 2:
        v = unit(1.7 * u - 0.7 * unit(a.raw[-2] - a.raw[-3]))
    else:
        v = u
    v = unit(0.64 * v + np.array([0, 0.45]))
    q = p + step * (u + v) * 0.5
    lo, hi = frame["rim"]
    q = np.clip(q, [lo - 7, frame["crown"][1] - 0.08 * level], [hi + 7, frame["hem"]])
    if np.linalg.norm(q - p) < 5:
        q = p + u * 8
    return [bezier(p, q, u, v)], None


def path(curves):
    def fmt(values):
        return " ".join(str(round(float(x), 2)) for x in values)

    return "M" + fmt(curves[0][0]) + "C" + " ".join(fmt(np.ravel(c[1:])) for c in curves)


def complete(a, frame, peers, pool, size):
    pieces = []

    def add(kind, curves, ref=None, warning=False):
        if kind != "visible":
            # Off-frame handles cannot be inspected and can bend the result
            # around the canvas corners. Keep the complete stroke on-sheet.
            curves = np.clip(curves, [0.0, 0.0], size)
        pieces.append({"kind": kind, "d": path(curves), "ref": ref, "review": bool(warning)})

    if not a.root:
        curves, ref = start_piece(a, frame, peers)
        add("root", curves, ref, True)
    start = None
    for idx, run in enumerate(a.runs):
        if idx + 1 == len(a.runs):
            add("visible", through(run, start))
            break
        nxt = a.runs[idx + 1]
        p, q = run[-1], nxt[0]
        prior, span, following = p - run[-2], q - p, nxt[1] - q
        warning = min(unit(prior) @ unit(span), unit(following) @ unit(span)) < 0.15
        u, v = cut_tangent(prior, span), cut_tangent(span, following)
        add("visible", through(run, start, u))
        curve, ref = between(a, p, q, u, v, peers)
        add("gap", [curve], ref, warning)
        start = v
    if not a.tip:
        curves, ref = finish_piece(a, frame, peers, pool)
        add("tip", curves, ref, True)
    return pieces


def infer(sheet):
    source = {v["id"]: v for v in sheet["views"]}
    require(set(source) == set(ORDER), "夜希二维配对需要正面 F、斜前 Q、侧面 S、斜后 H 和背面 B")
    frames = {}
    panels = {}
    for vid in ORDER:
        frames[vid], panels[vid] = extract(source[vid])
    items = {s.key: s for pool in panels.values() for s in pool}
    require(len(items) == sum(map(len, panels.values())), "五个视角中有重复走向编号")
    tracks, options = associate(panels)
    observations = {}
    shared = {r["id"]: r["guides"] for view in source.values() for r in view["regions"]}
    for track in tracks:
        for key in track["members"]:
            a = items[key]
            # Weak or contradictory assignments must not drive completion.
            refs = {
                e["a"] if e["b"] == key else e["b"]
                for e in track["links"]
                if key in (e["a"], e["b"]) and e["cost"] <= 0.74 and e["margin"] >= 0.035
            }
            peers = [items[k] for k in sorted(refs)]
            co = [k for k in shared.get(a.g["region"], []) if k != key]
            alternatives = {
                vid: [k for score, k in cases if score < LIMIT and k not in track["members"]]
                for vid, cases in options[key].items()
            }
            pieces = complete(a, frames[a.view], peers, panels[a.view], sheet["size"])
            full = pieces[0]["d"] + "".join("C" + p["d"].split("C", 1)[1] for p in pieces[1:])
            observations[key] = {
                "view": a.view,
                "name": a.g["name"],
                "region": a.g["region"],
                "same_cell": co,
                "track": track["id"],
                "alternatives": {k: v for k, v in alternatives.items() if v},
                "pieces": pieces,
                "d": full,
            }
    return {
        "format": "form3d.hair-correspondence.1",
        "size": sheet["size"],
        "coordinates": "image_px",
        "frames": frames,
        "tracks": tracks,
        "observations": observations,
    }


def run(q):
    from .correspondence_sheet import publish

    sheet = read_sheet(Path(q["source"]), FORMAT)
    result = infer(sheet)
    out = Path(q["out"])
    stats = defaultdict(int)
    for t in result["tracks"]:
        stats[t["grade"]] += 1
    counts = defaultdict(int)
    for a in result["observations"].values():
        for piece in a["pieces"]:
            counts[piece["kind"]] += 1
            ref = piece["ref"]
            if ref and result["observations"][ref]["view"] != a["view"]:
                counts["cross_view"] += 1
    publish(sheet, result, out, q.get("highlights"), q.get("examples"))
    return {"out": str(out), "groups": dict(stats), "pieces": dict(counts)}
