"""Continuous facial fields, polar sections and linked lid meshes for any head."""

from dataclasses import replace

import numpy as np
from scipy.interpolate import RBFInterpolator

from ..anatomy import head
from ..character import infer
from ..geometry import Part
from ..validation import fields, positive, require, vec
from .assembly import follow, register
from .portrait_mask import mask

HEAD = "part [anatomy features sections eyelids crease_mm]"
FACE = "part [center_mm size_mm features sections vertices pins feather_mm limit_mm follow]"
# Field centres and sigma are fractions of the editable head bounding box.
ZONES = {
    "forehead": (0, 0.16, 0.36, 0.15),
    "brow": (0.21, 0.012, 0.143, 0.047),
    "socket": (0.21, -0.085, 0.137, 0.063),
    "zygoma": (0.325, -0.166, 0.095, 0.058),
    "cheek": (0.22, -0.235, 0.14, 0.093),
    "jaw": (0.26, -0.34, 0.11, 0.079),
    "chin": (0, -0.434, 0.148, 0.06),
    "nose": (0, -0.21, 0.048, 0.064),
    "lip": (0, -0.324, 0.086, 0.032),
}


def adjust(p, r, state):
    require(not p.locked and p.guide is None, "需要可编辑的头部网格", "locked")
    center = vec(r.get("center_mm", p.bounds.mean(0)))
    size = vec(r.get("size_mm", np.ptp(p.v, axis=0)))
    require(np.all(size > 0), "头部范围应为正")
    x, y, z = ((p.v - center) / size).T
    front = np.clip(-y * 4, 0, 1)
    v = p.v.copy()
    for key, amount in r.get("features", {}).items():
        require(key in ZONES, "未知面部区域", zone=key)
        x0, z0, sx, sz = ZONES[key]
        if isinstance(amount, dict):
            fields(amount, "forward_mm width_mm lift_mm side")
            lateral, forward, up = [
                float(amount.get(k, 0)) for k in ("width_mm", "forward_mm", "lift_mm")
            ]
            side = amount.get("side", "both")
        else:
            lateral, forward, up, side = 0, float(amount), 0, "both"
        require(side in ("left", "right", "both"), "面部侧别无效")
        dx = (np.abs(x) - x0) if side == "both" else (x - x0 if side == "left" else x + x0)
        falloff = np.exp(-0.5 * ((dx / sx) ** 2 + ((z - z0) / sz) ** 2)) * front**2 * (3 - 2 * front)
        if key in ("jaw", "zygoma"):
            falloff = np.sqrt(falloff)
        v[:, 0] += falloff * lateral * np.tanh(12 * x)
        v[:, 1] -= falloff * forward
        v[:, 2] += falloff * up
    rows = r.get("sections", [])
    residuals = []
    if rows:
        # Measurements are radial distances at world height, 0° front and 90° right.
        positions = []
        offsets = []
        delta = v - center
        rho = np.linalg.norm(delta[:, :2], axis=1)
        unit = delta[:, :2] / np.maximum(rho[:, None], 1e-9)
        domain = np.c_[unit * size[0] * 0.38, delta[:, 2]]
        for row in rows:
            fields(row, "z_mm rays")
            for angle, radius in row["rays"]:
                theta = np.deg2rad(angle)
                at = np.r_[
                    np.sin(theta) * size[0] * 0.38,
                    -np.cos(theta) * size[0] * 0.38,
                    row["z_mm"] - center[2],
                ]
                dist = np.linalg.norm(domain - at, axis=1)
                near = np.argsort(dist)[:8]
                w = 1 / np.maximum(dist[near], 1e-4) ** 2
                change = positive(radius, "radius") - np.average(rho[near], weights=w)
                positions.append(at)
                offsets.append(change)
                residuals.append(dict(z_mm=row["z_mm"], angle=angle, delta_mm=float(change)))
        require(positions, "截面没有测量数据")
        rbf = RBFInterpolator(
            np.asarray(positions),
            np.asarray(offsets),
            kernel="gaussian",
            epsilon=3 / min(size),
            degree=-1,
            smoothing=0.002,
        )
        v[:, :2] += unit * rbf(domain)[:, None]
    blend = mask(p, r, state)
    v = p.v + (v - p.v) * blend[:, None]
    peak = float(np.linalg.norm(v - p.v, axis=1).max())
    require(peak <= r.get("limit_mm", np.inf), "头部造型超过位移限制", "constraint", peak_mm=peak)
    from .fusion import verify

    verify(p, v)
    return replace(p, v=v), dict(peak_mm=peak, sections=residuals, preserved=int((blend == 0).sum()))


