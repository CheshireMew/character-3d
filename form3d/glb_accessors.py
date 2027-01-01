"""glTF accessors backed by bytes, a memory map or a seekable GLB stream."""

import numpy as np

from .glb_container import decode_chunks, inspect_stream
from .validation import require

TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class BufferData:
    """Read a view or accessor, preserving byte stride, sparse data and optional normalization."""

    def __init__(self, doc, data, offset=0, *, editing=False):
        self.d, self.data, self.offset = doc, data, offset
        self.stream = hasattr(data, "read")
        # A builder may append data before it has written the final buffer length.
        self.length = len(data) - offset if editing else doc["buffers"][0]["byteLength"]

    @classmethod
    def from_stream(cls, stream):
        doc, offset = inspect_stream(stream)
        return cls(doc, stream, offset)

    def view(self, index):
        spec = self.d["bufferViews"][index]
        origin = spec.get("byteOffset", 0)
        require(spec["buffer"] == 0 and not spec.get("extensions") and origin >= 0 and
                0 <= spec["byteLength"] <= self.length - origin, "不支持压缩或越界的播放数据")
        return self.offset + origin, spec

    def _read(self, start, size):
        self.data.seek(start)
        data = self.data.read(size)
        require(len(data) == size, "GLB 二进制数据不完整")
        return data

    def bytes(self, index):
        start, spec = self.view(index)
        size = spec["byteLength"]
        if self.stream:
            return self._read(start, size)
        return self.data[start:start + size]

    def rows(self, ref, component, count, width):
        start, spec = self.view(ref["bufferView"])
        dtype = np.dtype(TYPES[component])
        stride = spec.get("byteStride", width * dtype.itemsize)
        shift = ref.get("byteOffset", 0)
        size = (count - 1) * stride + width * dtype.itemsize
        require(count > 0 and stride >= width * dtype.itemsize and shift >= 0
                and shift + size <= spec["byteLength"], "属性数据越界")
        data = self.data
        start += shift
        if self.stream:
            data = self._read(start, size)
            start = 0
        return np.ndarray((count, width), dtype, data, start, (stride, dtype.itemsize))

    def array(self, index, *, normalize=True, copy=True):
        a = self.d["accessors"][index]
        count, width, component = a["count"], WIDTH[a["type"]], a["componentType"]
        sparse = a.get("sparse")
        if "bufferView" in a:
            x = self.rows(a, component, count, width)
            if copy or sparse:
                x = x.copy()
        else:
            x = np.zeros((count, width), TYPES[component])
        if sparse:
            indices = sparse["indices"]
            ids = self.rows(indices, indices["componentType"], sparse["count"], 1).ravel()
            require(ids.dtype.kind == "u" and ids[-1] < count and np.all(ids[1:] > ids[:-1]),
                    "稀疏属性索引错误")
            x[ids] = self.rows(sparse["values"], component, sparse["count"], width)
        if normalize:
            if a.get("normalized"):
                x = np.maximum(-1., x.astype(float) / np.iinfo(x.dtype).max)
            require(x.dtype.kind != "f" or np.isfinite(x).all(), "播放数据包含非有限值")
        return x


def unpack(gl, index):
    """Return independent, unnormalized data that may be edited during conversion."""
    return BufferData(gl.d, gl.bin, editing=True).array(index, normalize=False)


def read_glb(path):
    """Load a small static asset, keeping one backing buffer for all of its views."""
    from pathlib import Path

    return decode_chunks(Path(path).read_bytes())


def attribute(glb, index):
    doc, data = glb
    return BufferData(doc, data).array(index, normalize=False, copy=False)


def image_range(doc, offset, ref):
    require(ref.get("texCoord", 0) == 0 and not ref.get("extensions"), "需要未变换的首套 UV")
    image = doc["images"][doc["textures"][ref["index"]]["source"]]
    view = doc["bufferViews"][image["bufferView"]]
    require(view["buffer"] == 0, "贴图需来自同一 GLB")
    return [offset+view.get("byteOffset",0), view["byteLength"]]
