"""Input adapters for Form3D scenes, including editable hairstyles."""
import json
import subprocess
from copy import deepcopy
from pathlib import Path

import igl
import numpy as np

from .geometry import Part, primitive
from .serialization import b64
from .validation import fields, positive, require


def sculta(row):
    """Bring in one named solid. Use the backend's own polygon triangulation."""
    fields(row, "kind id color locked code part")
    require(isinstance(row["code"], str) and row["code"].strip(), "需要 Sculta 脚本")
    require(isinstance(row["part"], str) and row["part"], "需指定 Sculta 实体名称")
    msg = json.dumps(dict(code=row["code"], part=row["part"])).encode()
    try:
        proc = subprocess.run(["node", str(Path(__file__).with_name("sculta.mjs"))],
                              input=msg, capture_output=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Sculta 需要本机 Node.js 和 sculta-3d，调用失败 {exc}") from exc
    require(not proc.returncode, proc.stderr.decode("utf-8", "replace")[:1200], "sculta")
    raw = proc.stdout
    count = int.from_bytes(raw[80:84], "little")
    require(count and len(raw) == 84+50*count, "Sculta 返回的二进制 STL 无效")
    layout = np.dtype([("normal", "<3f"), ("points", "<f4", (3, 3)), ("extra", "<u2")])
    corners = np.frombuffer(raw, layout, offset=84)["points"].reshape(-1, 3)
    vertices, indices = np.unique(corners, axis=0, return_inverse=True)
    faces = indices.reshape(-1, 3)
    require(not (faces == np.roll(faces, 1, axis=1)).any(), "STL 精度导致了重合顶点")
    return vertices, faces


def snapshot(path):
    with np.load(path, allow_pickle=False) as data:
        meta = json.loads(str(data["meta"]))
        require(meta["format"] == 1 and meta["space"] == "evaluated-mm", "需要 Form3D Blender 快照")
        for i, config in enumerate(meta.pop("parts")):
            fields(config, "name object color locked material binding reason edges flow")
            origin = dict(meta, object=config["object"], material=config.get("material"),
                          binding=config.get("binding", "readonly"),
                          reason=config.get("reason", "旧快照只支持观察和提案"))
            for label in ("wire", "flow"):
                key = f"{label}{i}"
                if key in data:
                    import zlib
                    origin["_"+label] = b64(zlib.compress(data[key].tobytes()))
            v=data[f"v{i}"]
            corners=data.get(f"uv{i}")
            art=None
            if corners is not None:
                require(corners.shape==(*data[f"f{i}"].shape,2) and np.isfinite(corners).all(),"快照 UV 无效")
                art=np.ones((len(v),6),np.float32)
                art[data[f"f{i}"].ravel(),:2]=corners.reshape(-1,2)
            yield Part(config["name"],v,data[f"f{i}"],config.get("color","#adc6d0"),
                       config.get("locked",False),origin,data[f"ids{i}"],art=art,corners=corners)


def build(rows, rig=None, chains=None, *, supports=None):
    require(isinstance(rows, list) and rows, "sources 需要非空数组")
    from .rig import bind, chain_rig
    rig = chain_rig(rig or [], chains or [])
    parts, rules = {}, {}
    portrait_outfit = False
    from .trims import expand_pair, validate_pair
    pairs = [r["id"] for r in rows if r.get("kind")=="ruffle_pair"]
    rows = [item for r in rows for item in (expand_pair(r) if r.get("kind")=="ruffle_pair" else [r])]
    for row in rows:
        style = row.get("style")
        rule = row.get("bind")
        paint = row.get("paint")
        row = {k: v for k, v in row.items() if k not in ("style", "bind","paint")}
        kind = row["kind"]
        if kind=="base":
            from .bases import load
            generated = load(row,rig)
        elif kind=="body":
            from .body import generate
            dressed = row.pop("portrait_outfit", False)
            require(type(dressed) is bool, "portrait_outfit 需要布尔值")
            portrait_outfit |= dressed
            generated=generate(row,rig)
        elif kind in ("head","hand","limb"):
            from .anatomy import generate
            profile = row.pop("portrait_shape", False) if kind == "head" else False
            tint = row.pop("portrait_tint", False) if kind == "head" else False
            require(type(profile) is bool and type(tint) is bool, "portrait_shape 和 portrait_tint 需要布尔值")
            generated = generate(row)
            if profile:
                from .designer_face import portrait_shape
                generated = [portrait_shape(part) for part in generated]
            if tint:
                from .designer_hair import paint_portrait
                generated = [paint_portrait(part) for part in generated]
        elif kind == "studio":
            from .portrait import studio_parts
            generated = studio_parts(row)
        elif kind == "parted":
            from .parting import project_parts
            generated = project_parts(row)
        elif kind == "locks":
            from .patterns import generate
            generated = generate(row,rig,parts)
        elif kind == "measured":
            from .measured import generate
            generated=generate(row)
        elif kind == "snapshot":
            fields(row, "kind path")
            generated = snapshot(row["path"])
        elif kind == "hair_reconstruction":
            from .reconstruction_data import manifest
            from .reconstruction_review import read_scene
            fields(row,"kind path")
            generated=read_scene(row["path"],manifest(row["path"]),painted=True).values()
        elif kind in ("hair_wall", "hair_sweep", "hair_arch"):
            from .hair.wall import parts as wall_parts
            # Keep stored fitting marks and stroke ownership independent of
            # callers mutating the same nested recipe for a later revision.
            generated = wall_parts(deepcopy(row), parts if supports is None else {**supports, **parts})
        elif kind in ("hair_web", "lock_bank"):
            from .hair.junction import generate
            generated = generate(deepcopy(row))
        elif kind == "hairdeck":
            from .hair.native import parts as native_parts
            generated = native_parts(deepcopy(row))
        elif kind == "strand_cards":
            from .strand_cards import cards
            fields(row, "kind plan curl")
            generated = cards(row["plan"], row.get("curl", 1.0))
        elif kind in ("hair", "hairlab"):
            from .hair.collections import parts_from_design
            from .hair.engine import Design
            from .hair.inputs import source
            generated = parts_from_design(Design(source(row)),row)
        else:
            if kind == "ear":
                from .construction import ear
                v,f = ear(row)
            elif kind == "hoop":
                from .trims import hoop
                v,f = hoop(row)
            elif kind == "sewing":
                from .tailoring import sewing
                v,f = sewing(row,parts[row["parent"]])
            elif kind == "loft":
                v, f = primitive(row)
            elif kind == "field":
                from .construction import field
                v, f = field(row)
            elif kind == "drape":
                from .surfaces import drape
                fields(row, "kind input id parent span gap_mm color locked source")
                require(row["parent"] in parts, "请先声明饰件底面")
                require(row["input"]["kind"] in ("mesh", "file", "sculta", "processed"),
                        "提供局部 XY 平面上的饰件，Z 为浮雕高度")
                item = build([dict(row["input"], id=row["id"])])[row["id"]]
                size = np.ptp(item.v, axis=0)
                require(min(size[:2]) > 1.e-8, "平面饰件宽高不能为零")
                coords = item.v-item.v.min(0)
                coords[:, :2] /= size[:2]
                row["_uvh"] = coords.tolist()
                row["input"] = {k:v for k,v in item.origin.items() if not k.startswith("_")}
                row.setdefault("color", item.color)
                v, f = drape(row, parts[row["parent"]]), item.f
            elif kind == "processed":
                from .construction import refine, trim
                fields(row, "kind input id color locked refine trim")
                src = row["input"]
                require(src["kind"] in ("mesh", "file", "loft", "profile", "sculta", "field"),
                        "只对新建静态几何执行拓扑处理")
                original = build([dict(src, id=row["id"])])[row["id"]]
                v, f = original.v, original.f
                require("refine" in row or "trim" in row, "请指定加密或裁切")
                if "refine" in row:
                    v, f = refine(v, f, row["refine"])
                if "trim" in row:
                    v, f, rims = trim(v, f, row["trim"])
                    row["_rims"] = rims
                    row["rim_count"] = len(rims)
                row["input"] = original.origin
                row.setdefault("color", original.color)
            elif kind == "panel":
                from .surfaces import panel
                v, f = panel(row)
            elif kind in ("profile", "wrap"):
                from .surfaces import profile, wrap
                if kind == "wrap":
                    require(row["parent"] in parts, "先声明贴片的上游部件")
                    v, f = wrap(row, parts[row["parent"]])
                else:
                    v, f = profile(row)
            elif kind == "sculta":
                v, f = sculta(row)
            elif kind == "mesh":
                fields(row, "kind vertices triangles id color locked normals")
                v, f = row["vertices"], row["triangles"]
            elif kind == "file":
                fields(row, "kind path scale_mm id color locked")
                path = Path(row["path"])
                require(path.is_file() and path.suffix.lower() in {".obj", ".stl", ".ply", ".off"},
                        "需要现有 OBJ、STL、PLY 或 OFF 几何文件")
                v, f = igl.read_triangle_mesh(str(path))
                v *= positive(row["scale_mm"], "scale_mm")
            else:
                raise ValueError(f"未知建模来源 {kind}")
            origin = row if kind != "mesh" else {"kind": kind}
            generated = [Part(row["id"], v, f, row.get("color", "#adc6d0"), row.get("locked", False), origin,
                              shading=row.get("normals") if kind == "mesh" else None)]
        for part in generated:
            if kind=="hand" and row.get("articulate"):
                from .anatomy import articulate
                part=articulate(part,rig)
            if paint is not None:
                from dataclasses import replace
                fields(paint,"uv corner_uv rgba")
                require(not part.has_uv and (part.art is None or "rgba" not in paint),"已有绘制信息，不能隐式覆盖")
                require(("uv" in paint) != ("corner_uv" in paint), "按顶点传 uv，或按三角形的三个角传 corner_uv")
                corners = None
                if "corner_uv" in paint:
                    corners = np.asarray(paint["corner_uv"], dtype="f")
                    require(corners.shape == (*part.f.shape, 2) and np.isfinite(corners).all(), "面角 UV 必须与三角面对应")
                    uv = np.zeros((len(part.v), 2), "f")
                    uv[part.f] = corners
                else:
                    uv=np.asarray(paint["uv"],float)
                rgba=part.art[:,2:] if part.art is not None else np.broadcast_to(np.asarray(paint.get("rgba",[1]*4),float),(len(part.v),4))
                require(uv.shape==(len(part.v),2) and rgba.min()>=0 and rgba.max()<=1,"UV 或 RGBA 无效")
                part=replace(part,art=np.c_[uv,rgba],corners=corners,origin=dict(part.origin or {},_color_only=False))
            if rule is not None:
                rules[part.name] = rule
            if style is not None:
                from .anime import styled
                part = styled(part, style)
            require(part.name not in parts, f"部件 ID 重复 {part.name}")
            parts[part.name] = part
    for pair in pairs:
        validate_pair(parts,pair)
    require(rig or not rules, "请先声明 rig")
    result = bind(parts,rig,rules) if rig else parts
    if portrait_outfit:
        from .designer_wardrobe import default_outfit
        additions = default_outfit(result)
        require(not additions.keys() & result.keys(), "默认衣物与已有部件重名")
        result.update(additions)
    return result


def write_obj(parts, path):
    """Geometry handoff only. The database retains part metadata and source mapping."""
    target = Path(path)
    require(target.suffix.lower() == ".obj", "几何导出需使用 .obj")
    with target.open("x", encoding="utf-8") as stream:
        stream.write("# Form3D geometry in mm, Z up\n")
        offset = 1
        shaded = any(p.shading is not None for p in parts.values())
        for part in parts.values():
            stream.write(f"o {part.name}\n")
            np.savetxt(stream, part.v, fmt="v %.12g %.12g %.12g")
            if shaded:
                np.savetxt(stream,part.normals,fmt="vn %.9g %.9g %.9g")
                np.savetxt(stream,np.repeat(part.f+offset,2,axis=1),fmt="f %d//%d %d//%d %d//%d")
            else:
                np.savetxt(stream, part.f + offset, fmt="f %d %d %d")
            offset += len(part.v)
    return dict(path=str(target.resolve()), parts=list(parts), scope="geometry-mm")
