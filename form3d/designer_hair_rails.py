"""Project, apply and measure a pair of fitted hair sheet boundaries."""

import numpy as np
from scipy.interpolate import CubicSpline

from .designer_hair import _smooth
from .validation import fields, require


def envelope(vertices, faces, z):
    """Intersect triangle edges with horizontal scan lines, including the far lip."""
    edges = faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    x, h = vertices[edges][:, :, [0, 2]].transpose(2, 0, 1)
    a, b = h.T
    out = np.full((len(z), 2), np.nan)
    for i, y in enumerate(z):
        hit = (a <= y) & (y < b) | (b <= y) & (y < a)
        if not hit.any():
            continue
        section = x[hit, 0] + (y - a[hit]) / (b[hit] - a[hit]) * (x[hit, 1] - x[hit, 0])
        out[i] = section.min(), section.max()
    return out


def validate(r):
    if r is None:
        return
    fields(r, "edges marks")
    for k, width, maximum in (("edges", 3, 16), ("marks", 4, 256)):
        a = r.get(k)
        require(
            isinstance(a, list)
            and 2 <= len(a) <= maximum
            and all(
                isinstance(v, list)
                and len(v) == width
                and all(type(x) in (float, int) and abs(x) < 1200 for x in v)
                for v in a
            ),
            "发束描线数据无效",
        )
    q = np.asarray(r["edges"])
    require(
        (np.diff(q[:, 0]) > 0.001).all()
        and abs(q[:, 1:]).max() <= 12
        and all(m[1] in (0, 1) for m in r["marks"]),
        "发束边线顺序或位移无效",
    )


def refine(web, row, lift):
    v = np.vstack(web.vertices)
    u, t = np.vstack(web.uv).T
    weight = np.sin(np.pi * t) ** 2
    if row["arch"]:
        # The lift starts at the part, well before maximum width. A broad
        # sinusoid here would merely inflate the middle of the forehead.
        rise = 1 - np.exp(-t / 0.038)
        v[:, 2] += row["arch"] * rise * (1 - _smooth(t, 0.075, 0.47))
    if row["underlap"]:
        side = u if row["underlap"] > 0 else 1 - u
        v[:, 0] += row["underlap"] * side**2 * weight
    if row["rails"]:
        z, left, right = np.asarray(row["rails"]["edges"]).T
        at = v[:, 2]
        delta = CubicSpline(z, np.c_[left, right], bc_type="natural")(
            np.clip(at, z[0], z[-1])
        )
        fade = _smooth(t, 0, 0.24) * (1 - _smooth(t, 0.77, 1))
        # Both sides move in the drawing plane. Interpolate across each
        # section in projected X, keeping the same width change on both lips.
        f = np.vstack(web.faces)
        span = envelope(v, f, z)
        good = np.isfinite(span).all(axis=1)
        if good.sum() >= 2:
            a, b = [np.interp(at, z[good], side[good]) for side in span.T]
            mix = np.clip((v[:, 0] - a) / np.maximum(2, b - a), 0, 1)
            width = np.maximum(b - a, 1)
            dl, dr = delta.T
            adjust = np.maximum(0, dl - dr - 0.55 * width) * 0.5
            dx = (1 - mix) * (dl - adjust) + mix * (dr + adjust)
            v[:, 0] += fade * row["fitStrength"] * 0.01 * dx
    # Camera depth is Y. Never change the front silhouette to fix a side arc.
    v[:, 1] -= row["profile"] * weight + row["tipDepth"] * _smooth(t, 0.53, 1)
    if row["frontLock"]:
        v[:, 1] -= lift * (0.02 + 0.98 * _smooth(t, 0, 0.24))
    web.vertices = [v]


def measure(v, f, rails):
    z, side, target, before = np.asarray(rails["marks"]).T
    levels, idx = np.unique(z, return_inverse=True)
    actual = envelope(v, f, levels)[idx, side.astype(int)]
    good = np.isfinite(actual)

    def mean(delta):
        return round(float(np.abs(delta[good]).mean()), 3) if good.any() else None

    return {
        "samples": int(good.sum()),
        "beforeMm": mean(before - target),
        "afterMm": mean(actual - target),
    }
