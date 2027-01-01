"""Select editable portrait regions for fitting and fusion."""

import numpy as np
from scipy.sparse.csgraph import dijkstra

from .deform import pinned
from .selectors import ids


def mask(p, r, state):
    weight = np.ones(len(p.v))
    if "vertices" in r:
        weight[:] = 0
        weight[ids(r, len(p.v))] = 1
    fixed = pinned(p, r, state)
    if fixed:
        weight[list(fixed)] = 0
    if not weight.all() and r.get("feather_mm", 0) > 0:
        d = dijkstra(p.graph, directed=False, indices=np.flatnonzero(weight == 0), min_only=True)
        t = np.clip(d / r["feather_mm"], 0, 1)
        weight *= t * t * (3 - 2 * t)
    return weight
