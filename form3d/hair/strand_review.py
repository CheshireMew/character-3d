"""Depth-aware, read-only inspection of the actual render fibres."""
from pathlib import Path

import igl
import numpy as np
from PIL import Image

from ..control_audit import _mesh
from ..geometry import Part
from ..validation import fields, require, vec
from ..camera import Camera
from .groom_data import load
from .native_cards import world


SCHEMA = dict(
    source="object {path, [guides]} for AnyHair static UE Groom .abc or {path, space, [radius_mm]} "
           "for xyz NPZ with per-point radius or explicit radius_mm. Optional center_mm after transform.",
    space="z-up-mm | y-up-mm | z-up-m | y-up-m. NPZ flat xyz requires offsets. groom_guide=1 excluded.",
    baseline="same fields as source. protect_mm compares original point order, including roots and tips",
    context="name -> project part name, {npz} in mm or {obj,space,center_mm?} in metres",
    scalp="context name for nearest surface distance at roots, optional max_root_mm",
    shots="[{camera, regions:[{name,box_px,part OR depth_mm,min_cover?,max_cover?,max_gap_mm?}]}]. "
          "Half-open boxes, camera-relative depth toward viewer. Fractions 0..1.",
    out="optional new .png of the projected strands, baseline left. No project changes.",
    state="measured is not approval. review for ambiguous/empty target, fail for explicit violations")


# Expand each segment independently, never connect the tip to the next root.
# Use physical coordinates for both axes. Depth is measured toward the camera.
VERTEX = """
#version 330
in vec4 p0, p1;
uniform mat3 camera;
uniform vec3 origin, scale;
flat out vec4 a, b;
out vec2 xy;
void main(){
    a = vec4(camera*(p0.xyz-origin), p0.w);
    b = vec4(camera*(p1.xyz-origin), p1.w);
    vec2 d = b.xy-a.xy;
    vec2 t = length(d)>1e-7 ? normalize(d) : vec2(1,0);
    float r = max(a.w,b.w);
    xy = (gl_VertexID < 2 ? a.xy-r*t : b.xy+r*t)
         + ((gl_VertexID%2)==0 ? r : -r)*vec2(-t.y,t.x);
    gl_Position = vec4(xy*scale.xy,0,1);
}
"""
FRAGMENT = """
#version 330
flat in vec4 a,b;
in vec2 xy;
uniform vec3 scale;
out vec2 hit;
void main(){
    vec2 d = b.xy-a.xy;
    float t = dot(d,d)>1e-12 ? clamp(dot(xy-a.xy,d)/dot(d,d),0.,1.) : float(b.z>a.z);
    vec4 p = mix(a,b,t);
    float gap = distance(xy,p.xy);
    if (gap>p.w) discard;
    float z = p.z + sqrt(max(0.,p.w*p.w-gap*gap));
    gl_FragDepth = .5+.5*z*scale.z;
    hit = vec2(1,z);
}
"""


def _depth(renderer, hair, cam):
    import moderngl as gl
    ctx = renderer.ctx
    packed = np.column_stack((hair.xyz, hair.radius)).astype("f4")
    starts = np.ones(len(packed), dtype=bool)
    starts[hair.offsets[1:]-1] = False
    idx = np.flatnonzero(starts)
    objects = []
    try:
        program = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        objects.append(program)
        renderer.camera_uniforms(program, cam)
        fb = ctx.simple_framebuffer(cam.size, components=2, dtype="f4")
        objects.append(fb)
        fb.use()
        ctx.enable_only(gl.DEPTH_TEST)
        fb.clear(depth=1.)
        # Bound the GPU upload even for multi-million-point grooms.
        batch = min(131072, len(idx))
        buf = ctx.buffer(reserve=batch*32)
        objects.append(buf)
        vao = ctx.vertex_array(program, [(buf, "4f 4f /i", "p0", "p1")])
        objects.append(vao)
        for k in range(0, len(idx), batch):
            i = idx[k:k+batch]
            buf.write(packed[np.column_stack((i, i+1))].tobytes())
            vao.render(mode=gl.TRIANGLE_STRIP, vertices=4, instances=len(i))
        raw = fb.read(components=2, dtype="f4", alignment=1)
        data = np.frombuffer(raw, np.float32).reshape(*cam.size[::-1], 2)[::-1]
        return np.where(data[..., 0] > 0, data[..., 1], -np.inf)
    finally:
        for obj in reversed(objects):
            obj.release()


