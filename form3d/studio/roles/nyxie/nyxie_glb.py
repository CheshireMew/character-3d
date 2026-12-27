"""Write the role-specific GLB without changing indexed skins or clips."""

from pathlib import Path
import numpy as np
import json, struct


def container(path):
    with Path(path).open("rb") as file:
        magic, version, length, jn, k = struct.unpack("<4sIII4s", file.read(20))
        if magic != b"glTF" or k != b"JSON" or version != 2:
            raise ValueError("需要 GLB 2.0")
        d = json.loads(file.read(jn))
        size, k = struct.unpack("<I4s", file.read(8))
        if length != file.tell() + size:
            raise ValueError("播放版长度不正确")
        return d, file.tell()


def load(path):
    d, offset = container(path)
    with Path(path).open("rb") as file:
        file.seek(offset)
        return GLB(d, bytearray(file.read()))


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


class GLB:
    def __init__(self, doc, blob):
        self.d = doc
        self.bin = blob

    def add(self, key, item):
        a = self.d[key]
        a.append(item)
        return len(a) - 1

    def view(self, raw, target=None):
        self.bin.extend(b"\x00" * (-len(self.bin) % 4))
        v = dict(buffer=0, byteOffset=len(self.bin), byteLength=len(raw))
        if target:
            v["target"] = target
        self.bin.extend(raw)
        return self.add("bufferViews", v)

    def acc(self, a, t="f", size=None, target=None, limits=False, sparse=False):
        a = np.ascontiguousarray(a, dtype=t)
        size = size or (1 if a.ndim == 1 else a.shape[1])
        obj = dict(
            componentType={"f": 5126, "H": 5123, "I": 5125, "B": 5121}[t],
            count=a.size // size,
            type={1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4", 16: "MAT4"}[size],
        )
        if limits:
            r = a.reshape(-1, size)
            obj.update(min=r.min(0).tolist(), max=r.max(0).tolist())
        if sparse:
            nz = np.flatnonzero(np.any(a != 0, axis=1))
            if len(nz) and len(nz) < 0.77 * len(a):
                short = len(a) < 65536
                obj["sparse"] = dict(
                    count=len(nz),
                    indices=dict(
                        bufferView=self.view(
                            nz.astype("H" if short else "I").tobytes()
                        ),
                        componentType=5123 if short else 5125,
                    ),
                    values=dict(bufferView=self.view(a[nz].tobytes())),
                )
        if "sparse" not in obj:
            obj["bufferView"] = self.view(a.tobytes(), target)
        return self.add("accessors", obj)

    def texture(self, name, raw):
        im = self.add(
            "images", dict(mimeType="image/png", name=name, bufferView=self.view(raw))
        )
        return dict(index=self.add("textures", dict(source=im)))

    def values(self, i, cols):
        a = self.d["accessors"][i]
        v = self.d["bufferViews"][a["bufferView"]]
        return np.frombuffer(
            self.bin,
            dtype={5126: "<f4", 5123: "<u2", 5125: "<u4"}[a["componentType"]],
            offset=v.get("byteOffset", 0) + a.get("byteOffset", 0),
            count=cols * a["count"],
        ).reshape(-1, cols)

    def compact(self):
        d = self.d
        data = self.bin
        gl = self

        def views():
            for a in d["accessors"]:
                if "bufferView" in a:
                    yield a
                if "sparse" in a:
                    yield from (a["sparse"]["indices"], a["sparse"]["values"])
            yield from d["images"]

        used = sorted(set(o["bufferView"] for o in views()))
        lookup = {}
        old = d["bufferViews"]
        d["bufferViews"] = []
        gl.bin = bytearray()
        for key in used:
            item = old[key]
            start = item.get("byteOffset", 0)
            assert not item.get("byteStride")
            lookup[key] = gl.view(
                memoryview(data)[start : start + item["byteLength"]], item.get("target")
            )
        for obj in views():
            obj["bufferView"] = lookup[obj["bufferView"]]

    def document(self):
        self.bin.extend(b"\0" * (-len(self.bin) % 4))
        self.d["buffers"] = [dict(byteLength=len(self.bin))]
        doc = json.dumps(
            self.d,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
            default=lambda x: x.item(),
        ).encode("utf8")
        doc += b" " * (-len(doc) % 4)
        return doc

    def save(self, path):
        doc = self.document()
        with path.open("xb") as dst:
            dst.write(
                struct.pack(
                    "<4sIII4s",
                    b"glTF",
                    2,
                    len(doc) + len(self.bin) + 28,
                    len(doc),
                    b"JSON",
                )
            )
            dst.write(doc)
            dst.write(struct.pack("<I4s", len(self.bin), b"BIN\x00"))
            dst.write(self.bin)
        print(
            "Output",
            path,
            round(path.stat().st_size / 1e6, 2),
            "MB",
            len(self.d["nodes"]),
            "nodes",
            flush=True,
        )
