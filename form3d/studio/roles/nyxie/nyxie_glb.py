"""Write the role-specific GLB without changing indexed skins or clips."""

from pathlib import Path
import numpy as np

if not __package__:
    # The Blender entry points import this file directly from the role directory.
    import sys
    root = str(Path(__file__).resolve().parents[4])
    if root not in sys.path:
        sys.path.insert(0, root)

from form3d.glb import GLB as BaseGLB
from form3d.glb_container import container


def load(path):
    return GLB.load(path)


def texture(path, name):
    d, offset = container(path)
    img = next(im for im in d["images"] if im.get("name") == name)
    view = d["bufferViews"][img["bufferView"]]
    with Path(path).open("rb") as file:
        file.seek(offset + view.get("byteOffset", 0))
        return file.read(view["byteLength"])


def compare_positions(gl, baseline):
    # Test the real converter without creating another full-size playback file.
    d, offset = container(baseline)
    meshes = {m["name"]: m["primitives"][0] for m in d["meshes"]}
    diff = {}
    with Path(baseline).open("rb") as file:
        for mesh in gl.d["meshes"]:
            name = mesh["name"]
            a = d["accessors"][meshes[name]["attributes"]["POSITION"]]
            pos = gl.values(mesh["primitives"][0]["attributes"]["POSITION"], 3)
            if len(pos) != a["count"]:
                raise ValueError("顶点数发生变化 " + name)
            view = d["bufferViews"][a["bufferView"]]
            file.seek(offset + view.get("byteOffset", 0) + a.get("byteOffset", 0))
            base = np.frombuffer(file.read(len(pos) * 12), dtype="<f4").reshape(-1, 3)
            diff[name] = float(np.linalg.norm(base - pos, axis=1).max() * 1000)
    return diff


class GLB(BaseGLB):
    def document(self):
        # The Blender converter and the merged outfits both finish here.
        # Resolve F08's local paint charts after all vertex/LOD changes.
        for mesh in self.d.get("meshes", ()):
            if mesh.get("name") == "NX_Shoes":
                for p in mesh["primitives"]:
                    count = self.d["accessors"][p["attributes"]["POSITION"]]["count"]
                    if count == 25116 and (p.get("extras") or {}).get("atelierRanges"):
                        if __package__:
                            from .shoe_ranges import repair_shoe_ranges
                        else:
                            from shoe_ranges import repair_shoe_ranges
                        repair_shoe_ranges(p, count, self.values(p["indices"], 1).reshape(-1, 3))
            if mesh.get("name") != "NX_Face":
                continue
            for primitive in mesh["primitives"]:
                if "_NXTHROAT" in primitive["attributes"]:
                    if __package__:
                        from . import neck_uv
                    else:  # Blender runs blender_nyxie.py as a script.
                        import neck_uv
                    neck_uv.prepare(self, primitive)
        return super().document()

    def save(self, path):
        super().save(path)
        print(
            "Output",
            path,
            round(path.stat().st_size / 1e6, 2),
            "MB",
            len(self.d["nodes"]),
            "nodes",
            flush=True,
        )