def _surface(parts, name, spec):
    if isinstance(spec, str):
        return parts[spec]
    if isinstance(spec, dict) and "obj" in spec:
        fields(spec, "obj space center_mm")
        path = Path(spec["obj"])
        require(path.is_file() and path.suffix.lower() == ".obj", "需要头皮或部件 OBJ")
        verts, faces = igl.read_triangle_mesh(str(path))
        return Part(name, world(verts, spec["space"], vec(spec.get("center_mm", [0]*3))), faces)
    return Part(name, *_mesh({}, spec))


def _limit(value, name, maximum=np.inf):
    require(type(value) in (int, float) and np.isfinite(value) and 0 <= value <= maximum,
            f"{name} 超出范围")
    return value


def _gap(clear, samples, x0, y0, pitch):
    """Longest uninterrupted horizontal gap. Missing parts never bridge runs."""
    edges = np.diff(clear.astype(np.int8), axis=1, prepend=np.int8(0), append=np.int8(0))
    rows, starts = np.nonzero(edges == 1)
    if not len(starts):
        return dict(gap_mm=0., gap_px=None)
    ends = np.nonzero(edges == -1)[1]
    i = (ends-starts).argmax()
    return dict(gap_mm=float(ends[i]-starts[i])*pitch,
                gap_px=[x0+float(starts[i])/samples, y0+(float(rows[i])+.5)/samples,
                        x0+float(ends[i])/samples])


def _region(spec, cam, surface, depths, samples):
    fields(spec, "name box_px part depth_mm min_cover max_cover max_gap_mm")
    x0, y0, x1, y1 = spec["box_px"]
    require(all(type(t) is int for t in spec["box_px"]) and
            0 <= x0 < x1 <= cam.size[0] and 0 <= y0 < y1 <= cam.size[1], "区域越出相机画幅")
    require(("part" in spec) != ("depth_mm" in spec), "指定可见部件或相机深度二者之一")
    lo = _limit(spec.get("min_cover", 0), "min_cover", 1)
    hi = _limit(spec.get("max_cover", 1), "max_cover", 1)
    require(lo <= hi, "覆盖率下限大于上限")
    max_gap = _limit(spec["max_gap_mm"], "max_gap_mm") if "max_gap_mm" in spec else None
    area = np.s_[y0*samples:y1*samples, x0*samples:x1*samples]
    if "part" in spec:
        name = spec["part"]
        require(surface is not None and name and name in surface.names, "part 需对应 context 中的部件")
        visible = surface.labels[area] == surface.names.index(name)
        plane = surface.depth[area][visible]
    else:
        d = spec["depth_mm"]
        require(type(d) in (float, int) and np.isfinite(d), "depth_mm 必须是有限数")
        visible = np.ones(depths[-1][area].shape, bool)
        plane = d
    result = dict(box_px=spec["box_px"], samples=int(visible.sum()), limits=[lo, hi])
    if not visible.any():
        return dict(result, state="review", reason="target_not_visible")
    for key, depth in zip(("candidate", "baseline"), reversed(depths)):
        z = depth[area][visible]
        dz = z-plane
        clear = np.zeros_like(visible)
        clear[visible] = dz < -1.e-5
        pitch = float(2*cam.half[0]/cam.size[0]/samples)
        result[key] = dict(covered=float(np.mean(dz > 1.e-5)), clear=float(np.mean(dz < -1.e-5)),
                           ambiguous=float(np.mean(np.abs(dz) <= 1.e-5)),
                           **_gap(clear, samples, x0, y0, pitch))
    if len(depths) == 2:
        result["change"] = result["candidate"]["covered"]-result["baseline"]["covered"]
    cur = result["candidate"]
    reasons = []
    if cur["covered"] > hi or cur["covered"]+cur["ambiguous"] < lo:
        reasons.append("coverage")
    if max_gap is not None and cur["gap_mm"] > max_gap:
        reasons.append("gap")
    if reasons:
        return dict(result, state="fail", reasons=reasons)
    return dict(result, state="review" if cur["ambiguous"] else "measured")


def _shot(renderer, layers, context, shot, samples, images):
    fields(shot, "camera regions")
    spec = shot["camera"]
    require({"width_mm", "size", "center_mm", "view"} <= spec.keys(), "请固定完整的正交机位")
    parts = {**{i: h for i, h in enumerate(layers)}, **context}
    camera = Camera(spec, parts)
    size = [s*samples for s in camera.size]
    require(max(size) <= 8192 and size[0]*size[1] <= 8_388_608, "请缩小局部取景或降低采样")
    cam = Camera(dict(spec, size=size), parts)
    cam.half[2] += max(float(h.radius.max()) for h in layers)
    surface = renderer.surface(context, cam) if context else None
    depths = [_depth(renderer, h, cam) for h in layers]
    checks = {}
    require(isinstance(shot.get("regions", []), list), "regions 需要数组")
    for region in shot.get("regions", []):
        name = region["name"]
        require(isinstance(name, str) and name.strip() and name not in checks, "区域名为空或重复")
        checks[name] = _region(region, camera, surface, depths, samples)
    if images is not None:
        for z in depths:
            gray = np.full(z.shape, 250, np.uint8)
            if surface is not None:
                gray[surface.labels != 0] = 186
                z = np.where((surface.labels == 0) | (z > surface.depth), z, -np.inf)
            gray[np.isfinite(z)] = 49
            images.append(Image.fromarray(gray).resize(camera.size, Image.Resampling.BOX))
    pitch = float(2*cam.half[0]/cam.size[0])
    return dict(camera=camera.as_dict(), pitch_mm=pitch, regions=checks,
                coarse_sampling=any(float(np.median(h.radius))*2 < pitch for h in layers))


