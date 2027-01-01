"""Generate labels on the bound meshes, independent of preview LOD and file name."""
import numpy as np


def seam_ids(gl):
    parts = {m["name"].removeprefix("NX_"): m["primitives"][0] for m in gl.d["meshes"]}
    canonical = {}
    result = {}
    for k in ("Train", "Lining"):
        xyz = gl.values(parts[k]["attributes"]["POSITION"], 3)
        result[k] = np.fromiter((canonical.setdefault(tuple(p), len(canonical)) for p in xyz),
                                dtype=np.int32, count=len(xyz))
    return result


def bind_panels(gl, mapping, keep, profile):
    meshes = {m["name"].removeprefix("NX_"): m["primitives"][0] for m in gl.d["meshes"]}
    counts = {}
    def label(k, name, data):
        attr = meshes[k]["attributes"]
        count = gl.d["accessors"][attr["POSITION"]]["count"]
        if len(data) != count or not np.any(data):
            raise ValueError(f"{k} 的 {name} 分区需要重新绑定")
        attr[name] = gl.acc(data, "f", target=34962)
        counts[k] = count

    for part in ("Details", "Hosiery"):
        names = mapping[part+".objects"].tolist()
        tags = np.zeros(len(names), dtype=np.uint8)
        for group, members in profile["trims"][part].items():
            for name in members:
                if name not in names:
                    raise ValueError(f"{part} 缺少 {name} 的绑定")
                tags[names.index(name)] = int(group)
        labels = tags[mapping[part+".oid"]]
        label(part, "_NXTRIM", labels[keep] if part == "Details" else labels)
    region = profile["facing"]
    owner = mapping["Coat.objects"].tolist().index(region["panel"])
    facing = (mapping["Coat.oid"] == owner) & np.isin(mapping["Coat.v"], region["ids"])
    label("Coat", "_NXFACING", facing)
    ids = seam_ids(gl)
    for k, arr in ids.items():
        if not np.array_equal(arr, profile["seamIDs"][k]):
            raise ValueError(f"{k} 的接缝顺序已改变，请从新裁片重新生成接缝与碰撞数据")
        label(k, "_NXSEAM", arr)
    return dict(counts=counts, seams=int(max(max(a) for a in ids.values()))+1, motion=profile.get("motion"),
                facing=dict(clearance=region["clearance"]))
