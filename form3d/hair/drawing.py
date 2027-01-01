"""Read annotated strokes against evaluated solids, independently of the source rails."""

import numpy as np
from scipy.spatial import cKDTree

from ..camera import Camera
from ..camera import project as project_pixels
from ..validation import fields, positive, require, vec
from . import workbench
from .geometry import length
from .rays import _ray_frame, first_depth, foreground, pitch, rays
from .rays import ray_directions as ray_directions


def construction(part):
    """Separate recorded authoring inputs from measurements on this revision."""
    meta = part.origin or {}
    row = meta.get("recipe", {})
    data = {"kind": meta.get("kind"), "layers": meta.get("layers", [])}
    if meta.get("kind") == "hair_split":
        data.update({k: meta[k] for k in ("original", "baseline", "regions", "retained", "outer_faces", "wall_faces")})
    if meta.get("kind") == "hairdeck":
        data.update({key: meta[key] for key in ("shape", "group", "stage", "constraints", "mesher")})
        row = meta.get("_recipe", {})
    for key in ("region", "level", "seam_fraction", "support", "pair"):
        if key in meta:
            data[key] = meta[key]
    if "guides_mm" in row:
        data["guides"] = len(row["guides_mm"])
    if "edges_mm" in row or "edge_fit" in row:
        data["paired_edges"] = True
    if "relief" in row:
        strokes = row["relief"].get("strokes", [])
        data.update(
            shape="relief",
            tail_only=sum("rail" not in s for s in strokes),
            rail_only=sum("stop" not in s for s in strokes),
            rail_to_rim=sum("rail" in s and "stop" in s for s in strokes),
        )
    elif "tips" in meta:
        data.update(
            shape="forks"
            if "forks" in row
            else "split"
            if meta["tips"] > 1
            else "single",
            tips=meta["tips"],
        )
    fit = meta.get("edge_fit")
    if fit:
        views = row.get("edge_fit", {}).get("views", {})
        data["fit"] = {
            "from_drawings": fit["from_drawings"],
            "peak_mm": fit["peak_mm"],
            "limit_mm": row["edge_fit"].get("limit_mm", 12),
            "review": fit["review"],
            "views": {
                name: {
                    "usage": v.get("usage", "fit"),
                    "marked_tip": "tip_px" in v
                    or any(v.get(k, [[0]])[-1][0] == 1 for k in ("a_px", "b_px")),
                    "marks": sum(len(v.get(k, [])) for k in ("a_px", "b_px"))
                    + int("tip_px" in v),
                    "matches": fit["after"].get(name, {}).get("matches", 0),
                }
                for name, v in views.items()
            },
        }
        if "protected_projection" in fit:
            data["fit"]["protected_projection"] = fit["protected_projection"]
    if "sculpts" in meta:
        data["sculpts"] = meta["sculpts"]
    t = workbench.flow(part)
    if t is not None and np.any(t <= 1.0e-7):
        root = part.v[t <= 1.0e-7]
        data["root"] = {
            "bounds_mm": [root.min(0).tolist(), root.max(0).tolist()],
            "span_mm": np.ptp(root, axis=0).tolist(),
        }
    return data


def camera(spec, scene):
    require(
        isinstance(spec, dict)
        and {"size", "center_mm", "width_mm", "view"} <= spec.keys(),
        "请固定相机的视角、中心、宽度和画幅",
    )
    return Camera(spec, scene)


def path(cam, raw, minimum=1, step=0.5):
    """Densify *the supplied polyline*. Never extrapolate an occluded section."""
    p = np.asarray(raw, float)
    require(
        p.ndim == 2
        and p.shape[1] == 2
        and minimum <= len(p) <= 512
        and np.all((p >= 0) & (p < cam.size)),
        "path_px 需要画幅内有序的 [x,y] 标记",
    )
    d = length(np.diff(p, axis=0))
    require(np.all(d > 1.0e-6), "相邻标记重合")
    count = np.ceil(d / step).astype(int)
    require(count.sum() <= 16384, "请把过长的描线按转折或遮挡处分段")
    return np.vstack(
        [
            *(np.linspace(a, b, n, endpoint=False) for a, b, n in zip(p, p[1:], count)),
            p[-1],
        ]
    )


def project(cam, points):
    return project_pixels(cam, points)


