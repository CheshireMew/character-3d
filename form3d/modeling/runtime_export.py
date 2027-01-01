"""Serialize vertex mapping for playback."""

from copy import deepcopy

import numpy as np

from ..validation import require


def embed(extras, design, mapping):
    for key, value in design.get("playback", {}).get("default", {}).items():
        output = deepcopy(value)
        if key == "contacts" and value:
            for layer in output["layers"]:
                for row in layer if isinstance(layer, list) else [layer]:
                    if isinstance(row, dict) and "pinned" in row and row["name"] in mapping:
                        orig = mapping[row["name"]]
                        row["pinned"] = np.flatnonzero(np.isin(orig, row["pinned"])).tolist()
                        require(row["pinned"], "交付网格丢失了固定点", "mapping", part=row["name"])
        extras["form3d" + key.capitalize()] = output
