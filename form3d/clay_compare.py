"""Read-only paired views of raw GLB meshes and/or Form3D revisions, without remeshing."""
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation

from .camera import shared_cameras
from .geometry import Part
from .review_layers import font
from .serialization import b64, encode
from .studio.compare import geometry_file
from .validation import fields, positive, require, vec


def local_matrix(node):
    if "matrix" in node:
        return vec(node["matrix"], 16).reshape(4, 4).T
    result = np.eye(4)
    result[:3, 3] = vec(node.get("translation", [0, 0, 0]))
    scale = vec(node.get("scale", [1, 1, 1]))
    rotation = Rotation.from_quat(vec(node.get("rotation", [0, 0, 0, 1]), 4))
    result[:3, :3] = rotation.as_matrix() * scale
    return result


def surface(name, points, faces, normals, transform):
    linear = transform[:3, :3]
    det = np.linalg.det(linear)
    require(np.isfinite(det) and det != 0, "静态节点缩放退化", part=name)
    v = points @ linear.T + transform[:3, 3]
    if normals is not None:
        normals = normals @ np.linalg.inv(linear)
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    return Part(name, v, faces if det > 0 else faces[:, ::-1], shading=normals)


def raw_parts(raw, alignment):
    doc = raw.d
    scene = doc["scenes"][doc.get("scene", 0)]
    # glTF metres (Y up) -> millimetres (Z up, face toward -Y).
    axes = np.array([[1000, 0, 0, 0], [0, 0, -1000, 0], [0, 1000, 0, 0], [0, 0, 0, 1]])
    stack = [(root, alignment @ axes) for root in scene["nodes"]]
    seen, parts = set(), {}
    while stack:
        i, parent = stack.pop()
        require(i not in seen and 0 <= i < len(doc["nodes"]), "GLB 场景含循环或重复节点")
        seen.add(i)
        node = doc["nodes"][i]
        world = parent @ local_matrix(node)
        stack.extend((child, world) for child in node.get("children", []))
        if "mesh" not in node:
            continue
        require("EXT_mesh_gpu_instancing" not in node.get("extensions", {}), "请先展开 GPU 实例")
        mesh = doc["meshes"][node["mesh"]]
        for j, prim in enumerate(mesh["primitives"]):
            require(prim.get("mode", 4) == 4 and "KHR_draco_mesh_compression" not in prim.get("extensions", {}),
                    "灰模对照需要未压缩的三角面", node=i, primitive=j)
            attr = prim["attributes"]
            points = raw.array(attr["POSITION"])
            ids = raw.array(prim["indices"]).ravel() if "indices" in prim else np.arange(len(points))
            require(len(ids) % 3 == 0, "三角面索引数量不正确", node=i)
            normals = raw.array(attr["NORMAL"]) if "NORMAL" in attr else None
            name = f"node{i}.{j}"
            parts[name] = surface(name, points, ids.reshape(-1, 3), normals, world)
    require(parts, "默认场景没有三角面")
    return parts


def label(value):
    require(isinstance(value, str) and value.strip(), "需要非空的版本或机位名称")
    return value.strip()


def source(db, spec):
    fields(spec, "path rev label scale yaw_deg offset_mm")
    require(("path" in spec) != ("rev" in spec), "每版请指定一个 GLB 路径或工程修订号")
    scale = positive(spec.get("scale", 1), "scale")
    yaw = float(vec([spec.get("yaw_deg", 0)], 1)[0])
    transform = np.eye(4)
    transform[:3, :3] = Rotation.from_euler("z", yaw, degrees=True).as_matrix() * scale
    transform[:3, 3] = vec(spec.get("offset_mm", [0, 0, 0]))
    info = dict(scale=scale, yaw_deg=yaw, offset_mm=transform[:3, 3].tolist())
    if "path" in spec:
        path = Path(spec["path"]).resolve()
        require(path.suffix.lower() == ".glb" and path.is_file(), "请指定已有的 GLB", path=str(path))
        info.update(path=str(path), label=label(spec.get("label", path.stem)))
        with geometry_file(path) as raw:
            parts = raw_parts(raw, transform)
    else:
        rev = spec["rev"]
        info.update(rev=rev, label=label(spec.get("label", f"r{rev}")))
        parts = {n: surface(n, p.v, p.f, p.shading, transform) for n, p in db.scene(rev).items()}
    info.update(surfaces=len(parts), triangles=sum(len(p.f) for p in parts.values()))
    return parts, info