def solids(scene):
    return {k: p for k, p in scene.items() if (p.origin or {}).get("kind") != "hair_ribbon"}


def exposure(scene, spec):
    """Compare an isolated solid's projected area with the same rays in the full scene."""
    from collections import Counter

    from .parameters import finite

    fields(spec, "name part kind camera interval min_visible max_visible")
    key = spec["part"]
    parts = solids(scene)
    require(key in parts, "请指定有发流的实体主束")
    part = parts[key]
    flow = workbench.flow(part)
    require(flow is not None, f"{key} 缺少发流进度")
    start, end = vec(spec.get("interval", [0, 1]), 2)
    require(0 <= start < end <= 1, "interval 需要从根到梢的非空区间")
    low = finite(spec.get("min_visible", 0.), "min_visible", 0, 1)
    high = finite(spec.get("max_visible", 1.), "max_visible", 0, 1)
    require(low <= high, "min_visible 不能大于 max_visible")
    cam = camera(spec["camera"], parts)
    uv = project(cam, part.v)
    # Include the actual edges of the requested material interval. A cropped
    # view must not silently turn a mostly hidden lock into a passing check.
    mask = (flow >= start) & (flow <= end)
    bounds = [uv[mask]]
    src_ids, dst_ids = part.f.ravel(), np.roll(part.f, -1, axis=1).ravel()
    for t in (start, end):
        hit = (flow[src_ids] - t) * (flow[dst_ids] - t) < 0
        a, b = src_ids[hit], dst_ids[hit]
        ratio = (t - flow[a]) / (flow[b] - flow[a])
        bounds.append(uv[a] + ratio[:, None] * (uv[b] - uv[a]))
    box = np.vstack(bounds)
    require(len(box), "所选发流段没有表面采样")
    first, last = box.min(0), box.max(0)
    if (first < -.5).any() or (last > np.asarray(cam.size) - .5).any():
        return dict(passed=False, reason="cropped", bounds_px=[first.tolist(), last.tolist()])
    # Anchor the sampling grid to the camera rather than a moving bounding box.
    step = max(1, int(np.ceil(np.sqrt(np.prod(last - first + 1) / 65536))))
    grids = [np.arange(np.ceil(lo / step) * step, hi + 1.e-7, step) for lo, hi in zip(first, last)]
    xy = np.stack(np.meshgrid(*grids), axis=-1).reshape(-1, 2)
    missing = dict(passed=False, reason="no_samples", samples=0, step_px=step)
    if not len(xy):
        return missing
    src, ray = _ray_frame(cam, xy)
    faces, _, bary = part.tree.intersect_ray_first(part.v, part.f, src, ray)
    idx = np.flatnonzero(faces >= 0)
    w = bary[idx]
    progress = (flow[part.f[faces[idx]]] * np.c_[1 - w.sum(1), w]).sum(1)
    selected = (progress >= start - 1.e-7) & (progress <= end + 1.e-7)
    idx, progress = idx[selected], progress[selected]
    if not len(idx):
        return missing
    owner, tied = foreground(parts, src[idx], ray[idx])
    seen = owner == key
    hidden = (~seen) & ~tied
    fraction = float(seen.mean())
    limits = np.linspace(start, end, 6)
    bins = np.clip(np.searchsorted(limits, progress, side="right") - 1, 0, 4)
    ranges = []
    for i in range(5):
        take = bins == i
        ranges.append(dict(interval=limits[i:i+2].tolist(), samples=int(take.sum()),
                           visible=float(seen[take].mean()) if take.any() else None,
                           blocked_by=dict(Counter(owner[hidden & take]))))
    result = dict(passed=bool(low <= fraction <= high and not tied.any()),
                  measured_only="min_visible" not in spec and "max_visible" not in spec,
                  visible=fraction, samples=len(idx), step_px=step, ambiguous=int(tied.sum()),
                  blocked_by=dict(Counter(owner[hidden])), ranges=ranges)
    if not result["passed"]:
        bad = tied if tied.any() else (hidden if fraction < low else seen)
        i = np.flatnonzero(bad)[0]
        result.update(reason="ambiguous" if tied.any() else "visibility",
                      example_px=xy[idx[i]].tolist(), at=float(progress[i]), owner=owner[i])
    return result


