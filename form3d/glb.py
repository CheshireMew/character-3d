"""Shared binary glTF builder. Character-specific edits belong in the role adapter."""

from pathlib import Path

import numpy as np

from .glb_accessors import BufferData, TYPES, WIDTH
from .glb_container import chunks, decode_chunks, inspect_stream, json_chunk
from .validation import require

_SHAPE = {v: k for k, v in WIDTH.items()}
# uint32 can have either 'L' or 'I' as its type character on Windows.
_COMPONENT = {np.dtype(v): k for k, v in TYPES.items()}


def decode(raw):
    return GLB(*decode_chunks(raw))


class GLB:
    def __init__(self, doc, blob):
        self.d = doc
        self.bin = blob

    def add(self, key, item):
        a = self.d.setdefault(key, [])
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
        require(np.isfinite(a).all(), "GLB 数值溢出")
        obj = dict(
            componentType=_COMPONENT[a.dtype],
            count=a.size // size,
            type=_SHAPE[size],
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
        """Writable view of dense data, used for in-place pose and VRM corrections."""
        a = self.d["accessors"][i]
        require("bufferView" in a and "sparse" not in a and WIDTH[a["type"]] == cols,
                "原位修改需要匹配的连续属性")
        return BufferData(self.d, self.bin, editing=True).array(i, normalize=False, copy=False)

    def compact(self):
        d = self.d
        data = self.bin
        gl = self

        def views():
            for a in d.get("accessors", []):
                if "bufferView" in a:
                    yield a
                if "sparse" in a:
                    yield from (a["sparse"]["indices"], a["sparse"]["values"])
            yield from (im for im in d.get("images", []) if "bufferView" in im)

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

    @classmethod
    def load(cls, path):
        with Path(path).open("rb") as stream:
            doc, offset = inspect_stream(stream)
            binary = bytearray(stream.seek(0, 2) - offset)
            stream.seek(offset)
            require(stream.readinto(binary) == len(binary), "GLB 二进制数据不完整")
        return cls(doc, binary)

    def document(self):
        self.bin.extend(bytes(-len(self.bin) % 4))
        self.d["buffers"] = [dict(byteLength=len(self.bin))]
        return json_chunk(self.d)

    def build(self):
        return b"".join(chunks(self.document(), self.bin))

    def save(self, path):
        text = self.document()
        with Path(path).open("xb") as dst:
            dst.writelines(chunks(text, self.bin))


class Binary(GLB):
    """Form3D authoring API for typed arrays, also used to append to existing files."""

    def __init__(self, meta, data=b""):
        super().__init__(meta, bytearray(data))

    @property
    def doc(self):
        return self.d

    @property
    def blob(self):
        return self.bin

    def array(self, a, typ, dtype="<f4", bounds=False):
        return self.acc(a, dtype, size=WIDTH[typ], limits=bounds)

    def document(self):
        # The authored buffer's logical length excludes final GLB alignment padding.
        self.d["buffers"] = [dict(byteLength=len(self.bin))]
        return json_chunk(self.d)
