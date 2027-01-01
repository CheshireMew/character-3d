"""Measure and sample drawn hair paths and their masks."""

import cv2
import numpy as np

from .correspondence import sample_path


def flatten(d, step=3.0):
    """Sample the M/C/Z subset written by Form3D, in image coordinates."""
    for s in d.split("M")[1:]:
        pts = np.fromstring(s.rstrip("Z").replace("C", " "), sep=" ").reshape(-1, 2)
        arcs = pts[np.arange(0, len(pts) - 1, 3)[:, None] + np.arange(4)]
        steps = np.maximum(2, (np.linalg.norm(np.diff(arcs, axis=1), axis=2).sum(1) / step).astype(int) + 1)
        which = np.repeat(np.arange(len(steps)), steps)
        t = (np.arange(len(which)) - np.repeat(steps.cumsum() - steps, steps)) / steps[which]
        w = np.column_stack([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3])
        yield np.vstack([np.einsum("ij,ijk->ik", w, arcs[which]), pts[-1]])


def sample(img, pts):
    x, y = np.moveaxis(pts.astype(int), -1, 0)
    return img[y.clip(0, img.shape[0] - 1), x.clip(0, img.shape[1] - 1)]


def mask_paths(img, paths, value):
    polys = [np.round((p - 0.5) * 16).astype(np.int32) for d in paths for p in flatten(d, 1.6)]
    if polys:
        cv2.fillPoly(img, polys, value, shift=4)


def length(pts):
    return np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()


def resample(pts, step=3):
    return sample_path(pts, max(3, int(length(pts) / step) + 1))


def directions(pts):
    v = np.gradient(pts, axis=0)
    return v / np.maximum(1e-7, np.linalg.norm(v, axis=1, keepdims=True))
