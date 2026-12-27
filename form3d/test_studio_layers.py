"""Layer-order diagnostics need no installed actor, GPU or render."""
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from .geometry import Part
from .studio import layers


def panel(name, left, right):
    return Part(name, np.array([[-1, -1, left], [1, -1, right], [1, 1, right], [-1, 1, left]]),
                np.array([[0, 1, 2], [0, 2, 3]]))


class PlaybackLayers(unittest.TestCase):
    def setUp(self):
        self.base = panel("base", 2, 2)

    def test_one_inverted_region_survives_a_correct_center(self):
        result = layers.sample(panel("trim", 1.9, 2.2), self.base)
        self.assertEqual(result["samples"][0]["gap_mm"], .05)
        self.assertEqual(result["samples"][1]["order"], "reversed")
        self.assertEqual(result["order"], "reversed")

    def test_missing_and_coincident_are_not_clearance(self):
        result = layers.sample(panel("trim", 2, 2), self.base, [[0, 0], [4, 4]])
        self.assertEqual(result["order"], "inconclusive")
        self.assertEqual([s["order"] for s in result["samples"]], ["coincident", "unmeasured"])
        self.assertIsNone(result["samples"][1]["gap_mm"])

    def test_first_hit_of_each_surface(self):
        # The first triangle in the buffer lies behind the base.
        lower = panel("back", 1., 1.)
        upper = panel("front", 2.25, 2.25)
        shell = Part("shell", np.vstack([lower.v, upper.v]), np.vstack([lower.f, upper.f + 4]))
        result = layers.sample(shell, self.base, [[.25, .5]])
        self.assertEqual(result["order"], "ordered")
        self.assertEqual(result["samples"][0]["gap_mm"], .25)

    def test_no_guess_when_archive_mapping_is_absent(self):
        with (patch.object(layers, "_surface", return_value=(self.base, None)),
              patch.object(layers.reg, "directory", return_value=Path("archive")),
              patch.object(layers.reg, "bootstrap", return_value={"mapping": "missing.npz"}),
              patch.object(Path, "exists", return_value=False),
              patch.object(Path, "is_file", return_value=False)):
            with self.assertRaisesRegex(ValueError, "缺少旧版胸针绑定表"):
                layers._legacy_brooch(None, {"character": "nyxie"}, ("NX_Slit", "NX_Ruby"))
