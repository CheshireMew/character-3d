"""Project, mask and score registered reference views."""

from dataclasses import replace

import numpy as np
from PIL import Image, ImageDraw

from .camera import Camera, project
from .character_regions import group, identify
from .file_info import stale
from .review_samples import difference, painted_eyes, reference
from .validation import fields, positive, require, vec


def rect(bb, size):
    x, y, u, v = bb
    require(
        all(type(i) is int for i in bb) and 0 <= x < u <= size[0] and 0 <= y < v <= size[1], "参考区域越界"
    )
    return np.s_[y:v, x:u]


def masks(cam, ref):
    valid = np.zeros(cam.size[::-1], bool)
    valid[rect(ref.get("valid_px", [0, 0, *cam.size]), cam.size)] = True
    for box in ref.get("ignore_px", []):
        valid[rect(box, cam.size)] = False
    require(valid.any(), "参考图没有有效区域")
    mask = None
    if "mask" in ref:
        _, mask = reference({"mask": ref["mask"]}, cam, ref["camera"])
    if "extract" in ref:
        from .fitting.reference import extract, load

        require(
            ref["extract"] in ("outline", "gold", "lavender", "iris", "hem", "color", "ink"), "未知提取方式"
        )
        mask = extract(load(ref, cam.size), ref["extract"], ref.get("colors"))
        if ref["extract"] == "outline":
            from scipy.ndimage import binary_fill_holes

            mask = binary_fill_holes(mask)
        require(mask.any(), "参考图提取为空，请提供有效遮罩")
    if "polygon" in ref:
        poly = [tuple(vec(p, 2)) for p in ref["polygon"]]
        require(len(poly) >= 3, "参考多边形至少三个点")
        im = Image.new("L", cam.size)
        ImageDraw.Draw(im).polygon(poly, fill=255)
        mask = np.asarray(im) > 0
    return valid, mask


def region(renderer, parts, design, ref, cam):
    # Label a selection separately even if multiple details share a single mesh.
    ids = group(parts, design, ref["role"])
    layer = ref.get("layer", "visible")
    scene = dict(parts)
    selected = {}
    others = {}
    for n, sel in ids.items():
        p = parts[n]
        if len(sel) != len(p.f):
            rest = np.ones(len(p.f), bool)
            rest[sel] = False
            others["#" + n] = n
            scene["#" + n] = replace(p, f=p.f[rest])
            scene[n] = replace(p, f=p.f[sel])
        selected[n] = scene[n]
    full = renderer.surface(scene, cam)
    alone = renderer.surface(selected, cam)
    iso = alone.labels > 0
    seen = full.mask(selected)
    hidden = iso & ~seen
    if layer in ("opening", "sclera", "iris", "lashes"):
        seen &= eye_channels(renderer, parts, design, cam, full)[layer]
    return (iso if layer == "isolated" else seen), hidden, full, ids


def eye_channels(renderer, parts, design, cam, full):
    if any("face" in (p.style or {}) for p in parts.values()) and not any(
        r.get("region") == "sclera" for r in design.get("roles", {}).values()
    ):
        return painted_eyes(renderer, parts, cam)
    channels = {k: set() for k in ("sclera", "iris", "lashes")}
    for rule in design.get("roles", {}).values():
        key = rule.get("region")
        if key in ("glint", "pupil"):
            key = "iris"
        if key in channels:
            channels[key].update(item for item in rule["parts"] if isinstance(item, str))
    require(any(channels.values()), "网格眼睛需要用 region 标记 sclera、iris、lashes")
    layers = {k: full.mask(names) for k, names in channels.items()}
    layers["opening"] = layers["sclera"] | layers["iris"]
    return layers


def bands(target, seen, valid, pitch, count=12):
    out = []
    # Positive residual means the candidate extends beyond the desired edge.
    for trans in (False, True):
        a, b, c = [m.T if trans else m for m in (target, seen, valid)]
        rows = np.flatnonzero((a & c).any(1) & (b & c).any(1))
        if not len(rows):
            continue
        for i in np.array_split(rows, min(len(rows), count)):
            row = {"axis": "y" if trans else "x", "span_px": [int(i[0]), int(i[-1]) + 1]}
            for flip, key in enumerate(("top", "bottom") if trans else ("left", "right")):
                sign = -1 if flip else 1
                ta, sa = [np.argmax((m[i] & c[i])[:, ::sign], axis=1) for m in (a, b)]
                start = np.minimum(ta, sa)
                end = np.maximum(ta, sa)
                # Ignore clipped edges and any run crossing an excluded region.
                good = (start > 0) & np.array(
                    [c[j, ::sign][max(0, x - 1) : y + 1].all() for j, x, y in zip(i, start, end)]
                )
                if not good.any():
                    continue
                delta = (ta - sa)[good] * pitch
                at = np.flatnonzero(good)[np.argmax(abs(delta))]
                pixel = [int(sa[at] if not flip else a.shape[1] - 1 - sa[at]), int(i[at])]
                row[key] = dict(
                    median_mm=float(np.median(delta)),
                    peak_mm=float(delta[np.argmax(abs(delta))]),
                    pixel=pixel[::-1] if trans else pixel,
                )
            out.append(row)
    return out


