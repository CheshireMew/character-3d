"""Fit Designer patterns to the registered Nyxie bind pose. No project or GLB writes."""
import json
import math
import os
import sqlite3
import struct
import sys
from dataclasses import replace
from functools import lru_cache

import numpy as np

from .. import designer_strands as hair
from .. import designer_wardrobe as wear
from ..designer_wardrobe_cloth import dress
from ..designer_wardrobe_geometry import Outfit
from ..designer_wardrobe_items import accessorize
from ..geometry import Part
from ..glb_accessors import BufferData
from ..glb_space import meters, millimeters
from ..glb_space import world as axis_world
from ..project_storage import current_info
from ..runtime_paths import ROOT
from ..validation import require
from .catalog import playback_container

LIBRARY = ROOT / "artifacts/form3d-designer"
# Work in Designer's Z-up millimetres, close to the centre of the torso.
OFFSET = np.array([0., 52., 0.])


def xyz(v):
    return millimeters(v) + OFFSET


def world(v):
    return meters(v - OFFSET)


def projects():
    for path in LIBRARY.glob("*.f3d"):
        try:
            rev, info = current_info(path.resolve(), timeout=.5)
            recipe = (info.get("designer") or {}).get("recipe", {})
            parts = {k: recipe[k] for k in ("strands", "wardrobe") if recipe.get(k)}
            if parts:
                yield dict(name=path.stem, rev=rev, recipe=parts)
        except (sqlite3.Error, ValueError, AttributeError):
            continue


def catalog():
    return dict(slots=wear._slots(True, False), outfits=wear._presets(True, False),
                hair=[dict(id=k, label=v) for k, v in hair.STYLES.items() if k != "original"],
                projects=list(projects()))


