"""Scoped revision tools. Measurements and candidates never activate a revision."""
from dataclasses import replace

import igl
import numpy as np

from .character_regions import group
from .validation import fields, positive, require, vec
from .rig import pack


REFIT = dict(
    front_measure="reference, model: sole_y chin_y crown_y [hair_x cheeks_x eyes_y mm_per_px]. "
                  "Widths use [left,right]. Supply both scales or compare relative to sole-to-chin.",
    translate="base parts limit_mm and exactly one of delta_mm or top_mm. Top of the first selection, Z up. "
              "Only complete disconnected pieces. All selections share one translation.",
    garment_weights="base wardrobe center_mm radius_mm [core_mm] mix max_distance_mm. "
                    "One declared body/cover pair. Only the cover's four weights are edited.",
)


def _spans(m):
    fields(m, "sole_y chin_y crown_y hair_x cheeks_x eyes_y mm_per_px")
    sole, chin, crown = vec([m[k] for k in ("sole_y", "chin_y", "crown_y")])
    require(sole > chin > crown, "图像 Y 轴向下，依次标出发顶、下巴和鞋底")
    sizes = dict(body=sole-chin, height=sole-crown, head=chin-crown)
    for key, label in (("hair_x", "hair_width"), ("cheeks_x", "visible_face_width")):
        if key in m:
            left, right = vec(m[key], 2)
            require(right > left, f"{key} 需要从左到右的两个横坐标")
            sizes[label] = right-left
    if "eyes_y" in m:
        eye = vec([m["eyes_y"]], 1)[0]
        require(crown < eye < chin, "双眼中心应位于发顶和下巴之间")
        sizes["eyes_to_chin"] = chin-eye
    return {k: float(v) for k, v in sizes.items()}


def front_measure(db, q):
    ref, model = q["reference"], q["model"]
    a, b = _spans(ref), _spans(model)
    require(a.keys() == b.keys(), "两张正面图需要相同的测点")
    calibrated = "mm_per_px" in ref
    require(calibrated == ("mm_per_px" in model), "两张图均须提供标尺，或都省略以比较相对比例")
    if calibrated:
        scales = [positive(m["mm_per_px"], "mm_per_px") for m in (ref, model)]
    else:
        scales = [100./s["body"] for s in (a, b)]
    rows = {}
    for k in a:
        x, y = a[k]*scales[0], b[k]*scales[1]
        if not calibrated and k == "body":
            continue  # A normalization anchor cannot also be a measured match.
        rows[k] = dict(reference=x, model=y, delta=y-x, delta_pct=100*(y/x-1),
                       scale_to_reference=x/y)
    return dict(units="mm" if calibrated else "per_100_sole_to_chin",
                absolute_height=calibrated, measurements=rows,
                head_counts=dict(reference=a["height"]/a["head"], model=b["height"]/b["head"]))


def _guard(parts, design, name, ids):
    part = parts[name]
    require(not part.locked, f"{name} 已锁定", "locked", part=name)
    for key, rule in design.get("roles", {}).items():
        if rule.get("protect"):
            selected = group(parts, design, key)
            if name in selected:
                protected = part.f[selected[name]]
                require(not np.isin(protected, ids).any(), "会触及受保护的区域",
                        "protected", part=name, role=key)


def translate(db, q):
    base = q["base"]
    parts, design = db.scene(base), db.design(base)
    labels = q["parts"]
    require(isinstance(labels, list) and labels and all(isinstance(k, str) for k in labels)
            and len(set(labels)) == len(labels), "parts 需要非空且不重复的部件或区域名")
    require(("top_mm" in q) != ("delta_mm" in q), "指定整体位移或首件顶部高度之一")
    moves = {}
    for i, label in enumerate(labels):
        region = group(parts, design, label)
        if not i:
            top = max(float(parts[n].v[parts[n].f[faces], 2].max()) for n, faces in region.items())
        for n, faces in region.items():
            mask = moves.setdefault(n, np.zeros(len(parts[n].f), dtype=bool))
            mask[faces] = True
    delta = (vec(q["delta_mm"]) if "delta_mm" in q else
             np.array([0., 0., vec([q["top_mm"]], 1)[0]-top]))
    length = float(np.linalg.norm(delta))
    require(length <= positive(q["limit_mm"], "limit_mm")+1e-9,
            "整体位移超出限制", "limit", distance_mm=length)
    require(length > 0, "无需移动", "unchanged")
    scene = dict(parts)
    counts = {}
    residual = 0.
    for n, mask in moves.items():
        p = parts[n]
        require(p.guide is None and not (p.origin or {}).get("_pattern"),
                "带导向或参数图案的部件请改源控制器", "guide", part=n)
        ids = np.arange(len(p.v)) if mask.all() else np.unique(p.f[mask])
        _guard(parts, design, n, ids)
        if not mask.all():
            # A UV split is not a physical cut. Check positions as well as vertex IDs.
            shared = np.unique(p.f[~mask])
            from scipy.spatial import cKDTree
            near = cKDTree(p.v[shared]).query(p.v[ids])[0]
            require(not (near <= 1.e-7).any(), "选区与其余网格连在一起，平移会撕开接缝",
                    "connected", part=n)
        v = p.v.copy()
        v[ids] += delta
        residual = max(residual, float(np.max(np.abs(v[ids]-p.v[ids]-delta))))
        scene[n] = p.updated(v)
        counts[n] = len(ids)
    require(residual < 1e-7, "坐标精度不足，不能保持同一位移", "precision")
    saved = db.save(base, scene, dict(op="translate", reads=[], request=q, label=q.get("label", "")))
    return dict(**saved, delta_mm=delta.tolist(), top_before_mm=top, top_after_mm=float(top+delta[2]),
                moved=counts, max_component_error_mm=residual)