def lids(p, crease):
    o = p.origin
    grid = p.v.reshape(o["rows"], o["columns"], 3)
    closing = np.asarray(o["_shape"]).reshape(grid.shape)
    u = np.linspace(-1, 1, o["columns"])
    arc = np.sqrt(1 - 0.96 * u * u)
    for row, part, sign, height in (
        (-1, "upper_lid", 1, 1.5),
        (0, "lower_lid", -1, 1.05),
        (-1, "crease", 1, 0.55),
    ):
        edge = grid[row].copy()
        if part == "crease":
            edge[:, 2] += arc * crease
        edge[:, 1] -= 0.56
        mesh = np.stack([edge, edge + np.c_[0 * u, 0.16 * arc, height * sign * arc]])
        delta = np.tile(closing[row], (2, 1))
        delta[:, 1] = 0
        if part == "crease":
            delta *= 0.46
        name = p.name.replace(".sclera.", f".{part}.")
        i = np.arange(len(u) - 1)
        j = i + len(u)
        faces = np.vstack([np.c_[i, i + 1, j + 1], np.c_[i, j + 1, j]])
        if sign < 0:
            faces = faces[:, ::-1]
        yield Part(
            name,
            mesh.reshape(-1, 3),
            faces,
            "#ad756d" if part == "crease" else "#efbbaa",
            origin=dict(o, region=part, rows=2, _shape=delta.tolist()),
        )


def generate(ctx, r):
    fields(r, "kind part anatomy features sections eyelids crease_mm")
    name = r["part"]
    spec = dict(center_mm=[0, 0, 0])
    spec.update(r.get("anatomy", {}))
    spec.update(kind="head", id=name)
    parts = {p.name: p for p in head(spec)}
    require(name in parts and not set(parts) & ctx.scene.keys(), "头部部件已存在", "conflict")
    p = parts[name]
    features = {"forehead": 0.85, "brow": 1.1, "zygoma": 0.85, "cheek": 1.15, "jaw": 0.32}
    features.update(r.get("features", {}))
    parts[name], stats = adjust(p, dict(features=features, sections=r.get("sections", [])), ctx.state)
    for other in list(parts.values()):
        if r.get("eyelids", True) and other.origin.get("region") == "sclera":
            for item in lids(other, r.get("crease_mm", 3.5)):
                require(item.name not in ctx.scene, "眼周部件已存在", "conflict")
                parts[item.name] = item
    ctx.scene.update(parts)
    for key, item in parts.items():
        if key != name and item.origin.get("parent") == name:
            link = dict(kind="attach", id="face." + key, part=key, parent=name, mode="spring", strength=1)
            register(ctx, link)
            ctx.scene[key] = follow(p, parts[name], item, ctx.state["links"][link["id"]])
    for section, table in infer(parts).items():
        require(not set(table) & ctx.design.get(section, {}).keys(), "新头部与已有控制重名", "conflict")
        ctx.design.setdefault(section, {}).update(table)
    ctx.state["recipes"]["head." + name] = r
    return dict(part=name, parts=list(parts), **stats)


def sculpt(ctx, r):
    fields(r, "kind part center_mm size_mm features sections vertices pins feather_mm limit_mm follow")
    p = ctx.part(r["part"])
    new, stats = adjust(p, r, ctx.state)
    ctx.scene[p.name] = new
    for key in r.get("follow", []):
        register(
            ctx, dict(kind="attach", id="face." + key, part=key, parent=p.name, mode="spring", strength=1)
        )
        ctx.scene[key] = follow(p, new, ctx.part(key), ctx.state["links"]["face." + key])
    return dict(part=p.name, **stats)