def eye_shape(m):
    y, x = np.where(m)
    if not len(y):
        return None
    counts = m.sum(0)
    lo, hi = int(x.min()), int(x.max())
    return dict(
        left=[lo, float(np.mean(y[x == lo]))],
        right=[hi, float(np.mean(y[x == hi]))],
        area_px=int(len(y)),
        height_px=int(counts.max()),
        width_px=hi - lo + 1,
        mean_thickness_px=float(counts[counts > 0].mean()),
        arcs=[
            [int(j), int(np.flatnonzero(m[:, j])[0]), int(np.flatnonzero(m[:, j])[-1])]
            for j in np.unique(np.linspace(lo, hi, 11).round().astype(int))
            if counts[j]
        ],
    )


def motif_stats(renderer, parts, cam, ref, valid, seen, target=None):
    require("image" in ref, "局部图案对照需要已配准的 image")
    with Image.open(ref["image"]) as im:
        require(im.size == cam.size, "局部图案原画必须与相机等大")
        rgba = np.asarray(im.convert("RGBA"))
        source = rgba[:, :, :3].astype(float)
        valid = valid & (rgba[:, :, 3] >= 128)
    result = np.asarray(renderer.image(parts, cam, "material").convert("RGB"), float)
    checks = {}
    for name, rule in ref["motifs"].items():
        fields(rule, "box color tolerance")
        box = rect(rule["box"], cam.size)
        if not valid[box].any():
            checks[name] = dict(state="no_target")
            continue
        if not (valid[box] & seen[box]).any():
            checks[name] = dict(state="occluded")
            continue
        if "color" not in rule:
            # Compare the same visible area even if the new hue is completely
            # outside the original range. A color-key filter would miss drift.
            require("tolerance" not in rule, "tolerance 需和 color 一起使用")
            common = valid[box] & seen[box]
            if target is not None:
                common &= target[box]
            if not common.any():
                checks[name] = dict(state="no_overlap")
                continue
            a, b = [np.median(image[box][common], axis=0) for image in (source, result)]
            checks[name] = dict(
                state="measured",
                pixels=int(common.sum()),
                reference_rgb=a.tolist(),
                preview_rgb=b.tolist(),
                delta_rgb=(b - a).tolist(),
            )
            continue

        def metrics(image, mask):
            rgb = image[box]
            m = (
                np.linalg.norm(rgb - vec(rule["color"]), axis=2)
                <= positive(rule.get("tolerance", 45), "tolerance")
            ) & mask
            y, x = np.where(m)
            if not len(x):
                return dict(pixels=0), m
            direction = None
            if len(x) > 2:
                cov = np.cov(np.array([x, y]))
                direction = float(0.5 * np.rad2deg(np.arctan2(2 * cov[0, 1], cov[0, 0] - cov[1, 1])))
            return dict(
                pixels=len(x),
                center_px=[float(x.mean() + box[1].start), float(y.mean() + box[0].start)],
                angle_deg=direction,
                rgb=rgb[m].mean(0).tolist(),
                contrast=float(rgb[mask].mean(1).std()),
            ), m

        expected, a = metrics(source, valid[box])
        actual, b = metrics(result, valid[box] & seen[box])
        checks[name] = dict(
            state="measured" if a.any() else "no_target",
            target=expected,
            candidate=actual,
            iou=float((a & b).sum() / max(1, (a | b).sum())),
        )
    return checks


def normal_map(ref, cam):
    with Image.open(ref["normals"]) as im:
        require(im.size == cam.size, "法线图与相机尺寸不符")
        return np.asarray(im.convert("RGBA"), float)


