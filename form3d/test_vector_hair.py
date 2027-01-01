"""A direction marker must not create a new parting line."""

import unittest

import cv2
import numpy as np

from .vector_hair import trace
from .vector_sheet import svg


class DrawingTests(unittest.TestCase):
    def test_shared_region_and_real_ink_divider(self):
        image = np.full((160, 160, 3), 255, dtype=np.uint8)
        cv2.rectangle(image, (14, 12), (146, 148), (236, 221, 251), -1)
        cv2.rectangle(image, (14, 12), (146, 148), (18, 7, 35), 3)
        view = {"id": "T", "name": "test", "locks": {}}
        for key, x in (("a", 49), ("b", 111)):
            cv2.arrowedLine(image, (x, 30), (x, 130), (242, 12, 12), 3, tipLength=0.12)
            view["locks"][key] = {"name": key, "visible": [[[x, 30], [x, 130]]]}
        first = trace(image, view)
        self.assertEqual(len(first["regions"]), 1)
        self.assertEqual(first["regions"][0]["guides"], ["a", "b"])
        self.assertTrue(first["arrows"][0]["paths"])
        self.assertTrue(first["strokes"])
        self.assertNotIn("<image", svg([160, 160], first))

        cv2.line(image, (80, 12), (80, 148), (18, 7, 35), 3)
        split = trace(image, view)
        self.assertEqual(len(split["regions"]), 2)
        regions = {g["region"] for g in split["guides"].values()}
        self.assertEqual(regions, {r["id"] for r in split["regions"]})
        self.assertTrue(any({e["left"], e["right"]} == regions for e in split["graph"]["edges"]))

        # The geometry remains available even without a HairLab review.
        standalone = trace(image, {"id": "T", "name": "test"})
        self.assertEqual(svg([160, 160], split), svg([160, 160], standalone))
