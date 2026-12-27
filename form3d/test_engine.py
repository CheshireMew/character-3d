"""Pure engine checks. No Blender, display, network or user files."""
import unittest

from .session import Session


def sheet(name, x, depth, width=1, locked=False):
    return dict(kind="mesh", id=name, locked=locked,
                vertices=[[x-width, depth, -width], [x+width, depth, -width],
                          [x+width, depth, width], [x-width, depth, width]],
                triangles=[[0, 1, 2], [2, 3, 0]])


def fit(name):
    return dict(op="conform", part=name, against="face", gap_mm=0.2, limit_mm=2)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.__exit__, None, None, None)
        self.query(op="create", sources=[sheet("face", 0, 0, 6), sheet("a", -2, 1),
                                        sheet("b", 2, 0.3), sheet("fixed", 3, 4, locked=True)])

    def query(self, **request):
        return self.session.execute(request)

    def reject(self, code, **request):
        reply = self.session.call(request)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], code)

    def test_drafts_and_recovery(self):
        first = self.query(op="propose", base=0, edits=[fit("a")])
        self.assertEqual(first["head"], 0)
        self.assertAlmostEqual(first["edits"][0]["after"]["min_mm"], .2)
        self.assertEqual(first["edits"][0]["axis_peak_mm"][::2], [0, 0])
        self.query(op="propose", base=0, edits=[fit("b")])
        merged = self.query(op="merge", left=1, right=2)
        self.query(op="apply", rev=merged["rev"], if_rev=0)
        self.reject("stale", op="apply", rev=2, if_rev=0)
        # Loading from stored patches must not need the source or a cached draft.
        self.session.project.cache.clear()
        self.assertEqual(self.query(op="measure", part="a", against="face")["behind"], 0)
        self.assertEqual(self.query(op="measure", part="b", against="face")["behind"], 0)
        undo = self.query(op="restore", rev=0, if_rev=3)
        self.assertEqual(self.query(op="diff", base=0, rev=undo["head"])["changes"], [])
        self.assertEqual(self.query(op="history")["commits"], [0, 3, 4])

    def test_failure_is_atomic(self):
        self.reject("locked", op="propose", base=0, edits=[fit("a"), fit("fixed")])
        self.reject("limit", op="propose", base=0, edits=[dict(fit("a"), limit_mm=.1)])
        self.reject("miss", op="measure", part="face", against="a")
        self.reject("invalid", op="propose", base=0, edits=[dict(fit("a"), typo=.2)])
        self.assertEqual(len(self.query(op="history")["versions"]), 1)

    def test_merge_conflict_and_contact_dependency(self):
        self.query(op="propose", base=0, edits=[fit("a")])
        self.query(op="propose", base=0, edits=[dict(fit("a"), gap_mm=.4)])
        self.reject("conflict", op="merge", left=1, right=2)
        change_face = dict(op="brush", part="face", vertex=0, radius_mm=25,
                           delta_mm=[0, -.1, 0], limit_mm=.2)
        self.query(op="propose", base=0, edits=[change_face])
        self.reject("conflict", op="merge", left=1, right=3)
        self.reject("gap", op="propose", base=0, edits=[fit("a"), change_face])

    def test_pixel_identifies_occlusion_and_edit(self):
        q = dict(op="probe", pixel=[30, 49], camera=dict(size=[100, 100], width_mm=10,
                                                      center_mm=[0, 0, 0]))
        self.assertEqual(self.query(**q)["first"]["part"], "face")
        self.query(op="propose", base=0, edits=[fit("a")])
        hits = self.query(**q, rev=1)["layers"]
        self.assertEqual([h["part"] for h in hits], ["a", "face"])
        self.assertAlmostEqual(sum(hits[0]["barycentric"]), 1)
        self.assertAlmostEqual(hits[0]["point_mm"][0], -1.95, places=5)


if __name__ == "__main__":
    unittest.main()