def _offsets(points, targets, limit):
    diff = np.asarray(points) - targets
    dist = length(diff)
    worst = int(dist.argmax())
    return dict(limit_px=limit, delta_px=diff.tolist(), distance_px=dist.tolist(),
                peak_px=float(dist[worst]), worst_index=worst,
                failed=int((dist > limit).sum()))


def _crossing_targets(cam, spec, xy, count):
    for key in ("tolerance_px", "max_shift_px"):
        if key in spec:
            value = spec[key]
            require(count and type(value) in (float, int) and np.isfinite(value) and value >= 0,
                    f"{key} 需要 then 和非负有限像素数")
    require(("crossings_px" in spec) == ("tolerance_px" in spec),
            "crossings_px 与 tolerance_px 需要一起提供")
    if "crossings_px" not in spec:
        return None
    raw = spec["crossings_px"]
    require(isinstance(raw, list) and len(raw) == count, "每次部件交界需要一个原画标记")
    targets = np.array([vec(p, 2) for p in raw])
    dist, order = cKDTree(xy).query(targets)
    require(np.all((targets >= 0) & (targets < cam.size)) and np.all(dist <= 0.5)
            and np.all(np.diff(order) > 0), "交界标记应在画内，沿描线顺序排列且距线不超过半像素")
    return targets


def visible(scene, spec):
    """Read the sequence along the stroke, including returns, holes and ties."""
    fields(spec, "name part kind camera path_px then crossings_px tolerance_px max_shift_px")
    parts = solids(scene)
    tail = spec.get("then", [])
    require(isinstance(tail, list) and len(tail) < 512, "then 需要按可见顺序给出部件列表")
    expected = [spec["part"], *tail]
    require(all(isinstance(k, str) and k in parts for k in expected),
            "可见顺序中只能指定存在的实体，不包含透明发片")
    require(all(a != b for a, b in zip(expected, tail)), "连续相同的部件请只写一次")
    cam = camera(spec["camera"], parts)
    xy = path(cam, spec["path_px"], 2 if tail else 1)
    targets = _crossing_targets(cam, spec, xy, len(tail))
    owner, tied = foreground(parts, *_ray_frame(cam, xy))
    cuts = np.flatnonzero((owner[1:] != owner[:-1]) | (tied[1:] != tied[:-1])) + 1
    starts = np.r_[0, cuts]
    actual = owner[starts].tolist()
    mismatch = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                    min(len(actual), len(expected)))
    result = {
        "samples": len(xy), "passed": actual == expected, "failed": int(actual != expected),
        "expected": expected, "actual": actual, "starts_px": xy[starts].tolist(),
        "missing": int((np.equal(owner, None) & ~tied).sum()), "ambiguous": int(tied.sum()),
    }
    # Only homologous runs can be compared. A gap is not an extra lock to align.
    if actual == expected and tail:
        points = ((xy[cuts - 1] + xy[cuts]) / 2).tolist()
        result["crossings_px"] = points
        if targets is not None:
            metric = _offsets(points, targets, spec["tolerance_px"])
            result["reference"] = metric
            if metric["failed"]:
                result.update(passed=False, failed=metric["failed"], reason="crossing_offset",
                              worst_px=points[metric["worst_index"]])
    if actual != expected:
        absent = mismatch == len(actual)
        idx = -1 if absent else starts[mismatch]
        reason = ("missing_transition" if absent else "ambiguous" if tied[idx]
                  else "gap" if owner[idx] is None else "unexpected_part")
        result.update(reason=reason, first_failure_px=xy[idx].tolist(), run=mismatch)
        if not absent and owner[idx] is not None:
            result["other"] = owner[idx]
    return result


def depths(cam, part, xy):
    """Sort hits, counting coincident hits on a shared triangle edge once."""
    z = np.full((len(xy), 2), np.inf)
    count = np.zeros(len(xy), int)
    for i, hits in enumerate(rays(cam, part, xy)):
        prev = -np.inf
        for _, distance, _, _ in sorted(hits, key=lambda h: h[1]):
            if distance - prev <= 1.0e-5:
                continue
            if count[i] < 2:
                z[i, count[i]] = distance
            count[i] += 1
            prev = distance
    return z, count


def nearest(cam, parts, xy):
    first = np.full(len(xy), np.inf)
    names = np.full(len(xy), None, object)
    for p in parts:
        for i, hits in enumerate(rays(cam, p, xy)):
            d = min((h[1] for h in hits), default=np.inf)
            if d < first[i]:
                first[i], names[i] = d, p.name
    return first, names