def run(session, q):
    require("protect_mm" not in q or "baseline" in q, "保护发流需要 baseline")
    require("max_root_mm" not in q or "scalp" in q, "检查根部距离需要指定 scalp")
    ctx = q.get("context", {})
    require(isinstance(ctx, dict), "context 需要具名部件")
    project = any(isinstance(v, str) for v in ctx.values())
    require(project or "rev" not in q, "纯外部数据无需 rev")
    rev = q.get("rev") if project else None
    if project and rev is None:
        rev = session.project.head
    parts = session.project.scene(rev) if project else {}
    context = {k: _surface(parts, k, v) for k, v in ctx.items()}
    hair = load(q["source"])
    layers = [hair]
    failed, pending = [], []
    result = dict(rev=rev, source=q["source"], candidate=hair.summary(), shots=[],
                  failed=failed, review=pending, solved=False)
    if "baseline" in q:
        base = load(q["baseline"])
        layers.insert(0, base)
        same = np.array_equal(base.offsets, hair.offsets)
        result["baseline"] = dict(base.summary(), source=q["baseline"], same_layout=same)
        if same:
            distance = np.linalg.norm(hair.xyz-base.xyz, axis=1)
            worst = int(distance.argmax())
            strand = int(np.searchsorted(hair.offsets, worst, side="right")-1)
            result["movement"] = dict(max_mm=float(distance[worst]), strand=strand,
                                      point=worst-int(hair.offsets[strand]),
                                      max_radius_change_mm=float(np.abs(base.radius-hair.radius).max()))
        if "protect_mm" in q:
            limit = _limit(q["protect_mm"], "protect_mm")
            if not same or result["movement"]["max_mm"] > limit:
                failed.append("path_changed" if same else "layout_changed")
    if "scalp" in q:
        cap = context[q["scalp"]]
        roots = hair.xyz[hair.offsets[:-1]]
        d2, _, _ = igl.point_mesh_squared_distance(roots, cap.v, cap.f)
        d = np.sqrt(d2)
        require(np.isfinite(d).all(), "无法计算发根到头皮的距离")
        result["roots"] = dict(p95_mm=float(np.percentile(d, 95)), max_mm=float(d.max()),
                               strand=int(d.argmax()))
        if "max_root_mm" in q and d.max() > _limit(q["max_root_mm"], "max_root_mm"):
            failed.append("root_distance")
    shots = q.get("shots", [])
    require(isinstance(shots, list) and len(shots) <= 12, "shots 最多 12 项")
    samples = q.get("samples", 3)
    require(type(samples) is int and 1 <= samples <= 8, "samples 为 1 至 8 的整数")
    images = None
    if "out" in q:
        path = Path(q["out"])
        require(shots and path.suffix.lower() == ".png", "输出 PNG 至少需要一个机位")
        if path.exists():
            raise FileExistsError(str(path))
        images = []
    if shots:
        session.get_renderer()
    for i, shot in enumerate(shots):
        item = _shot(session.renderer, layers, context, shot, samples, images)
        if item["coarse_sampling"] and item["regions"]:
            pending.append(f"{i}/coarse_sampling")
        for name, check in item["regions"].items():
            if check["state"] == "fail":
                failed.append(f"{i}/{name}")
            elif check["state"] == "review":
                pending.append(f"{i}/{name}")
        result["shots"].append(item)
    if images:
        w, h = images[0].size
        require(all(im.size == (w, h) for im in images), "对照图各机位需要相同画幅")
        sheet = Image.new("L", (len(layers)*w, len(shots)*h), 250)
        for j, im in enumerate(images):
            sheet.paste(im, (j % len(layers)*w, j // len(layers)*h))
        with path.open("xb") as stream:
            sheet.save(stream, "PNG")
        result["out"] = str(path.resolve())
    result["state"] = "fail" if failed else "review" if pending else "measured"
    return result