def evaluate(renderer, parts, design, names=None, normal_maps=None):
    from .character_materials import painted

    parts = painted(parts, design)
    refs = design.get("references", {})
    names = list(refs) if names is None else names
    require(
        isinstance(names, list) and len(names) == len(set(names)) and set(names) <= refs.keys(),
        "参考标识无效",
    )
    changed = stale(design)
    results = {}
    with renderer.batch([parts]):
        for key in names:
            ref = refs[key]
            cam = Camera(ref["camera"], parts)
            out = results[key] = dict(
                camera=cam.as_dict(),
                source=ref.get("source"),
                role=ref["role"],
                usage=ref.get("usage", "fit"),
            )
            if any(k.startswith("references/" + key + "/") for k in changed):
                out["state"] = "stale"
                continue
            if out["usage"] == "display":
                out["state"] = "display_only"
                continue
            valid, mask = masks(cam, ref)
            seen, hidden, full, ids = region(renderer, parts, design, ref, cam)
            if "normals" in ref:
                raw = normal_maps[key] if normal_maps is not None else normal_map(ref, cam)
                selected = seen & valid & (raw[:, :, 3] > 0) & ~hidden
                goal = raw[selected, :3] / 127.5 - 1.0
                xy = full.normal_xy[selected]
                z = np.sqrt(np.maximum(0, 1.0 - (xy * xy).sum(1)))
                length = np.linalg.norm(goal, axis=1)
                ok = (length > 0.5) & (goal[:, 2] > 0.1)
                cs = (np.c_[xy, z][ok] * goal[ok]).sum(1) / length[ok]
                out["normal_error_deg"] = (
                    float(np.degrees(np.arccos(np.clip(cs, -1, 1))).mean()) if len(cs) else None
                )
                out["normal_samples"] = len(cs)
            out.update(
                state="measured"
                if (seen & valid).any()
                else "occluded"
                if (hidden & valid).any()
                else "out_of_view",
                layer=ref.get("layer", "visible"),
                measured_px=int((seen & valid).sum()),
                visible_px=int((seen & valid & ~hidden).sum()),
                hidden_px=int((hidden & valid).sum()),
                landmarks={},
            )
            if mask is not None:
                diff = difference(mask & valid, seen & valid)
                out.update(target_error=diff, bands=bands(mask, seen, valid, full.pitch))
                out["obstructed_target_px"] = int((mask & hidden & valid).sum())
                labels, counts = np.unique(full.labels[mask & hidden & valid], return_counts=True)
                out["blockers"] = {full.names[i]: int(c) for i, c in zip(labels, counts) if i}
                for k in ("lost_at", "gained_at"):
                    if diff[k] is None:
                        continue
                    hit = cam.probe(parts, diff[k])["first"]
                    if hit:
                        hit["roles"] = identify(design, hit["part"], hit["triangle"])
                    diff[k + "_surface"] = hit
            for tag, a in ref.get("landmarks", {}).items():
                p = parts[a["part"]].v[a["vertex"]]
                pixel = project(cam, p)
                x, y = np.rint(pixel).astype(int)
                ok = 0 <= x < cam.size[0] and 0 <= y < cam.size[1] and valid[y, x]
                visible = ok and (
                    ref.get("layer") == "isolated"
                    or (seen[y, x] and (p - cam.center) @ cam.axes[2] >= full.depth[y, x] - 2 * full.pitch)
                )
                out["landmarks"][tag] = dict(
                    pixel=pixel.tolist(),
                    delta_mm=((pixel - vec(a["pixel"], 2)) * full.pitch).tolist(),
                    state="measured" if visible else "occluded" if ok else "excluded",
                )
            if ref.get("layer") in ("opening", "sclera", "iris", "lashes"):
                maps = eye_channels(renderer, parts, design, cam, full)
                scope = valid & full.mask(ids)
                count = int((maps["opening"] & scope).sum())
                out["eyes"] = {n: eye_shape(m & scope) for n, m in maps.items()}
                out["iris_fraction"] = (
                    float((maps["iris"] & maps["opening"] & scope).sum() / count) if count else None
                )
                iris = {
                    n: parts[n]
                    for n in ids
                    if (parts[n].origin or {}).get("region") in ("iris", "pupil", "glint")
                }
                if iris:
                    face = renderer.surface(iris, cam).labels > 0
                    total = int((face & valid).sum())
                    out["iris_visible_ratio"] = (
                        float((face & scope & maps["iris"]).sum() / total) if total else None
                    )
                side = design.get("roles", {}).get(ref["role"], {}).get("side")
                opening = out["eyes"]["opening"]
                if opening and side in ("left", "right") and cam.view in ("front", 0):
                    inner, outer = ("left", "right") if side == "left" else ("right", "left")
                    out["corners_px"] = dict(inner=opening[inner], outer=opening[outer])
            if ref.get("motifs"):
                out["motifs"] = motif_stats(renderer, parts, cam, ref, valid, seen & ~hidden, mask)
    return results


def attachments(parts, p):
    import igl

    for child in parts.values():
        if (child.origin or {}).get("parent") != p.name or child.origin["kind"] not in ("eye", "mouth"):
            continue
        _, hit, closest = igl.point_mesh_squared_distance(child.v, p.v, p.f)
        tri = p.f[hit.ravel()]
        yield child, tri, igl.barycentric_coordinates(closest, *p.v[tri].transpose(1, 0, 2))