def _skins(parts, body, cover):
    """Use the live candidate's skin if already edited, otherwise read the source palette."""
    if not (body.origin or {}).get("_runtime"):
        require(not (cover.origin or {}).get("_runtime") and body.skin is not None and cover.skin is not None,
                "身体和衣片均需带有同一角色的蒙皮")
        return body.skin, cover.skin
    from .studio.playback import runtime, unpack
    with runtime(parts) as gl:
        meshes = gl.d["meshes"]
        def source(p):
            nodes = [n for n in gl.d["nodes"] if "mesh" in n and
                     meshes[n["mesh"]].get("name") == p.origin["mesh"]]
            require(len(nodes) == 1 and "skin" in nodes[0], "需要唯一且带蒙皮的部件")
            node = nodes[0]
            attr = meshes[node["mesh"]]["primitives"][0]["attributes"]
            require("JOINTS_1" not in attr and gl.d["accessors"][attr["WEIGHTS_0"]]["componentType"] == 5126,
                    "局部转移需要四影响、浮点权重")
            if p.skin is not None:
                return node["skin"], p.skin
            return node["skin"], np.hstack([unpack(gl, attr[k])[p.source_ids]
                                              for k in ("JOINTS_0", "WEIGHTS_0")]).astype("f")
        sa, a = source(body)
        sb, b = source(cover)
        require(sa == sb, "身体与衣片使用不同骨架")
        return a, b


def garment_weights(db, q):
    base = q["base"]
    scene, design = db.scene(base), db.design(base)
    rule = design["wardrobe"][q["wardrobe"]]
    source = group(scene, design, rule["body"])
    target = group(scene, design, rule["cover"])
    require(len(source) == len(target) == 1 and source.keys().isdisjoint(target),
            "请用一对独立的身体与衣片区域限定权重转移")
    a, b = next(iter(source)), next(iter(target))
    body, coat = scene[a], scene[b]
    require(not any(b in group(scene, design, r["body"]) for r in design["wardrobe"].values()),
            "不能把已声明的身体当衣片修改", "protected")
    center = vec(q["center_mm"])
    radius = positive(q["radius_mm"], "radius_mm")
    core, mix = q.get("core_mm", 0), positive(q["mix"], "mix")
    require(type(core) in (int, float) and 0 <= core < radius and mix <= 1,
            "core_mm 应在影响半径内，mix 应在 (0,1] 内")
    distance = np.linalg.norm(coat.v-center, axis=1)
    ids = np.unique(coat.f[target[b]])
    ids = ids[distance[ids] < radius]
    require(len(ids), "影响范围内没有衣片顶点", "miss")
    _guard(scene, design, b, ids)
    untouched = np.ones(len(coat.f), bool)
    untouched[target[b]] = False
    require(not np.isin(coat.f[untouched], ids).any(), "权重区域跨出指定衣片，请缩小范围", "connected")
    joints, old = _skins(scene, body, coat)
    faces = body.f[source[a]]
    dist, hit, pos = igl.point_mesh_squared_distance(coat.v[ids], body.v, faces)
    worst = float(np.sqrt(np.max(dist)))
    require(worst <= positive(q["max_distance_mm"], "max_distance_mm"), "衣片距离来源表面太远",
            "gap", peak_mm=worst)
    tri = faces[hit.ravel()]
    weights = igl.barycentric_coordinates(pos, *body.v[tri].transpose(1, 0, 2))
    require(np.isfinite(weights).all(), "权重来源存在退化面", "degenerate")
    src = joints[tri]
    u = np.minimum(1., (radius-distance[ids])/(radius-core))
    blend = (mix*u*u*(3-2*u))[:, None]
    carry = (src[:, :, 4:]*np.maximum(0, weights[:, :, None])).reshape(len(ids), -1)
    packed = pack(np.hstack((old[ids, :4], src[:, :, :4].reshape(len(ids), -1))).astype(int),
                  np.hstack(((1-blend)*old[ids, 4:], blend*carry)))
    new = old.copy()
    new[ids] = packed
    changed = int(np.count_nonzero((new != old).any(1)))
    require(changed, "所选衣片权重与目标一致", "unchanged")
    result = db.save(base, {**scene, b: replace(coat, skin=new)},
                     dict(op="garment_weights", request=q, reads=[a], label=q.get("label", "")))
    return dict(**result, body=a, cover=b, changed_weights=changed, farthest_source_mm=worst,
                rest_positions_changed=False)
