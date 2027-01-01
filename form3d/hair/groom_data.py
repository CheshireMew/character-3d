"""Read static render strands without solving, joining or resampling them."""
from dataclasses import dataclass
from pathlib import Path
from struct import unpack_from

import numpy as np

from ..glb_space import from_world
from ..validation import fields, positive, require, vec


@dataclass
class Strands:
    xyz: np.ndarray
    offsets: np.ndarray
    radius: np.ndarray
    guides: int
    space: str

    def __post_init__(self):
        require(self.xyz.ndim == 2 and self.xyz.shape[1] == 3 and
                np.isfinite(self.xyz).all(), "发丝坐标需要有限的三维点")
        require(self.offsets.ndim == 1 and len(self.offsets) >= 2 and
                self.offsets[0] == 0 and self.offsets[-1] == len(self.xyz) and
                np.all(np.diff(self.offsets) >= 2), "每根发丝至少两点，offsets 须覆盖全部点")
        require(self.radius.shape == (len(self.xyz),) and np.isfinite(self.radius).all()
                and np.all(self.radius >= 0) and
                np.all(np.maximum.reduceat(self.radius, self.offsets[:-1]) > 0),
                "需要每点半径，允许收尖，不允许整根零宽")

    @property
    def bounds(self):
        return np.stack((self.xyz.min(0), self.xyz.max(0)))

    def summary(self):
        return dict(space=self.space, strands=len(self.offsets)-1, guides=self.guides,
                    points=len(self.xyz), bounds_mm=self.bounds.tolist(),
                    median_diameter_mm=float(np.median(self.radius)*2))


def _npz(path, spec):
    space = spec["space"]
    require(space in ("z-up-mm", "y-up-mm", "z-up-m", "y-up-m"), "请指定 NPZ 的坐标系和单位")
    scale = 1000. if space.endswith("-m") else 1.
    with np.load(path, allow_pickle=False) as data:
        p = np.asarray(data["xyz"], dtype=float)
        require(p.ndim in (2, 3) and p.shape[-1] == 3 and p.size, "xyz 需为 N×3 或 K×N×3")
        if p.ndim == 3:
            require("offsets" not in data, "规则点阵无需 offsets")
            off = np.arange(len(p)+1)*p.shape[1]
        else:
            raw = data["offsets"]
            require(raw.ndim == 1 and raw.dtype.kind in "iu", "offsets 需要整数数组")
            off = raw.astype(np.int64)
        if "radius" in data:
            require("radius_mm" not in spec, "已有 radius，不能覆盖原半径")
            rad = np.asarray(data["radius"], dtype=float)
            require(rad.shape == p.shape[:-1], "radius 形状应与 xyz 点阵一致")
            rad = rad.ravel()*scale
        else:
            rad = np.full(p.size//3, positive(spec["radius_mm"], "radius_mm"))
        p = p.reshape(-1, 3)*scale
        if space.startswith("y-up"):
            p = from_world(p)
        guides = 0
        if "groom_guide" in data:
            marker = data["groom_guide"]
            require(marker.shape == (len(off)-1,) and np.isin(marker, (0, 1)).all(),
                    "groom_guide 应为逐根的 0 或 1")
            require(len(off) and off[0] == 0 and off[-1] == len(p) and
                    np.all(np.diff(off) >= 2), "无效的发丝边界")
            render = marker == 0
            guides = int((~render).sum())
            require(render.any(), "只有引导线，无法测量可见细发")
            take = np.repeat(render, np.diff(off))
            off = np.r_[0, np.diff(off)[render].cumsum()]
            p, rad = p[take], rad[take]
    return Strands(p, off, rad, guides, space)


def _anyhair(path, guides_only=False):
    """Restricted reader for AnyHair's static Ogawa v1 writer, not arbitrary Alembic."""
    b = path.read_bytes()
    require(b[:8] == b"Ogawa\xff\x00\x01", "需要完整的静态 AnyHair Ogawa v1 文件")
    tag = 1 << 63

    def integer(at):
        require(0 <= at <= len(b)-8, "Ogawa 地址越界")
        return unpack_from("<Q", b, at)[0]

    def pointer(route):
        at = integer(8)
        for i in route:
            require(0 < at < tag and i < integer(at), "缺少 AnyHair 静态毛发数据")
            at = integer(at+8*(i+1))
        return at

    def read(*route):
        at = pointer(route)
        require(at > tag, "无效的 AnyHair 数据节点")
        start = at-tag
        end = start+8+integer(start)
        require(end <= len(b), "毛发数据被截断")
        return memoryview(b)[start+8:end]

    meta = bytes(read(3))
    require(meta in (b"_ai_Application=AnyHair;_ai_Description=Static UE Groom (cm)",
                     b"_ai_Application=AnyHair WebGPU;_ai_Description=Static UE Groom (cm)"),
            "仅支持 AnyHair 静态 UE Groom 厘米导出")
    matrix = np.frombuffer(read(2, 1, 0, 0, 2, 0)[16:], "<f8")
    require(np.array_equal(matrix, np.eye(4).ravel()), "需要未附加变换的 AnyHair 导出")

    def array(branch, *prop, dtype="<f4"):
        data = read(2, 1, branch, 0, 0, *prop, 0)
        require(len(data) >= 20 and len(data) % 4 == 0, "无效的静态数组")
        return np.frombuffer(data[16:], dtype)

    def layer(branch):
        props = bytes(read(2, 1, branch, 0, 0, 6))
        require(b"curveBasisAndType" in props and b"width" in props and
                b"groom_guide" in bytes(read(2, 1, branch, 0, 0, 5, 6)),
                "无法确认毛发层与直径字段")
        counts = array(branch, 2, dtype="<i4")
        flags = array(branch, 5, 0, dtype="<i4")
        require(flags.shape == counts.shape and np.all(flags == (branch == 1))
                and np.all(counts >= 2), "引导线和可见发丝未正确分层")
        off = np.r_[0, counts.cumsum()]
        p = array(branch, 1).reshape(-1, 3)
        # UE centimetres (+X forward) -> Form3D millimetres (-Y forward).
        return Strands(p[:, [1, 0, 2]]*[-10., -10., 10.], off,
                       array(branch, 4).astype(float)*5., 0, "anyhair-ue-cm")

    guides = layer(1)
    if guides_only:
        return guides
    require(integer(pointer((2, 1))) == 4 and b"RenderStrands" in bytes(read(2, 1, 3)),
            "需要含 RenderStrands 的完整 Groom，仅引导线无法测量覆盖")
    result = layer(2)
    result.guides = len(guides.offsets)-1
    return result, guides


def load(spec):
    fields(spec, "path space center_mm radius_mm guides")
    path = Path(spec["path"])
    if path.suffix.lower() == ".abc":
        require("space" not in spec and "radius_mm" not in spec, "ABC 自带单位与直径")
        data, guides = _anyhair(path)
        if "guides" in spec:
            other = _anyhair(Path(spec["guides"]), guides_only=True)
            require(np.array_equal(guides.offsets, other.offsets) and
                    np.allclose(guides.xyz, other.xyz, rtol=0, atol=1.e-4),
                    "外部引导线与 Groom 内的引导线不一致")
    else:
        require(path.suffix.lower() == ".npz" and "guides" not in spec,
                "需要 .npz 或 AnyHair 静态 .abc，独立 guides 只用于核对 ABC")
        data = _npz(path, spec)
    data.xyz += vec(spec.get("center_mm", [0, 0, 0]))
    return data
