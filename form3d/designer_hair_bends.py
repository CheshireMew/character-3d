"""Offsets for turning and releasing hair cross sections along their guides."""

import numpy as np

from .hair.geometry import length, smoother, unit


def release_profile(path, amount, rank, *, clearance=np.inf):
    """Offset a lateral child along a single arch. Both ends stay attached.

    Measure arc length in the side plane so the movement cannot feed back
    into the sampling parameter. The short upper return peaks earlier.
    """
    s = np.r_[0.0, np.cumsum(length(np.diff(path[:, 1:], axis=0)))]
    span = max(s[-1], 1e-6)
    u = np.clip((s / span - 0.14) / 0.86, 0, 1)
    power = 2.6 if rank == 0 else 3.3
    peak = power / (power + 2)
    bow = (u / peak) ** power * ((1 - u) / (1 - peak)) ** 2
    # Bound the peak by span so a short child cannot develop a second elbow.
    return amount * min(0.08 * span, 10 - 2 * min(rank, 1), clearance) * bow


def turn_sections(points, path, lift, side, rank):
    """Roll both skins together about their own local tangent.

    A side-facing ribbon would project to just its thickness in front.
    Roll the broad edge into view only after leaving the fork. The anchored
    first ring and the tapered pole have no roll or translation.
    """
    axis = unit(np.gradient(path, axis=0))[:-1, None, None, :]
    radial = points - path[:-1, None, None, :]
    return turn_offset(radial, axis, lift[:-1, None, None], side, rank)


def turn_offset(radial, axis, lift, side, rank):
    """Roll about the precomputed guide and translate the complete section."""
    angle = (
        side
        * (0.65 if rank == 0 else 0.96)
        * smoother(lift / (13 if rank == 0 else 11))
    )[..., None]
    cross = np.cross(axis, radial)
    change = np.sin(angle) * cross + (1 - np.cos(angle)) * np.cross(axis, cross)
    change[..., 0] += side * lift
    return change


def tip_roll(path, amount, span, height, retreat, mode="free"):
    """A rounded underside, measured along the three-dimensional guide.

    Ease into the bend before the last few rings and carry both skins.
    Pull back along the actual horizontal tangent, independent of view.
    """
    remaining = np.r_[length(np.diff(path, axis=0))[::-1].cumsum()[::-1], 0.]
    span = min(span, .77*remaining[0])
    if span < 9:
        return np.zeros_like(path)
    u = np.maximum(0, 1-remaining/span)
    start = np.argmin(abs(remaining-.55*span))
    direction = path[start,:2]-path[-1,:2]
    direction /= max(1, np.linalg.norm(direction))
    arch = 6.75*u*u*(1-u)
    move = np.zeros_like(path)
    move[:, :2] = direction * (retreat*smoother(u))[:,None]
    move[:, 2] = height*u**3 - min(.105*span, 4.5)*arch
    if mode == "seated":
        # When the point is already nestled under a neighbour, deepen the
        # belly without pulling the pole through the layer above it.
        move[:, :2] = direction * (retreat*arch)[:,None]
        move[:, 2] = -min(.18*span, 7.)*arch
    elif mode == "outer":
        move[:, 0] += np.sign(path[-1,0])*min(.28*span, 10.)*smoother(u)
    elif mode == "under":
        # A turn drawn in the rear plane can project to a vertical tooth
        # in profile. Carry the narrow end forward around the neckline.
        move[:,0] = 0.
        move[:,1] = -retreat*u*u
        move[:,2] = height*u**3 - 1.5*arch
    return move * amount