class Fitting:
    def __init__(self, path):
        g, start = playback_container(path)
        nodes, skin = g["nodes"], g["skins"][0]
        meta = g["scenes"][g.get("scene", 0)]["extras"]["nyxie"]["atelier"]
        require(meta.get("fit") == "Fit02" and meta.get("hair") == "HairFlow41", "需要夜希 Fit02 骨架")
        meshes = {n["name"]: g["meshes"][n["mesh"]]["primitives"][0] for n in nodes if "mesh" in n}
        # Read just the required buffer views, leaving clips, textures and morphs on disk.
        with open(path, "rb") as stream:
            data = BufferData(g, stream, start).array

            def part(key, name, **origin):
                p = meshes["NX_" + key]
                attrs = p["attributes"]
                pos = xyz(data(attrs["POSITION"]))
                joints = data(attrs["JOINTS_0"])
                weights = data(attrs["WEIGHTS_0"]).astype(float)
                weights /= weights.sum(1, keepdims=True)
                return Part(name, pos, data(p["indices"]).reshape(-1, 3),
                            origin=origin, skin=np.column_stack((joints, weights)))

            names = [nodes[j]["name"] for j in skin["joints"]]
            centers = xyz(np.linalg.inv(data(skin["inverseBindMatrices"]).reshape(-1, 4, 4))[:, 3, :3])
            self.rig = [dict(name=k, head_mm=p.tolist()) for k, p in zip(names, centers)]
            self.joints = dict(zip(names, centers))
            self.arm = np.array([name.startswith(("UpperArm_", "LowerArm_", "Hand_", "BicepsTwist_",
                                                  "ForearmTwist_", "Rest_UpperArm_", "Rest_LowerArm_"))
                                 for name in names], float)
            self.pivot = self.joints["UpperArm_L"]
            delta = self.joints["Hand_L"] - self.pivot
            self.angle = math.atan2(-delta[2], delta[0])
            body = part("Body", "body", _rig=self.rig)
            # GLB splits vertices along UV seams. A cloth shell offset along
            # those split normals tears open on the sleeves and calves.
            _, ids, remap = np.unique(body.v.round(4), axis=0, return_index=True, return_inverse=True)
            body = replace(body, v=self.rotate(body.v[ids], body.skin[ids], 1),
                           f=remap.reshape(-1)[body.f], skin=body.skin[ids])
            face = part("Face", "face", version="sick",
                        _designer_head=dict(origin=[0., 19., 1516.], scale=1.12))
            self.scene = dict(body=body, face=face, top=part("Coat", "top"),
                              skirt=part("ShortSkirt", "skirt"), socks=body)
            self.old_hair = part("Hair", "hair.original")
        self.schema = wear.catalog({**self.scene, "body": replace(body, origin={"version": "sick"})})

    def rotate(self, v, skin, direction):
        # Rotate by each vertex's arm influence, then invert with the SAME
        # weights after cutting. The shoulder seam stays connected to the chest.
        amounts = (self.arm[skin[:, :4].astype(int)] * skin[:, 4:]).sum(1)
        angle = amounts * self.angle * direction
        side = np.sign(v[:, 0])
        x, z = abs(v[:, 0]) - self.pivot[0], v[:, 2] - self.pivot[2]
        out = v.copy()
        out[:, 0] = side * (self.pivot[0] + x * np.cos(angle) - z * np.sin(angle))
        out[:, 2] = self.pivot[2] + x * np.sin(angle) + z * np.cos(angle)
        return out

    @lru_cache(maxsize=2)
    def hairstyle(self, raw):
        config = json.loads(raw)
        if not config:
            return {**self.scene, "hair.original": self.old_hair}
        scene = hair.apply(self.scene, config)
        require(any(k.startswith("hair.") for k in scene), "发型没有可见发束，请选完整发型")
        return scene

    def fit(self, recipe):
        require(isinstance(recipe, dict) and recipe.keys() <= {"strands", "wardrobe"}, "造型格式无效")
        strands = recipe.get("strands", {})
        wardrobe = recipe.get("wardrobe", {})
        require(isinstance(strands, dict) and isinstance(wardrobe, dict), "造型参数无效")
        scene = self.hairstyle(json.dumps(strands, sort_keys=True))
        cfg = wear._resolve(self.schema, wardrobe)
        slots = set(cfg) - {"layers"}
        slots.update(k for k, row in wardrobe.items() if k != "layers" and row.get("style") == "none")
        if strands:
            slots.add("hair")
            # The original jewellery is attached to the old locks. Re-seat the
            # crescent on the new outer surface unless a different pin was chosen.
            if "pin" not in slots:
                cfg["pin"] = wear._resolve(self.schema, {"pin": dict(style="pendant", x=17, z=21)})["pin"]
                slots.add("pin")
        w = Outfit(scene, cfg, "sick")
        w.shoulder = self.pivot[2]
        w.arm_start = self.pivot[0] + 51
        w.hand = self.pivot[0] + np.linalg.norm(self.joints["Hand_L"] - self.pivot)
        w.neck = self.joints["Neck"][2] + 12
        w.waist = scene["skirt"].bounds[1, 2] + 1
        w.hip = self.joints["UpperLeg_L"][2]
        w.knee = self.joints["LowerLeg_L"][2]
        w.skirt_scale = (w.waist - w.knee) / 440
        dress(w)
        accessorize(w)
        # Keep a little overlap at the opening. The original Fit02 body is
        # masked below its garter. Each shorter sock exposes a different area.
        sock = w.parts["socks"].bounds[1, 2] - 9 if "socks" in cfg else 736
        boot = w.parts["wear.shoes"].bounds[1, 2] - 14 if "shoes" in cfg else 0
        extra = scene["body"].origin["_rig"][len(self.rig):]
        info = dict(slots=sorted(slots), skinFrom=max(sock, boot) / 1000, boot=boot / 1000,
                    joints=[dict(name=b["name"], parent=b["parent"],
                    pos=world(np.array(b["head_mm"])).tolist()) for b in extra], springs=[], pieces=[])
        data = bytearray()

        def pack(v, dtype):
            a = np.ascontiguousarray(v, dtype=dtype)
            offset = len(data)
            data.extend(a.tobytes())
            data.extend(b"\0" * (-len(data) % 4))
            return [offset, a.size]

        for key, p in w.parts.items():
            o = p.origin or {}
            if o.get("kind") not in ("designer_wear", "designer_strand"):
                continue
            is_hair = o["kind"] == "designer_strand"
            skin = p.skin
            require(skin is not None, "部件没有绑定骨架 " + key)
            v = p.v if is_hair else self.rotate(p.v, skin, -1)
            if key == "wear.shoes.sole":
                v = v.copy()
                v[:, 2] -= v[:, 2].min() * np.clip((v[:, 2].max() - v[:, 2]) / np.ptp(v[:, 2]), 0, 1)
            faces = p.f
            if boot and (key == "socks" or key.startswith("wear.socks.")):
                faces = faces[v[faces, 2].max(1) > boot]
                if not len(faces):
                    continue
            row = dict(name=key, color=p.color, metal=o.get("_metal", 0), rough=o.get("_rough", .74),
                       opacity=o.get("opacity", 1), pos=pack(world(v), "<f4"), faces=pack(faces, "<u4"),
                       skin=pack(skin[:, :4], "<u2"), weights=pack(skin[:, 4:], "<f4"))
            if p.art is not None:
                row["tint"] = pack(p.art[:, 2:5], "<f4")
            if is_hair:
                row["normal"] = pack(axis_world(p.normals), "<f4")
            if p.texture is not None and p.art is not None:
                row["map"] = pack(p.texture, "u1")
                row["uv"] = pack(p.art[:, :2], "<f4")
            info["pieces"].append(row)
            info["springs"].extend(o.get("_strand_springs", []))
        return info, data


def serve():
    model = None
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if request["op"] == "catalog":
                result, data = catalog(), b""
            else:
                if model is None:
                    model = Fitting(json.loads(os.environ["FORM3D_SELECTION"])["files"]["runtime"]["path"])
                result, data = model.fit(request["recipe"])
            head = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf8")
        except Exception as e:
            head, data = json.dumps({"error": str(e) or "无法生成这套造型"}).encode(), b""
        head += b" " * (-len(head) % 4)
        sys.stdout.buffer.write(struct.pack("<II", len(head) + len(data) + 4, len(head)) + head)
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    serve()
