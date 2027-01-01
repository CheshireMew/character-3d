"""Build portable Blender nodes for the Form3D common cel look (Blender 5.2)."""

from math import ceil, cos, sin, radians
import bpy
import numpy as np
from mathutils import Vector


def rgb(code):
    col = [int(code[n : n + 2], 16) / 255 for n in (0, 2, 4)]
    return tuple(
        x / 12.92 if x < 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in col
    ) + (1.0,)


class Nodes:
    def __init__(self, tree):
        self.tree = tree

    def put(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def node(self, kind, label=""):
        node = self.tree.nodes.new(kind)
        if label:
            node.label = label
        return node

    def calc(self, op, *args, label="", clamp=False):
        n = self.node("ShaderNodeMath", label)
        n.operation = op
        n.use_clamp = clamp
        for i, x in enumerate(args):
            self.put(n.inputs[i], x)
        return n.outputs[0]

    def gate(self, x, start, end, label=""):
        k = 1.0 / (end - start)
        return self.calc("MULTIPLY_ADD", x, k, -start * k, clamp=True, label=label)

    def mul(self, a, b):
        return self.calc("MULTIPLY", a, b)

    def add(self, a, b):
        return self.calc("ADD", a, b)

    def vec(self, op, x, y):
        n = self.node("ShaderNodeVectorMath")
        n.operation = op
        self.put(n.inputs[0], x)
        self.put(n.inputs[3 if op == "SCALE" else 1], y)
        return n.outputs[1 if op == "DOT_PRODUCT" else 0]

    def mix(self, k, a, b, label="", mode="MIX"):
        n = self.node("ShaderNodeMix", label)
        n.data_type = "RGBA"
        n.blend_type = mode
        for i, value in [(0, k), (6, a), (7, b)]:
            self.put(n.inputs[i], value)
        return n.outputs[2]

    def arrange(self, terminal):
        # Lay out the editable recipe in columns from source to destination.
        depths = {}

        def walk(n, depth):
            if depths.get(n, -1) >= depth:
                return
            depths[n] = depth
            for socket in n.inputs:
                for link in socket.links:
                    walk(link.from_node, depth + 1)

        walk(terminal, 0)
        offset = {}
        for n, depth in depths.items():
            n.location = (-238 * depth, offset.get(depth, 0))
            offset[depth] = n.location.y - (305 if len(n.inputs) > 3 else 225)


def surface(role, cfg, height):
    tr = bpy.data.node_groups.new("Form3D · " + role, "ShaderNodeTree")
    g = Nodes(tr)
    for name in ["原色", "暗部", "中间色", "亮部"]:
        tr.interface.new_socket(
            name=name, in_out="INPUT", socket_type="NodeSocketColor"
        )
    tr.interface.new_socket(
        name="使用色板", in_out="INPUT", socket_type="NodeSocketFloat"
    )
    tr.interface.new_socket(name="颜色", in_out="OUTPUT", socket_type="NodeSocketColor")
    inputs = g.node("NodeGroupInput")
    base, dark, mid, bright, pal = list(inputs.outputs)[:5]
    geo = g.node("ShaderNodeNewGeometry")
    normal, incoming = geo.outputs["Normal"], geo.outputs["Incoming"]
    facing = g.calc("ABSOLUTE", g.vec("DOT_PRODUCT", normal, incoming))
    # Camera-relative lighting works across different world axes and avatar heights.
    convert = g.node("ShaderNodeVectorTransform")
    convert.vector_type = "NORMAL"
    convert.convert_from, convert.convert_to = "WORLD", "CAMERA"
    g.put(convert.inputs[0], normal)
    n = convert.outputs[0]
    key = g.vec("DOT_PRODUCT", n, (-0.588, 0.726, -0.356))
    # Fit02 cloth gates and dual reflection panels, in camera space.
    if role == "cloth":
        key = g.vec("DOT_PRODUCT", n, (-0.49, 0.46, -0.745))
        thresholds = (0.345, 0.831)
    elif role == "hair":
        thresholds = (-0.18, 0.595)
    elif role == "skin":
        thresholds = (-0.5, 0.67)
    else:
        thresholds = (-0.22, 0.595)
    w = 0.016 if role != "skin" else 0.33
    lo, hi = [
        g.gate(key, x - w, x + w, label)
        for x, label in zip(thresholds, ("分色 · 暗面", "分色 · 向光面"))
    ]
    sheen = g.gate(facing, 0.32, 0.07, "轮廓反光")
    if role == "skin":
        portrait = 0.0
        if cfg["faceMask"]:
            mask = g.node("ShaderNodeAttribute", "面部手绘区域")
            mask.attribute_name = cfg["faceMask"]
            portrait = g.gate(mask.outputs["Fac"], 0.13, 0.70)
            hi = g.mul(hi, g.add(1.0, g.mul(-0.96, portrait)))
            lo = g.calc("MAXIMUM", lo, g.mul(0.9, portrait))
    if role in ("metal", "gem"):
        # Fit02 panel, return panel and the narrow moving highlight.
        reflected = g.vec("REFLECT", (0.0, 0.0, -1.0), n)
        angle = g.vec("DOT_PRODUCT", reflected, (0.36, 1.0, 0.0))
        panel = g.gate(angle, -0.43, -0.35)
        reverse = g.gate(angle, -0.69, -0.75)
        flare = g.gate(g.calc("ABSOLUTE", g.add(angle, -0.39)), 0.16, 0.072)
        lo = g.mix(cfg["finish"], lo, panel)
        hi = g.mix(cfg["finish"], hi, g.calc("MAXIMUM", reverse, flare))
        sheen = g.calc("MAXIMUM", g.mul(flare, 0.86), g.mul(sheen, 0.52))
    if role == "hair":
        coord = g.node("ShaderNodeAttribute", "发根局部坐标")
        coord.attribute_name = "F3D_Crown"
        separate = g.node("ShaderNodeSeparateXYZ")
        g.put(separate.inputs[0], coord.outputs["Vector"])
        x, y, z = list(separate.outputs)
        arch = g.add(z, g.mul(0.31, g.mul(x, x)))
        top = g.gate(arch, -0.274, -0.206, "发顶受光")
        fringe = g.gate(arch, -0.65, -0.55)
        hi = g.calc(
            "MAXIMUM", g.mul(hi, g.add(1.0, g.mul(-0.92, fringe))), g.mul(top, 0.91)
        )
        lo = g.calc("MAXIMUM", lo, g.mul(fringe, 0.85))
        length = g.gate(z, -0.73, -1.4)
        rim = g.mul(length, g.gate(facing, 0.46, 0.13))
        hi = g.calc("MAXIMUM", hi, g.mul(0.62, rim))
        bounce = g.mul(length, g.gate(key, 0.045, 0.085))
        hi = g.calc("MAXIMUM", hi, g.mul(0.29, bounce))
        # Broken crescent pinned to the surface instead of the screen.
        noise = g.node("ShaderNodeTexNoise", "高光断续")
        g.put(
            noise.inputs[0],
            g.vec("MULTIPLY", coord.outputs["Vector"], (3.4, 1.2, 0.65)),
        )
        noise.inputs["Scale"].default_value = 9.0
        noise.inputs["Detail"].default_value = 2.0
        chip = g.gate(noise.outputs[0], 0.365, 0.55)
        band = g.add(arch, g.add(0.356, g.mul(g.add(noise.outputs[0], -0.5), 0.085)))
        ribbon = g.gate(g.calc("ABSOLUTE", band), 0.045, 0.024)
        sheen = g.mul(
            g.mul(ribbon, chip), g.mul(cfg["glint"], g.gate(facing, 0.23, 0.63))
        )
    aa = g.mix(lo, dark, mid)
    custom = g.mix(hi, aa, bright)
    if role == "skin":
        low, middle, high = (
            (0.58, 0.59, 0.76, 1),
            (0.80, 0.84, 0.98, 1),
            (0.99, 1.04, 1.10, 1),
        )
    else:
        low, middle, high = (
            (0.46, 0.47, 0.62, 1),
            (0.776, 0.78, 0.875, 1),
            (1.075, 1.05, 1.09, 1),
        )
    tone = g.mix(hi, g.mix(lo, low, middle), high)
    painted = g.mix(cfg["shade"], base, tone, "保留原图案", "MULTIPLY")
    color = g.mix(pal, painted, custom)
    if role == "skin":
        # Keep blush and painted shadows, while compressing over-bright vertex colours.
        lum = g.vec("DOT_PRODUCT", base, (0.25, 0.6, 0.15))
        level = g.gate(lum, 0.025, 1.25)
        baseTint = g.mix(
            0.42, base, g.mix(level, (0.13, 0.12, 0.16, 1), (1.0, 1.0, 1.0, 1))
        )
        modulate = g.mix(level, (0.33, 0.32, 0.40, 1), (1.12, 1.09, 1.11, 1))
        vivid = g.mix(0.72, custom, modulate, mode="MULTIPLY")
        vivid = g.mix(0.21, vivid, baseTint)
        # Avoid sculpted nose and cheek gradients across a painted face.
        weight = g.mul(g.mul(portrait, 0.80), g.gate(lum, 0.12, 0.40))
        vivid = g.mix(weight, vivid, g.mix(0.14, mid, dark))
        occlusion = g.node("ShaderNodeAmbientOcclusion", "衣物遮光")
        occlusion.samples = 4
        occlusion.inputs["Distance"].default_value = height * 0.024
        shadow = g.mul(
            g.add(1.0, g.mul(-1.0, occlusion.outputs["AO"])),
            g.add(0.82, g.mul(-0.75, portrait)),
        )
        vivid = g.mix(shadow, vivid, (0.36, 0.27, 0.41, 1), "接触阴影", "MULTIPLY")
        color = g.mix(pal, painted, vivid)
        spot = g.vec("DOT_PRODUCT", n, (-0.578, 0.366, -0.729))
        peak = g.mul(g.gate(spot, 0.992, 0.998), g.add(1.0, g.mul(-0.97, portrait)))
        color = g.mix(g.mul(peak, 0.69), color, rgb("FFFAF7"), "小面积反光")
    elif role == "flat":
        color = g.mix(pal, base, mid)
    elif role in ("hair", "metal", "gem"):
        accent = rgb("DBE8FF") if role == "hair" else rgb("FFF6EB")
        color = g.mix(
            g.mul(sheen, 0.92 if role == "hair" else 0.47), color, accent, "亮带"
        )
    if role == "hair":
        overlap = g.node("ShaderNodeAmbientOcclusion", "发束间的遮光")
        overlap.inputs["Distance"].default_value = height * 0.043
        overlap.samples = 4
        shadow = g.mul(
            g.gate(overlap.outputs["AO"], 0.92, 0.22), g.gate(z, -0.41, -0.85)
        )
        color = g.mix(
            g.mul(shadow, 0.70), color, (0.48, 0.48, 0.63, 1), "背光", "MULTIPLY"
        )
    if role == "gem":
        pos = g.node("ShaderNodeTexCoord").outputs["Generated"]
        local = g.vec("SUBTRACT", pos, (0.5, 0.5, 0.5))
        r = g.vec("DOT_PRODUCT", local, local)
        core = g.gate(r, 0.247, 0.045, "宝石发光核心")
        edge = g.gate(r, 0.164, 0.295)
        color = g.mix(g.mul(edge, 0.67), color, rgb("AF4925"))
        color = g.mix(g.mul(core, 0.85), color, rgb("FFECAC"))
        color = g.mix(g.mul(g.gate(facing, 0.943, 0.995), 0.64), color, rgb("FFE4A4"))
    out = g.node("NodeGroupOutput")
    g.put(out.inputs[0], color)
    g.arrange(out)
    return tr


def install(mat, role, palette, group, cfg):
    mat.pass_index = {"hair": 1, "skin": 2, "keep": 3}.get(role, 4)
    if role == "keep":
        return
    mat.use_nodes = True
    tr = mat.node_tree
    g = Nodes(tr)
    out = next(
        (n for n in tr.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output),
        None,
    )
    if out is None:
        out = g.node("ShaderNodeOutputMaterial")
    bsdf = next((n for n in tr.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf:
        src = bsdf.inputs["Base Color"]
        color = src.links[0].from_socket if src.is_linked else src.default_value[:]
        alpha = bsdf.inputs["Alpha"]
    else:
        color = mat.diffuse_color[:]
        alpha = None
    x, y = out.location
    branch = g.node("ShaderNodeGroup", "插画动态 · " + role)
    branch.node_tree = group
    branch.location = (x + 80, y + 80)
    branch.width = 200
    g.put(branch.inputs[0], color)
    branch.inputs[4].default_value = float(palette is not None)
    if palette:
        for k, code in enumerate(cfg["palettes"][palette]):
            g.put(branch.inputs[k + 1], rgb(code))
        mat.diffuse_color = rgb(cfg["palettes"][palette][1])
    emit = g.node("ShaderNodeEmission")
    emit.location = (x + 330, y + 80)
    emit.inputs["Strength"].default_value = 2.0 ** (-cfg["exposure"])
    g.put(emit.inputs[0], branch.outputs[0])
    result = emit.outputs[0]
    if alpha and (alpha.is_linked or alpha.default_value < 0.999):
        transparent = g.node("ShaderNodeBsdfTransparent")
        transparent.location = (x + 330, y - 170)
        mix = g.node("ShaderNodeMixShader")
        mix.location = (x + 535, y + 100)
        g.put(
            mix.inputs[0],
            alpha.links[0].from_socket if alpha.is_linked else alpha.default_value,
        )
        g.put(mix.inputs[1], transparent.outputs[0])
        g.put(mix.inputs[2], result)
        result = mix.outputs[0]
    out.location = (x + 795, y)
    g.put(out.inputs["Surface"], result)


def ink(scene, layer, height, floor, cfg):
    layer.use_pass_z = True
    layer.use_pass_normal = True
    layer.use_pass_object_index = True
    layer.use_pass_material_index = True
    tr = bpy.data.node_groups.new("Form3D · 插画动态 · 通用线稿", "CompositorNodeTree")
    scene.compositing_node_group = tr
    scene.render.use_compositing = True
    tr.interface.new_socket(
        name="Image", in_out="OUTPUT", socket_type="NodeSocketColor"
    )
    g = Nodes(tr)
    src = g.node("CompositorNodeRLayers")
    src.scene = scene
    src.layer = layer.name

    def filt(x, kind):
        op = g.node("CompositorNodeFilter")
        op.inputs["Type"].default_value = kind
        g.put(op.inputs[0], x)
        return op.outputs[0]

    def expand(x, step):
        op = g.node("CompositorNodeDilateErode")
        op.inputs["Size"].default_value = step
        g.put(op.inputs[0], x)
        return op.outputs[0]

    # Laplacian measures the sum of opposite depth differences (nxLockEdge).
    depth = g.calc("MINIMUM", src.outputs["Depth"], height * 40)
    jump = g.calc("ABSOLUTE", filt(depth, "Laplace"))
    q = scene.render.resolution_y / 1600
    line = g.gate(jump, 0.00135 * height, 0.006 * height, "前后发束与轮廓")
    normals = filt(src.outputs["Normal"], "Sobel")
    ng = g.node("CompositorNodeSeparateColor")
    g.put(ng.inputs[0], normals)
    fold = g.gate(
        g.calc(
            "MAXIMUM", ng.outputs[0], g.calc("MAXIMUM", ng.outputs[1], ng.outputs[2])
        ),
        1.96,
        3.48,
    )
    internal = g.gate(filt(src.outputs["Object Index"], "Sobel"), 0.3, 1.2)
    edge = g.calc(
        "MAXIMUM",
        line,
        g.mul(cfg["seams"], g.calc("MAXIMUM", g.mul(0.69, fold), internal)),
    )
    # Delicate features need finer ink than the hard-surface parts.
    tags = src.outputs["Material Index"]
    hair = g.calc("COMPARE", tags, 1.0, 0.1)
    skin = g.calc("COMPARE", tags, 2.0, 0.1)
    eyes = g.calc("COMPARE", tags, 3.0, 0.1)
    # Suppress normal-pass lines on the nose and lips. Keep actual intersections.
    border = g.gate(filt(tags, "Sobel"), 0.1, 0.8)
    # A seam between two locks should not inherit the face or armour outline.
    # Keep a single fine stroke where the locks meet the skin.
    inside = g.mul(hair, g.calc("SUBTRACT", 1.0, border))
    inner = g.mul(cfg["hairLines"], g.calc("MAXIMUM", line, g.mul(0.62, internal)))
    weight = g.mul(hair, 0.56)
    depth_edge = g.gate(jump, 0.005 * height, 0.014 * height)
    weight = g.add(
        weight,
        g.mul(skin, g.add(0.96, g.mul(-0.78, g.calc("MAXIMUM", border, depth_edge)))),
    )
    hard = g.mul(edge, g.calc("SUBTRACT", 1.0, weight))
    # A material boundary generates a response on both sides. Preserve the
    # painted lash/lip and suppress its halo on the skin, never the silhouette.
    features = g.calc("MAXIMUM", eyes, g.mul(skin, expand(eyes, 1)))
    hard = g.mul(hard, g.add(1.0, g.mul(cfg["featureLines"] - 1.0, features)))
    edge = g.add(g.mul(inside, inner), g.mul(g.calc("SUBTRACT", 1.0, inside), hard))
    alpha = src.outputs["Alpha"]
    dist = max(1, ceil(q * cfg["line"]))
    outside = g.calc("SUBTRACT", expand(alpha, dist), expand(alpha, -dist))
    # Only the silhouette gains width at print resolution.
    if dist > 1:
        extra = q * cfg["line"] - (dist - 1)
        narrow = g.calc("SUBTRACT", expand(alpha, dist - 1), expand(alpha, 1 - dist))
        outside = g.calc("MAXIMUM", narrow, g.mul(extra, outside))
    thick = g.calc("MAXIMUM", edge, outside)
    aa = g.node("CompositorNodeAntiAliasing")
    aa.inputs["Threshold"].default_value = 0.075
    g.put(aa.inputs[0], thick)
    smooth = aa.outputs[0]
    over = g.node("CompositorNodeAlphaOver")

    def pigment(key):
        return tuple(c * 2.0 ** -cfg["exposure"] for c in rgb(cfg[key])[:3]) + (1.0,)

    background = pigment("paper")
    if cfg["shadow"]:
        # Flatten the actual silhouette into a coloured cel cast shadow.
        pin = g.node("CompositorNodeCornerPin", "地面 · 斜投影")
        dx, dy, tilt = cfg["projection"]
        y0 = floor * (1.0 - dy) - tilt * 0.15 - 0.001
        for i, (u, v) in enumerate(((0, 1), (1, 1), (0, 0), (1, 0)), 1):
            pin.inputs[i].default_value = (u + dx * (v - floor), y0 + v * dy + u * tilt)
        g.put(pin.inputs[0], expand(alpha, max(1, round(5 * q))))
        mask = g.gate(pin.outputs[0], 0.042, 0.28)
        mask = expand(mask, max(1, round(2 * q)))
        aa_mask = g.node("CompositorNodeAntiAliasing")
        g.put(aa_mask.inputs[0], mask)
        background = g.mix(aa_mask.outputs[0], background, pigment("shadow"))
    g.put(over.inputs[0], background)
    g.put(over.inputs[1], src.outputs["Image"])
    opacity = g.calc(
        "SUBTRACT",
        1.0,
        g.calc("POWER", g.calc("SUBTRACT", 1.0, smooth, clamp=True), 1.64),
    )
    paint = g.mix(
        g.mul(opacity, min(cfg["line"], 1.0)),
        over.outputs[0],
        pigment("ink"),
        "描线浓度",
    )
    output = g.node("NodeGroupOutput")
    g.put(output.inputs[0], paint)
    g.arrange(output)


def frame_scene(scene, points, settings):
    angle, el = map(radians, (settings["angle"], settings["elevation"]))
    axis = Vector((sin(angle) * cos(el), -cos(angle) * cos(el), sin(el)))
    data = bpy.data.cameras.new("Form3D · 插画")
    cam = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(cam)
    cam.rotation_euler = (-axis).to_track_quat("-Z", "Y").to_euler()
    basis = np.array(cam.rotation_euler.to_matrix())
    uv = points @ basis
    middle = (uv.min(0) + uv.max(0)) / 2
    size = uv.max(0) - uv.min(0)
    height = points[:, 2].max() - points[:, 2].min()
    scale = max(size[0], size[1], height, 1.0e-5)
    r = scene.render
    ratio = np.array([r.resolution_x, r.resolution_y]) / max(
        r.resolution_x, r.resolution_y
    )
    center = middle.copy()
    if settings["lens"]:
        data.type = "PERSP"
        data.lens = settings["lens"]
        data.sensor_fit = "AUTO"
        focal = data.lens / data.sensor_width
        dist = scale * 3.0
        for _ in range(9):
            depth = dist + center[2] - uv[:, 2]
            pp = (uv[:, :2] - center[:2]) * focal / depth[:, None]
            a, b = pp.min(0), pp.max(0)
            center[:2] += (a + b) * 0.5 * dist / focal
            dist = max(scale * 0.9, dist * (((b - a) / ratio).max() / settings["fit"]))
        depth = dist + center[2] - uv[:, 2]
        floor = 0.5 + ((uv[:, 1] - center[1]) * focal / (depth * ratio[1])).min()
    else:
        data.type = "ORTHO"
        data.ortho_scale = max(size[:2] / ratio) / settings["fit"]
        floor = 0.5 - size[1] / (2 * data.ortho_scale * ratio[1])
        dist = scale * 3.0
    cam.location = Vector(basis @ center) + axis * dist
    data.clip_start = scale * 0.001
    data.clip_end = dist + scale * 10.0
    scene.camera = cam
    return max(float(height), float(scale) * 0.001), float(floor)
