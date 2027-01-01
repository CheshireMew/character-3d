"""GLB 2.0 framing. File inspection never materializes the binary chunk."""

import json
from pathlib import Path
from struct import Struct

from .validation import require

_HEADER = Struct("<4sIII4s")
_CHUNK = Struct("<I4s")


def _header(raw, length):
    require(len(raw) == _HEADER.size, "GLB 文件头不完整")
    magic, version, total, size, tag = _HEADER.unpack(raw)
    require((magic, version, total, tag) == (b"glTF", 2, length, b"JSON")
            and size <= total - _HEADER.size, "需要完整的 GLB 2.0 文件")
    return size


def _inspect(read, total, *, embedded=True):
    size = _header(read(0, _HEADER.size), total)
    doc = json.loads(bytes(read(_HEADER.size, size)))
    end = _HEADER.size + size
    buffers = doc.get("buffers", [])
    if not embedded and (not buffers or "uri" in buffers[0]):
        return doc, None
    require(end + _CHUNK.size <= total, "缺少 GLB 二进制数据")
    length, tag = _CHUNK.unpack(read(end, _CHUNK.size))
    offset = end + _CHUNK.size
    require(tag == b"BIN\0" and length >= (buffers[0]["byteLength"] if buffers else 0)
            and offset + length <= total and (not embedded or offset + length == total),
            "GLB 二进制数据不完整", "invalid_glb")
    return doc, offset


def inspect_stream(stream, *, embedded=True):
    """Inspect an open stream and return its document and absolute BIN offset."""
    def read(start, length):
        stream.seek(start)
        return stream.read(length)

    return _inspect(read, stream.seek(0, 2), embedded=embedded)


def container(path, *, embedded=True):
    with Path(path).open("rb") as fp:
        return inspect_stream(fp, embedded=embedded)


def decode_chunks(raw):
    """The returned BIN view shares the original bytes, including their writability."""
    data = memoryview(raw)
    doc, offset = _inspect(lambda start, n: data[start:start+n], len(data))
    return doc, data[offset:]


def json_chunk(doc):
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
                      default=lambda x: x.item()).encode("utf8")
    return text + b" " * (-len(text) % 4)


def _prefix(text, remaining):
    total = _HEADER.size + len(text) + remaining
    require(total < 2**32, "超出 GLB 容器大小限制")
    return _HEADER.pack(b"glTF", 2, total, len(text), b"JSON") + text


def replacement_header(source, doc):
    """Replace JSON without decoding or buffering the remaining chunks."""
    with Path(source).open("rb") as stream:
        total = stream.seek(0, 2)
        stream.seek(0)
        skip = _HEADER.size + _header(stream.read(_HEADER.size), total)
    return _prefix(json_chunk(doc), total - skip), skip


def chunks(text, binary):
    pad = bytes(-len(binary) % 4)
    size = len(binary) + len(pad)
    yield _prefix(text, _CHUNK.size + size)
    yield _CHUNK.pack(size, b"BIN\0")
    yield binary
    yield pad
