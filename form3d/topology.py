"""Mesh identity checks shared by revisions, modelling and animation."""
import numpy as np


def same_topology(a, b):
    return a.v.shape == b.v.shape and (a.f is b.f or np.array_equal(a.f, b.f))