def others(scene, part, spec):
    ids = workbench.names(spec.get("against", []), scene)
    require(part.name not in ids, "对照物不能包含目标本身")
    parts = [scene[n] for n in ids]
    require(
        all((p.origin or {}).get("kind") != "hair_ribbon" for p in [part, *parts]),
        "几何检查不把透明发片当成实体，请指定主体",
    )
    return parts


def outline(cam, part, other, xy, spec):
    """Bracket a single inside-to-outside transition, then bisect the actual mesh."""
    outward = vec(spec["outward"], 2).copy()
    require(length(outward) > 1.0e-8, "请指定画面上由束内指向束外的方向")
    outward /= length(outward)
    search = positive(spec["search_px"], "search_px")
    require(search <= 64, "轮廓搜索超过 64 像素，请先核对大形")
    s = np.linspace(-search, search, 2 * int(np.ceil(2 * search)) + 1)
    require(len(xy) * len(s) <= 300000, "请缩小搜索范围或拆分描线")
    line = xy[:, None] + s[:, None] * outward
    valid = np.all((line >= 0) & (line < cam.size), axis=(1, 2))
    inside = np.array([bool(h) for h in rays(cam, part, line.reshape(-1, 2))]).reshape(
        line.shape[:2]
    )
    valid &= inside[:, 0] & ~inside[:, -1] & (np.diff(inside, axis=1).sum(1) == 1)
    lo = s[inside.argmin(1) - 1]
    hi = lo + s[1] - s[0]
    for _ in range(9):
        mid = (lo + hi) * 0.5
        on = np.array([bool(h) for h in rays(cam, part, xy + mid[:, None] * outward)])
        lo, hi = np.where(on, mid, lo), np.where(on, hi, mid)
    points = xy + lo[:, None] * outward
    z, _ = nearest(cam, [part], points)
    other_z, blocked = nearest(cam, other, points)
    valid &= z + 1.0e-5 < other_z
    blocked[other_z > z + 1.0e-5] = None
    world = (
        cam.center
        + ((points - (np.array(cam.size) - 1) / 2) * [1, -1] * pitch(cam))
        @ cam.axes[:2]
        + (cam.half[2] - np.where(valid, z, 0))[:, None] * cam.axes[2]
    )
    return valid, lo, outward, world, blocked


def protected(before, part, spec):
    """Compare both sets of actual samples, even after a vertex renumbering."""
    fields(spec, "name part kind through limit_mm")
    through = spec["through"]
    limit = spec.get("limit_mm", 0)
    require(
        type(through) in (float, int)
        and 0 <= through <= 1
        and type(limit) in (float, int)
        and np.isfinite(limit)
        and limit >= 0,
        "through 需在 0 到 1 之间，limit_mm 不能为负",
    )

    def points(p):
        t = workbench.flow(p)
        require(t is not None and np.any(t <= through + 1.0e-7), "保护区没有发流采样")
        return p.v[t <= through + 1.0e-7]

    a, b = points(before), points(part)
    peak = max(float(cKDTree(x).query(y)[0].max()) for x, y in ((a, b), (b, a)))
    return {
        "passed": peak <= limit + 1.0e-7,
        "peak_mm": peak,
        "through": through,
        "samples": [len(a), len(b)],
        "before_span_mm": np.ptp(a, axis=0).tolist(),
        "after_span_mm": np.ptp(b, axis=0).tolist(),
    }


