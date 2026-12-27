"""Input adapters. Only the optional HairLab importer touches character-3d."""
import json
from pathlib import Path
import subprocess

import igl
import numpy as np

from .geometry import Part, fields, loft, positive, primitive, require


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
            fields(config, "name object color locked material binding reason")
            origin = dict(meta, object=config["object"], material=config.get("material"),
                          binding=config.get("binding", "readonly"),
                          reason=config.get("reason", "旧快照只支持观察和提案"))
            yield Part(config["name"], data[f"v{i}"], data[f"f{i}"], config.get("color", "#adc6d0"),
                       config.get("locked", False), origin, data[f"ids{i}"])


def hairlab(row):
    from scripts.hairlab.engine import Design, document, merge
    from scripts.hairlab.recipes import DEFAULTS
    def spec_at(path):
        obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return obj.get("spec", obj)
    spec = spec_at(row["path"])
    if set(spec) <= set(DEFAULTS):
        spec = {"recipe": spec}
    if "head_from" in row:
        spec["head"] = merge(spec_at(row["head_from"])["head"], spec.get("head", {}))
    require("binding" not in spec, "绑定的原始曲线需先从 Blender 提取网格快照")
    model = Design(document(spec))
    model.require_valid()
    names = row.get("only", list(model.locks))
    require(isinstance(names, list) and names, "only 应为非空发束列表")
    mirrors = {item["mirror"]: k for k, item in model.definitions.items() if "mirror" in item}
    for key in names:
        lock = model.locks[key]
        rings = lock.rings(model.cfg["sides"])
        point = np.max(lock.profile[-1, :3]) < 1e-8
        v, f = loft(rings[:-1], rings[-1,0]) if point else loft(rings)
        item = model.definitions[key]
        parent = item.get("parent", "")
        if "mirror" in item:
            item = model.definitions[item["mirror"]]
            parent = mirrors.get(item.get("parent"), "")
        origin = dict(kind="hairlab", lock=key, group=lock.group, sides=model.cfg["sides"],
                      axis=lock.axis.tolist(), parent=parent, at=item.get("at", .72) if parent else None,
                      collection="hair."+names[0])
        if key == names[0]:
            origin["_spec"] = model.spec
        from .hair import guide_data
        guide = guide_data(lock)
        shading = None if lock.normals is None else np.vstack([lock.normals,np.zeros((2,3))])
        yield Part("hair."+key, v, f, row.get("color", "#584e75"), row.get("locked", False),
                   origin, guide=guide,shading=shading)


def build(rows, rig=None, chains=None):
    require(isinstance(rows, list) and rows, "sources 需要非空数组")
    from .rig import bind, chain_rig
    rig = chain_rig(rig or [], chains or [])
    parts, rules = {}, {}
    for row in rows:
        style = row.get("style")
        rule = row.get("bind")
        row = {k: v for k, v in row.items() if k not in ("style", "bind")}
        kind = row["kind"]
        if kind in ("pilot_pattern","locks"):
            from .patterns import generate
            generated = generate(row,rig,parts)
        elif kind == "snapshot":
            fields(row, "kind path")
            generated = snapshot(row["path"])
        elif kind == "strand_cards":
            from .strand_cards import cards
            fields(row, "kind plan curl")
            generated = cards(row["plan"], row.get("curl", 1.0))
        elif kind == "hairlab":
            fields(row, "kind path only locked color head_from")
            generated = hairlab(row)
        else:
            if kind == "ear":
                from .construction import ear
                v,f = ear(row)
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
                fields(row, "kind vertices triangles id color locked")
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
            generated = [Part(row["id"], v, f, row.get("color", "#adc6d0"), row.get("locked", False), origin)]
        for part in generated:
            if rule is not None:
                rules[part.name] = rule
            if style is not None:
                from .anime import styled
                part = styled(part, style)
            require(part.name not in parts, f"部件 ID 重复 {part.name}")
            parts[part.name] = part
    require(rig or not rules, "请先声明 rig")
    return bind(parts,rig,rules) if rig else parts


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
