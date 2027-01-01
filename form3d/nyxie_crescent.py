"""Nyxie's crescent pin, kept as a separate piece in the static portrait."""

import igl
import numpy as np
from igl.copyleft import cgal

from .hair_solid import SIDES, X, Y, close, normals, topology
from .reconstruction_view import Mesh
from .strand_cards import unit


def moon(hair, center):
    up = np.array([0.0, 0.0, 1.0])
    out = unit(np.array([0.64, -0.768, 0.0]))
    mount = unit(np.array([0.845, -0.535, 0.0]))
    right = np.cross(up, out)
    gold = np.array([1.0, 0.831, 0.501])
    ivory = np.array([1.0, 0.937, 0.743])
    cloud = []
    triangles = []
    colors = []

    def add(v, f, c):
        if (
            np.sum(
                np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
                * (v[f[:, 0]] - v.mean(0))
            )
            < 0
        ):
            f = f[:, ::-1]
        triangles.append(f + sum(len(x) for x in cloud))
        cloud.append(v)
        colors.append(np.broadcast_to(c, v.shape))

    t = np.linspace(0, 1, 63)
    phi = np.deg2rad(63.0 + 253 * t)
    ray = np.cos(phi[:, None]) * right + np.sin(phi[:, None]) * up
    w = 4.95 * np.sin(np.pi * t) ** 0.84
    radius = 17.3 - w[:, None] + X * w[:, None]
    pin = up * 28.0
    points = (
        pin
        + ray[:, None, :] * radius[:, :, None]
        + out * Y[None, :, None] * (0.56 * w[:, None, None])
    )
    add(close(points), topology(len(points), SIDES), gold)
    base = -4.65 * right

    def star(z, r, count, tall):
        ang = np.pi * 0.5 + np.arange(2 * count) * np.pi / count
        spikes = (np.cos(ang[:, None]) * right + tall * np.sin(ang[:, None]) * up) * r
        spikes[1::2] *= 0.42
        h = np.arange(count * 2)
        add(
            base + up * z + np.vstack((spikes, out * 2.7, -out * 1.9)),
            np.vstack(
                (
                    np.c_[h, np.roll(h, -1), h * 0 + 2 * count],
                    np.c_[np.roll(h, -1), h, h * 0 + 2 * count + 1],
                )
            ),
            ivory,
        )

    star(-8.0, 7.0, 5, 1.06)
    star(-35.0, 7.0, 5, 1.06)
    star(-55.0, 4.8, 4, 1.96)
    # Beads and chain, in a vertical plane at the right temple.
    phi = np.linspace(0.0, np.pi, 9)[:, None, None]
    for z in [8, 4, 0, -16, -20, -24, -27, -43]:
        points = (
            base
            + up * (z + 1.42 * np.cos(phi))
            + 1.42 * (right * X[None, :, None] + out * Y[None, :, None]) * np.sin(phi)
        )
        add(close(points), topology(len(points), SIDES), gold)
    tube = np.tile(base, (4, SIDES, 1))
    tube += np.array([12.0, 11.4, -56.0, -56.6])[:, None, None] * up
    tube[1:3] += 0.44 * (X[None, :, None] * right + Y[None, :, None] * out)
    add(close(tube), topology(4, SIDES), gold)
    v = np.vstack(cloud)
    f = np.vstack(triangles)
    mesh = np.vstack([m.v for m in hair])
    inds = np.vstack(
        [m.f + i for m, i in zip(hair, np.cumsum([0] + [len(m.v) for m in hair[:-1]]))]
    )
    tree = igl.AABB()
    tree.init(mesh, inds)
    v[:, 1] += np.maximum(0, 11 - v[:, 2]) * 0.55
    v += center
    hit, d, _ = tree.intersect_ray_first(
        mesh, inds, v + mount * 300, np.tile(-mount, (len(v), 1))
    )
    offset = np.where(hit >= 0, 300.58 - d, 0)
    # The chain hangs clear of the cheek. Its upper clasp stays on the
    # lock even when a lower ribbon extends further from the head.
    pin_dist = np.max(offset[: len(cloud[0])])
    slope = np.maximum(0.0, (9.0 - (v[:, 2] - center[2])) / 65)
    rise = np.max(np.maximum(0.0, offset - pin_dist) / np.maximum(0.12, slope))
    v += mount * (pin_dist + slope[:, None] * rise)
    # Thin chain links can touch a hair edge between the sampled rays.
    # In that case translate the entire accessory rigidly along its mount.
    for _ in range(18):
        if not cgal.intersect_other(
            v, f, mesh, inds, detect_only=True, first_only=True
        )[0].size:
            break
        v += 0.5 * mount
    return Mesh(
        "Crescent", v, f, normals(v, f), np.zeros((len(v), 2)), np.vstack(colors), 5
    )
