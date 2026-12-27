import unittest

import cv2
import numpy as np

from .hair_tree import analyse
from .vector_hair import trace


def example(divider=False, crossed=False):
    image = np.full((190, 150, 3), 255, np.uint8)
    cv2.rectangle(image, (25, 10), (125, 175), (236, 221, 251), -1)
    if divider:
        cv2.line(image, (75, 58), (75, 175), (15, 7, 33), 3)
    cv2.rectangle(image, (25, 10), (125, 175), (15, 7, 33), 3)
    strokes = {"trunk": [[65, 25], [65, 160]], "side": [[85, 71], [85, 156]]}
    guides = {
        k: {"visible": [run], "group": "test", "root": k == "trunk", "end": "发梢"}
        for k, run in strokes.items()
    }
    contacts = [{"pair": ["trunk", "side"], "over": "side", "under": "trunk"}] if crossed else []
    view = trace(image, {"id": "X", "name": "test", "locks": guides, "contacts": contacts})
    observations = {
        k: {
            "view": "X",
            "track": k,
            "region": view["guides"][k]["region"],
            "pieces": [{"kind": "visible", "d": f"M{x} {y}C{x} {y + 10} {u} {v - 10} {u} {v}"}],
        }
        for k, ((x, y), (u, v)) in strokes.items()
    }
    tracks = [{"id": k, "grade": "single", "members": [k]} for k in strokes]
    links = {
        "format": "form3d.hair-correspondence.1",
        "size": [150, 190],
        "tracks": tracks,
        "observations": observations,
    }
    doc, _ = analyse({"size": [150, 190], "views": [view]}, links)
    return doc["views"][0]


class TreeTests(unittest.TestCase):
    def test_same_guides_different_ink_and_occlusion(self):
        plain = example()
        self.assertEqual(plain["owner"]["side"], plain["owner"]["trunk"])
        fork = example(divider=True)
        self.assertEqual(fork["locks"]["side"]["parent"], "trunk")
        self.assertEqual(fork["locks"]["trunk"]["children"], ["side"])
        rear = example(divider=True, crossed=True)
        self.assertEqual(len(rear["locks"]), 2)
        self.assertFalse(rear["relations"])