def measure(scene, spec):
    kind = spec["kind"]
    if kind == "arch":
        from .paired import check
        return check(scene, spec)
    if kind == "exposure":
        return exposure(scene, spec)
    if kind == "visible":
        return visible(scene, spec)
    fields(
        spec,
        "name part kind camera path_px against "
        + {
            "cover": "max_mm",
            "clear": "",
            "front": "",
            "outline": "outward search_px tolerance_px",
        }[kind],
    )
    part = scene[spec["part"]]
    other = others(scene, part, spec)
    cam = camera(spec["camera"], {p.name: p for p in [part, *other]})
    xy = path(cam, spec["path_px"])
    result = {"samples": len(xy)}
    blocked = None
    if kind == "outline":
        valid, d, _, _, blocked = outline(cam, part, other, xy, spec)
        ok = valid & (abs(d) <= positive(spec["tolerance_px"], "tolerance_px"))
        result["unresolved"] = int((~valid).sum())
        if valid.any():
            i = np.argmax(np.where(valid, abs(d), -1))
            result.update(peak_px=float(abs(d[i])), worst_px=xy[i].tolist())
    else:
        z, count = depths(cam, part, xy)
        surface = count > 0
        solid = surface & (count % 2 == 0)
        result.update(
            missing=int((~surface).sum()),
            ambiguous=int((surface & ~solid).sum()),
            multiple=int((count > 2).sum()),
        )
        if solid.any():
            # Never count the air between two separate layers as hair.
            thick = z[solid, 1] - z[solid, 0]
            result.update(first_chord_mm=[float(thick.min()), float(thick.max())])
        if kind == "clear":
            ok = ~surface
        elif kind == "front":
            require(other, "front 需要给出参与遮挡的 against 部件")
            depth, blocked = nearest(cam, other, xy)
            result["missing_other"] = int(np.isinf(depth).sum())
            ok = surface & np.isfinite(depth) & (z[:, 0] + 1.0e-5 < depth)
        else:
            require(not other, "cover 单独检查该束，重叠关系另用 front")
            ok = solid.copy()
            if "max_mm" in spec:
                limit = positive(spec["max_mm"], "max_mm")
                if solid.any():
                    ok[solid] &= thick <= limit
        if kind == "clear" and other:
            depth, blocked = nearest(cam, other, xy)
            ok &= ~np.isfinite(depth)
    result.update(passed=bool(ok.all()), failed=int((~ok).sum()))
    if not ok.all():
        i = np.flatnonzero(~ok)[0]
        result["first_failure_px"] = xy[i].tolist()
        if blocked is not None and blocked[i]:
            result["other"] = blocked[i]
    return result


def rest_members(scene, spec):
    key = spec["part"]
    joined = spec.get("joined")
    if joined is None:
        joined = [n for n, p in scene.items() if n != key and (p.origin or {}).get("kind") == "hair_split"
                  and p.origin["original"] == key]
    names = workbench.names(joined, scene)
    require(key not in names, "joined 只列出 part 之外的部件")
    return [key, *names]


def rest(before, scene, spec):
    """Compare the first hair hit and the original negative space in one camera."""
    source = before[spec["part"]]
    parts = [scene[n] for n in rest_members(scene, spec)]
    return rest_profile(source, parts, spec, before, scene)


