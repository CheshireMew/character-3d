"""Shared measurements and acceptance rules for hair volume and strand revisions."""

import numpy as np

from ..validation import require
from .geometry import length


def section_area(parts):
    """Sum actual polygon areas, including nonelliptical perimeter heights."""
    total = 0.
    for p in parts.values():
        ring = p.v[:-2].reshape(-1,p.origin["sides"],3)
        v = ring-ring[:,:1]
        total += .5*length(np.cross(v,np.roll(v,-1,axis=1)).sum(1)).sum()
    return float(total)


def section_metrics(fitter, before, after):
    """Measure the same material stations, preserving tip and per-lock boundaries."""
    from ..hair_check import turns

    def centers(layer):
        return fitter.p + np.einsum("ij,ijk->ik", layer[:, :2], fitter.frame)

    def area(layer):
        widths = fitter.rest + layer[:, 2:]
        return (widths[:, :2].sum(1) * widths[:, 2]).sum()

    a, b = centers(before), centers(after)
    bend = np.concatenate([turns(b[sl]) - turns(a[sl]) for sl in fitter.ranges])
    return length(b - a), bend, round(float(area(after) / area(before)), 6)


def check_volume(candidate, baseline, *, coverage, volume, bend=None):
    """Contour fitting checks coverage and mass. Other fits also constrain bends."""
    keys = ("missed_rays", "newly_bare_rays", "crown_gap_mm2", "new_crown_gap_mm2")
    require(all(candidate[k] <= baseline[k] for k in keys), coverage, "coverage", candidate=candidate)
    require(abs(candidate["volume_ratio"] - 1) <= max(.01, abs(baseline["volume_ratio"] - 1)),
            volume, "volume", candidate=candidate)
    if bend is not None:
        require(candidate["added_turns_over_3"] <= baseline["added_turns_over_3"]
                and candidate["max_added_turn_deg"] <= max(3., baseline["max_added_turn_deg"]),
                bend, "bend", candidate=candidate)