def view_title(view):
    if isinstance(view, dict):
        return f"{view['yaw_deg']}°  /  仰角 {view['elevation_deg']}°"
    return {"front": "正面", "back": "背面", "side": "侧面", "three": "斜前方",
            "left": "另一侧", "top": "顶视"}.get(view, f"{view}°")


def plan(q, frames):
    shots = q.get("shots", [{}])
    require(isinstance(shots, list) and shots, "shots 需要一组或多组机位")
    rows = []
    for shot in shots:
        fields(shot, "label camera views")
        title = label(shot["label"]) if "label" in shot else ""
        camera = {**q.get("camera", {}), **shot.get("camera", {})}
        views = shot.get("views", q.get("views", ["front", "three", "side", "back"]))
        for cam in shared_cameras(frames, camera, views):
            w, h = cam.size
            require(128 <= min(w, h) and w*h <= 6_000_000, "单格边长至少 128 像素，面积不超过 600 万像素")
            rows.append((f"{title}  {view_title(cam.view)}".strip(), cam))
    return rows


def sheet(rows, names, render):
    width = max(cam.size[0] for _, cam in rows)
    height = sum(cam.size[1]+38 for _, cam in rows)
    require((2*width+4)*height <= 64_000_000, "拼图过大，请改用 HTML 分机位查看或减小单格尺寸")
    page = Image.new("RGB", (2*width+4, height), "#f1f1f1")
    pen, face = ImageDraw.Draw(page), font()
    y = 0
    for title, cam in rows:
        w, h = cam.size
        for side, (name, img) in enumerate(zip(names, render(cam))):
            x = (width+4)*side
            pen.rectangle((x, y, x+width-1, y+37), fill="#313131")
            caption = f"{name}   ·   {title}"
            f = face
            if hasattr(face, "font_variant"):
                f = face.font_variant(size=max(10, min(21, int(16*(width-20)/pen.textlength(caption, font=face)))))
            require(pen.textlength(caption, font=f) <= width-6, "列名过长，请缩短 label 或加大图宽")
            pen.text((x+width//2, y+19), caption, anchor="mm", fill="white", font=f)
            page.paste(img, (x+(width-w)//2, y+38))
        y += h+38
    return page


def html(rows, names, render):
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    views = []
    for title, cam in rows:
        pictures = []
        for img in render(cam):
            stream = BytesIO()
            img.save(stream, "JPEG", quality=96, subsampling=0)
            pictures.append("data:image/jpeg;base64," + b64(stream.getvalue()))
        views.append(dict(title=title, pictures=pictures, size=list(cam.size)))
    data = encode(dict(names=names, views=views)).replace("<", r"\u003c")
    return template.replace("/*DATA*/", data)


def run(db, renderer, q):
    path = Path(q["out"]).resolve()
    ext = path.suffix.lower()
    require(ext in (".png", ".html") and path.parent.is_dir() and not path.exists(),
            "请在已有目录指定新的 PNG 或 HTML 路径")
    frames, info = zip(*(source(db, q[k]) for k in ("base", "candidate")))
    names = [item["label"] for item in info]
    require(names[0] != names[1], "两版名称相同，请分别指定 label")
    rows = plan(q, frames)

    def render(cam):
        for frame in frames:
            yield renderer.image(frame, cam, "clay", contact=True)

    try:
        with renderer.batch(frames):
            if ext == ".png":
                image = sheet(rows, names, render)
                with path.open("xb") as fp:
                    image.save(fp, "PNG")
            else:
                page = html(rows, names, render)
                with path.open("x", encoding="utf-8") as fp:
                    fp.write(page)
    finally:
        renderer.prune(set())
    return dict(path=str(path), mode="clay", pose="bind", live_fit=False,
                base=info[0], candidate=info[1], views=[dict(label=t, camera=c.as_dict()) for t, c in rows])