def rest_profile(source, parts, spec, before=None, after=None):
    fields(spec, "name part kind camera path_px joined limit_mm against")
    limit = spec.get("limit_mm", 1.e-5)
    require(type(limit) in (float, int) and np.isfinite(limit) and limit >= 0, "limit_mm 应为非负数")
    against = workbench.names(spec.get("against", []), (before or {}).keys() & (after or {}).keys())
    require(not set(against) & {p.name for p in [source, *parts]}, "对照遮挡物不能包含目标发束")
    solids = [source, *parts, *(before[n] for n in against), *(after[n] for n in against)]
    require(all((p.origin or {}).get("kind") != "hair_ribbon" for p in solids),
            "请用实体核对原有留白，透明裁切需在材质中检查")
    cam = camera(spec["camera"], dict(enumerate(solids)))
    xy = path(cam, spec["path_px"])
    frame = _ray_frame(cam, xy)
    old = first_depth(source, *frame)
    new = np.full(len(xy), np.inf)
    owners = np.full(len(xy), None, object)
    faces = np.full(len(xy), -1, int)
    surfaces = np.full(len(xy), None, object)
    low, high = xy.min(0), xy.max(0)
    for p in parts:
        # Project the eight box corners before constructing an AABB for a distant lock.
        box = project(cam, np.array(np.meshgrid(*p.bounds.T)).reshape(3, -1).T)
        if (box.max(0) < low - 1.e-6).any() or (box.min(0) > high + 1.e-6).any():
            continue
        face, depth, _ = p.tree.intersect_ray_first(p.v, p.f, *frame)
        hit = (face >= 0) & (depth < new)
        if not hit.any():
            continue
        owners[hit], faces[hit], new[hit] = p.name, face[hit], depth[hit]
        meta = p.origin or {}
        if meta.get("kind") == "hair_split":
            parent = workbench.unpack(p, "parent", "<i4")
            surfaces[hit] = np.where(parent[face[hit]] >= 0, "outer", "wall")
        elif "_archive_case" in meta:
            case = meta["_archive_case"][face[hit]]
            surfaces[hit] = np.choose(case + 1, ["wall", "projected", "outer"])
    # A new wall behind a cheek is not a new visible edge. Count such rays
    # separately so a fully occluded path is never confused with a tested arc.
    old_cover = np.full(len(xy), np.inf)
    new_cover = old_cover.copy()
    for key in against:
        a = first_depth(before[key], *frame)
        b = a if before[key] is after[key] else first_depth(after[key], *frame)
        old_cover = np.minimum(old_cover, a)
        new_cover = np.minimum(new_cover, b)
    hidden = (old_cover < old) & (new_cover < new)
    old[old_cover < old] = np.inf
    new[new_cover < new] = np.inf
    was, now = np.isfinite(old), np.isfinite(new)
    common = was & now
    delta = np.zeros(len(xy))
    delta[common] = abs(old[common] - new[common])
    bad = (was != now) | (delta > limit + 1.e-8)
    result = {"passed": not bad.any(), "samples": len(xy), "failed": int(bad.sum()),
              "original_hits": int(was.sum()), "opened": int((was & ~now).sum()),
              "filled": int((~was & now).sum()), "shifted": int((bad & common).sum()),
              "hidden_both": int(hidden.sum()), "peak_mm": float(delta.max()), "pieces": len(parts)}
    if bad.any():
        i = np.flatnonzero(bad)[0]
        result.update(first_failure_px=xy[i].tolist(), visible_part=owners[i] if now[i] else None,
                      triangle=int(faces[i]) if now[i] else None, surface=surfaces[i] if now[i] else None)
        if (bad & common).any():
            j = delta.argmax()
            result.update(worst_px=xy[j].tolist(), worst_part=owners[j], worst_surface=surfaces[j],
                          depth_delta_mm=float(new[j]-old[j]))
    return result


def reads(specs, scene):
    names = {k for s in specs for k in [s["part"], *s.get("against", [])]}
    for s in specs:
        if s["kind"] == "rest":
            names.update(rest_members(scene, s))
    names.update(s["opposite"] for s in specs if s["kind"] == "arch")
    if any(s["kind"] in ("visible", "exposure") for s in specs):
        names.update(solids(scene))
    return names


def review(scene, specs, before=None, enforce=False):
    require(
        isinstance(specs, list) and 1 <= len(specs) <= 128,
        "checks 需要 1 至 128 个具名检查",
    )
    results = {}
    for spec in specs:
        name, kind, k = spec["name"], spec["kind"], spec["part"]
        require(
            isinstance(name, str) and name.strip() and name not in results,
            "检查名称为空或重复",
        )
        require(
            kind in ("protect", "cover", "clear", "front", "outline", "visible", "arch", "exposure", "rest"),
            "未知的发束检查方式",
        )
        if kind == "rest":
            require(before is not None, "合拢复查需要拆分前的基准修订 base")
            result = rest(before, scene, spec)
        elif kind == "protect":
            require(before is not None, "protect 需要基准修订 base")
            result = protected(before[k], scene[k], spec)
        else:
            result = measure(scene, spec)
            if before is not None:
                result["before"] = measure(before, spec)
            if kind == "visible" and "max_shift_px" in spec:
                require(before is not None, "保护交界位置需要基准修订 base")
                base = result["before"].get("crossings_px")
                if not base:
                    result.update(passed=False, failed=max(1, result["failed"]),
                                  reason="unmatched_baseline")
                elif result.get("crossings_px"):
                    shift = _offsets(result["crossings_px"], base, spec["max_shift_px"])
                    result["shift"] = shift
                    if shift["failed"] and result["passed"]:
                        result.update(passed=False, failed=shift["failed"], reason="crossing_shift",
                                      worst_px=result["crossings_px"][shift["worst_index"]])
        results[name] = dict(part=k, kind=kind, **result)
    failed = [n for n, r in results.items() if not r["passed"]]
    require(
        not (enforce and failed),
        "发束没有满足指定的描线或保护条件，未保存候选",
        "hair_check",
        failed=failed,
        checks=results,
    )
    return results
