"""Read-only front projection of two registered playback surfaces in the bind pose."""
import json
import mmap
from pathlib import Path

import numpy as np

from ..file_info import stamp
from ..geometry import Part
from ..glb import GLB
from ..glb_accessors import unpack
from ..glb_container import container
from ..validation import require
from . import catalog as reg


def binding(doc, name):
    """Accept only meshes that already share the GLB's root coordinates."""
    nodes = [(i, node) for i, node in enumerate(doc["nodes"]) if "mesh" in node
             and doc["meshes"][node["mesh"]].get("name") == name]
    require(len(nodes) == 1, f"{name} 缺失或有多个实例，请指定唯一的播放版网格")
    index, node = nodes[0]
    scene = doc["scenes"][doc.get("scene", 0)]
    require(index in scene["nodes"] and not {"matrix", "translation", "rotation", "scale"}.intersection(node),
            f"{name} 含局部变换，请先在相同空间取出实际表面")
    mesh = doc["meshes"][node["mesh"]]
    require(len(mesh["primitives"]) == 1, f"{name} 需要单个图元")
    prim = mesh["primitives"][0]
    require(prim.get("mode", 4) == 4 and "indices" in prim and not prim.get("extensions", {}).get("KHR_draco_mesh_compression"),
            f"{name} 需要未压缩的索引三角网格")
    require(not any(node.get("weights", mesh.get("weights", []))), f"{name} 有非零默认形态，需检查变形后的表面")
    return index, node, prim


def _surface(gl, name):
    doc = gl.d
    index, node, prim = binding(doc, name)
    pos = prim["attributes"]["POSITION"]
    indices = prim["indices"]
    for k in (pos, indices):
        a = doc["accessors"][k]
        view = doc["bufferViews"][a["bufferView"]]
        require(view["buffer"] == 0 and "sparse" not in a and "EXT_meshopt_compression" not in view.get("extensions", {}),
                f"{name} 需要连续的内嵌顶点和索引")
    require(doc["accessors"][pos]["componentType"] == 5126 and doc["accessors"][pos]["type"] == "VEC3"
            and doc["accessors"][indices]["type"] == "SCALAR", f"{name} 的坐标或索引格式不支持")
    v = unpack(gl, pos).astype(float) * 1000
    f = unpack(gl, indices).reshape(-1, 3)
    # A glTF name may contain spaces or symbols that are not Form3D part IDs.
    return Part(f"mesh_{index}", v, f), node.get("skin")


def _legacy_brooch(gl, item, names):
    # Old playback meshes store both inlays inside NX_Details. Never guess
    # index ranges or let a diagnostic create/upgrade the binding profile.
    from .roles.nyxie.brooch import PIECES
    sources = {"NX_" + short: key for key, short in PIECES.items()}
    require(set(names) == set(sources), "找不到指定的两层网格")
    details, _ = _surface(gl, "NX_Details")
    folder = reg.directory(item["character"])
    path = folder / "bindings.json"
    mapping = json.loads(reg.read(path))["mapping"] if path.exists() else folder / reg.bootstrap()["mapping"]
    require(Path(mapping).is_file(), "缺少旧版胸针绑定表，请恢复该播放版对应的 mapping 文件")
    with np.load(mapping, allow_pickle=False) as bindings:
        objects = bindings["Details.objects"].tolist()
        ids = bindings["Details.oid"]
    require(len(ids) == len(details.v), "旧版胸针和部件绑定的顶点数不匹配")
    parts = []
    for name in names:
        require(sources[name] in objects, f"旧版绑定表缺少 {sources[name]}")
        mask = ids == objects.index(sources[name])
        selected = mask[details.f]
        require(selected.any() and np.array_equal(selected.any(axis=1), selected.all(axis=1)),
                f"{name} 的旧版分区缺失或跨面")
        faces = details.f[selected[:, 0]]
        parts.append(Part(name, details.v[mask], (np.cumsum(mask)-1)[faces]))
    return parts


def _read(path, item, names):
    doc, offset = container(path)
    look = doc["scenes"][doc.get("scene", 0)].get("extras", {}).get("nyxie", {}).get("look", {})
    require(len(doc["buffers"]) == 1 and "uri" not in doc["buffers"][0], "需要单个内嵌 GLB 缓冲区")
    # Only touch the position and index buffers for the selected parts.
    with path.open("rb") as fp, mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ) as buf, memoryview(buf)[offset:] as data:
        gl = GLB(doc, data)
        missing = set(names) - {m.get("name") for m in doc["meshes"]}
        if (item["adapter"] == "nyxie" and not look.get("insets")
                and missing == {"NX_Ruby", "NX_Slit"} and look.get("id") == reg.bootstrap()["version"]):
            parts = _legacy_brooch(gl, item, names)
            mode = "mapped"
        else:
            (front, a), (back, b) = [_surface(gl, n) for n in names]
            require(a == b, "两层没有共用同一蒙皮空间")
            parts, mode = [front, back], "separate"
    return parts, mode, look.get("quality", item.get("quality"))


def sample(front, back, at_mm=None):
    """Positive distance means the intended foreground was hit first."""
    if at_mm is None:
        lo, hi = front.bounds[:, :2]
        offsets = np.array([[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1]])
        at_mm = (lo + hi) / 2 + offsets * (hi - lo) / 4
    xy = np.asarray(at_mm, dtype=float)
    require(xy.ndim == 2 and xy.shape[1] == 2 and len(xy) and np.isfinite(xy).all(),
            "at_mm 需要一组有限的 X、Y 毫米坐标")
    z = max(front.bounds[1, 2], back.bounds[1, 2]) + 1
    axis = np.array([0., 0., -1.])
    samples = []
    for x, y in xy:
        origin = np.array([x, y, z])
        a, b = (min((h["distance_mm"] for h in part.hits(origin, axis)), default=None)
                for part in (front, back))
        gap = None if a is None or b is None else round(b - a, 6)
        state = ("unmeasured" if gap is None else "reversed" if gap < 0 else
                 "coincident" if gap == 0 else "ordered")
        samples.append(dict(at_mm=[float(x), float(y)], gap_mm=gap, order=state))
    states = {s["order"] for s in samples}
    return dict(samples=samples, order=("reversed" if "reversed" in states else
                "ordered" if states == {"ordered"} else "inconclusive"))


def inspect_layers(front=None, back=None, character=None, version=None, at_mm=None):
    require(all(isinstance(s, str) and s for s in (front, back)) and front != back,
            "请指定不同的前层和后层网格")
    item = reg.status(character, version)
    require("runtime" not in item["changed"], "播放版文件已改变，请核对实际版本")
    path = Path(item["files"]["runtime"]["path"])
    (a, b), mode, quality = _read(path, item, (front, back))
    require(stamp(path) == item["files"]["runtime"], "检查中播放版发生变化，请重新核对版本")
    return dict(character=item["character"], version=item["version"], quality=quality,
                synchronized=item["synchronized"], changed=item["changed"],
                runtime=str(path), layout=mode, projection="bind-pose GLB +Z, orthographic",
                front=front, back=back, vertices={front: len(a.v), back: len(b.v)},
                **sample(a, b, at_mm))
