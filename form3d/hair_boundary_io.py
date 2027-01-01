"""Convert a boundary into vector paths and read or write boundary data."""

import json
from pathlib import Path

import numpy as np

from .vector_paths import drawpath, fmt


def edges(left_points, right_points, tol=0.38):
    left = drawpath(left_points, tol)
    right = drawpath(right_points, tol)
    pts = np.fromstring(right[1:].replace("C", " "), sep=" ").reshape(-1, 2)
    return left, right, left + "C" + fmt(pts[-2::-1].ravel()) + "Z"


def load_data(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
