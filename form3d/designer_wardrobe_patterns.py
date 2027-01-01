"""Editable pattern controls and the Nocturne layered outfit recipe."""

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator


def nocturne():
    ink, velvet, piping = "#252332", "#1d1a29", "#fff8fa"
    gold, ruby, lilac, lace = "#edb452", "#ba1434", "#a997d9", "#e1d6fa"
    skirt = dict(
        style="bell",
        color=ink,
        trim=piping,
        length=247,
        front=1,
        back=36,
        flare=47,
        pleats=14,
        fold=18,
        scallop=15,
        fabric="velvet",
        accent=lace,
        edging="night",
        trimWidth=6,
        ruffleCount=3,
        ruffle=38,
        sections=[dict(at=0), dict(at=48, width=102), dict(at=100, width=106)],
    )
    train = dict(
        slot="skirt",
        style="train",
        length=736,
        front=-93,
        back=-39,
        left=9,
        right=-11,
        flare=126,
        pleats=19,
        fold=21,
        opening=39,
        cascade=34,
        ruffle=0,
        sections=[
            dict(at=0),
            dict(at=33, width=101),
            dict(at=72, width=109, depth=97),
            dict(at=100, width=106, depth=104, y=9),
        ],
    )
    cape = dict(style="mantilla", length=148, front=155, opening=39, width=100)
    clothes = dict(
        top=dict(
            style="corset",
            color=velvet,
            trim=ink,
            length=0,
            reach=0,
            width=1,
            cuff="none",
            ease=5,
            fabric="velvet",
            edging="plain",
            accent=piping,
        ),
        skirt=skirt,
        cape=dict(cape, color="#302939", trim="#b9a2da", accent=lace, ruffle=29, ruffleCount=3),
        layers=[
            dict(
                id="sleeve",
                label="丁香纱袖",
                slot="top",
                style="sleeves",
                sleeve="puff",
                reach=99,
                width=28,
                cuff="lace",
                cuffHeight=24,
                trim=ink,
                accent="#45374e",
                fabric="tulle",
                color="#a694d2",
                opacity=42,
                trimOpacity=100,
                sections=[
                    dict(at=0),
                    dict(at=56, width=108),
                    dict(at=83, width=128, depth=131, y=-16),
                    dict(at=100, width=95, depth=95),
                ],
            ),
            dict(
                train,
                id="lining",
                label="藤紫裙衬",
                color=lilac,
                trim="#d3c4ef",
                edging="stars",
                trimWidth=2,
                fabric="tulle",
                length=750,
                opacity=76,
                trimOpacity=92,
                opening=24,
                spacing=3,
                flare=111,
                back=-47,
                front=-72,
                left=28,
                right=20,
            ),
            dict(
                train,
                id="train",
                label="星十字拖尾",
                color=ink,
                trim=piping,
                edging="cross",
                trimWidth=5,
                fabric="velvet",
                spacing=5,
            ),
            dict(
                cape,
                id="mantle",
                label="星夜短斗篷",
                slot="cape",
                color="#272532",
                trim=piping,
                accent=velvet,
                edging="cross",
                trimWidth=5,
                fabric="velvet",
                emblem="grin",
                spacing=4,
            ),
        ],
        belt=dict(style="chain", height=49, z=17, color=velvet, trim=gold, gem=ruby),
        bow=dict(style="ribbon", size=161, color="#413847", trim=ink, z=13, length=54),
        brooch=dict(style="ruby", color=ruby, trim=gold, size=153, z=23, depth=0),
        ears=dict(
            style="tuft",
            size=128,
            spread=106,
            y=-10,
            angle=30,
            color="#292638",
            inner="#856890",
            fur="#ebe5ff",
        ),
        pin=dict(style="pendant", color=gold, trim="#ffe197", z=17, x=8, size=108),
        socks=dict(
            style="high",
            bands="right",
            color="#241e2e",
            trim="#17141f",
            contrast="#f9edf5",
            stripe=21,
            length=33,
            bandCount=8,
            fastener="ring",
            metal=gold,
        ),
        shoes=dict(style="platform", color="#191725", sole="#15141b", trim=gold, gem="#193997", thickness=33),
    )
    return dict(id="nocturne", label="月夜咏叹", swatches=[ink, lilac, gold], config=clothes)


def profile(cfg, position, angle):
    """Shape sections in height order. Eight periodic offsets sculpt each contour."""
    rows = cfg.get("sections", [])
    if not rows:
        return None
    keys = [s["at"] for s in rows]
    values = [[s["width"], s["depth"], s["x"], s["y"], *s["radii"]] for s in rows]
    at = np.clip(np.asarray(position) * 100, 0.0, 100.0)
    if at.ndim == 0:
        values = PchipInterpolator(keys, values)(at)
        width, depth, x, y = values[:4]
        radii = values[4:]
        offset = CubicSpline(np.linspace(0.0, 2 * np.pi, 9), np.r_[radii, radii[0]], bc_type="periodic")(
            angle
        )
    else:
        # Smoothly interpolate each angular sample along the same longitudinal seam.
        values = np.asarray(values)
        width, depth, x, y = PchipInterpolator(keys, values[:, :4])(at).T
        radii = values[:, 4:]
        radial = CubicSpline(
            np.linspace(0.0, 2 * np.pi, 9), np.c_[radii, radii[:, 0]], axis=1, bc_type="periodic"
        )(angle)
        # Paired column evaluation avoids an N × N interpolation matrix.
        curve = PchipInterpolator(keys, radial)
        i = np.clip(np.searchsorted(keys, at) - 1, 0, len(rows) - 2)
        a, b, c, d = curve.c[:, i, np.arange(len(i))]
        u = at - np.asarray(keys)[i]
        offset = ((a * u + b) * u + c) * u + d
    return width * 0.01, depth * 0.01, x, y, offset


def reshape(row, cfg, t, angle, *, axes=(0, 1), center=(0.0, 0.0), limit=0.0):
    values = profile(cfg, t, angle)
    if values is None:
        return row
    width, depth, x, y, offset = values
    a, b = axes
    uv = row[:, axes] - center
    radial = uv / np.maximum(1.0, np.linalg.norm(uv, axis=1, keepdims=True))
    target = uv.copy()
    target[:, 0] = target[:, 0] * width + x
    target[:, 1] = target[:, 1] * depth + y
    target += radial * offset[:, None]
    # Retain a safe inner contour when a user narrows or moves a section.
    overlap = np.sum((uv - target) * radial, axis=1) - limit
    target += np.maximum(0.0, overlap)[:, None] * radial
    result = row.copy()
    result[:, [a, b]] = target + center
    return result
