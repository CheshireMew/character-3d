"""Coordinates shared by rendering, authoring, and playback."""
import numpy as np


def world(v):
    """Form3D xyz -> Y-up glTF xyz, without changing the unit."""
    return np.asarray(v)[..., [0, 2, 1]] * [1, 1, -1]


def millimeters(xyz):
    """glTF metres to Form3D Z-up millimetres."""
    return np.asarray(xyz)[..., [0, 2, 1]] * [1000, -1000, 1000]


def from_world(xyz):
    """glTF Y-up positions or directions to Form3D axes in the original unit."""
    return np.asarray(xyz)[..., [0, 2, 1]] * [1, -1, 1]


def meters(v):
    """Form3D Z-up millimetres to glTF Y-up metres."""
    return np.asarray(v)[..., [0, 2, 1]] * [0.001, 0.001, -0.001]
