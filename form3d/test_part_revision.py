"""Local garment changes must not override a different decision or a neighbouring part."""
import unittest
import numpy as np

from .clay_compare import raw_parts
from .session import Session
from .test_character import mark
from .test_engine import sheet
from .test_refinement import pair, reshape
from .test_studio_compare import model


def brush(part, vertex=1):
    return dict(op="brush", part=part, vertex=vertex, delta_mm=[0, -.12, 0], radius_mm=.5, limit_mm=1)


class PartRevisionTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.db = self.s.project
        self.addCleanup(self.s.__exit__, None, None, None)

    def ask(self, op, **q):
        return self.s.execute(dict(op=op, **q))

    def test_retired_reference_stays_out_and_study_never_fits(self):
        self.ask("create", sources=[sheet("jaw", 0, 0)], design=dict(
            references=dict(turn=mark(), draft=mark(usage="display"), old=mark(45))))
        decision = dict(back=dict(use="turn", study=["draft"], retired=["old"]))
        request = dict(op="propose", base=0, design=dict(reference_choices=decision))
        self.assertEqual(self.s.call(request)["error"]["reference"], "old")
        request["design"]["references"] = {"old": None}
        self.assertEqual(self.s.execute(request)["rev"], 1)
        for key in ("draft", "old"):
            fail = self.s.call(dict(op="propose", base=1, design=dict(references={key: mark()})))
            self.assertEqual(fail["error"]["code"], "reference")
        self.assertIn("old", self.db.design(0)["references"])
        self.assertNotIn("old", self.db.design(1)["references"])

    def test_propagated_edits_and_materials_fail_before_saving(self):
        self.ask("create", sources=pair())
        upper, lower = "lace.upper", "lace.lower"
        move = reshape(upper, phase_deg=4)
        for request in (dict(op="propose", base=0), dict(op="build", if_rev=0)):
            fail = self.s.call(dict(request, editable=[upper], edits=[move]))
            self.assertEqual(fail["error"]["code"], "protected")
            self.assertIn(lower, fail["error"]["parts"])
        fail = self.s.call(dict(op="propose", base=0, protect=[lower],
                                design=dict(materials={lower: dict(roughness=.1)})))
        self.assertEqual(fail["error"]["parts"][lower], ["material"])
        self.assertEqual(len(self.db.history()["versions"]), 1)
        self.assertEqual(self.ask("propose", base=0, editable=[upper],
                                  edits=[reshape(upper, curl_deg=30)])["parts"], [upper])
        self.assertFalse(self.s.call(dict(op="apply", rev=1, if_rev=0, protect=[upper]))["ok"])
        self.assertEqual(self.db.head, 0)
        self.assertEqual(self.ask("propose", base=0, edits=[move])["rev"], 2)

    def test_combined_mesh_pins_shared_vertices(self):
        role = dict(parts=[dict(part="trim", faces=[[0, 1]])])
        self.ask("create", sources=[sheet("trim", 0, 0)], design=dict(roles={"small": role}))
        q = dict(op="propose", base=0, editable=["small"])
        for vertex in (0, 3):
            fail = self.s.call(dict(q, edits=[brush("trim", vertex)]))
            self.assertEqual(fail["error"]["parts"], {"trim": ["position"]})
        self.assertEqual(self.s.execute(dict(q, edits=[brush("trim")]))["rev"], 1)

    def test_mirror_subset_keeps_skin_uv_and_flips_winding(self):
        src = dict(sheet("both", 4, 0), paint=dict(uv=[[0,0],[0,1],[1,1],[1,0]]), bind="wrist")
        self.ask("create", sources=[src, sheet("gauze", 0, 5)],
                 rig=[dict(name="wrist", head_mm=[0,0,0])],
                 design=dict(roles=dict(small=dict(parts=[dict(part="both", faces=[[0,1]])])),
                             materials=dict(both=dict(roughness=.8))))
        q = dict(op="mirror_trim", source="small", id="extra", center_mm=[0,0,1.5], axis=[0,0,1], base=0)
        self.assertFalse(self.s.call(dict(q, axis=[0,0,-1]))["ok"])
        self.assertEqual(self.s.execute(dict(q, flare_deg=30))["parts"], ["extra"])
        self.db.cache.clear()
        scene = self.db.scene(1)
        new, src = scene["extra"], scene["both"]
        np.testing.assert_array_equal(new.f, [[2, 1, 0]])
        # The width of the centre band must not push the copied root outwards.
        np.testing.assert_allclose(new.v[2], [5, 0, 2])
        np.testing.assert_allclose(new.v[0], [4, 0, 2+np.sqrt(3)])
        np.testing.assert_array_equal(new.art, src.art[:3])
        np.testing.assert_array_equal(new.skin, src.skin[:3])
        self.assertEqual(self.db.design(1)["materials"]["extra"], {"roughness": .8})
        self.assertEqual(self.ask("diff", base=0, rev=1)["channels"], {"extra": ["added"]})
        self.assertEqual(self.db.head, 0)

    def test_mixed_restoration_distinguishes_both_baselines(self):
        self.ask("create", sources=[sheet(name, x, 0) for x, name in enumerate(("bow", "chain", "sleeve"))])
        self.ask("propose", base=0, edits=[brush("bow"), brush("chain")],
                 design=dict(materials=dict(bow=dict(roughness=.8))))
        pick = dict(part="bow", rev=0, whole=True)
        invalid = self.s.call(dict(op="compose", base=1, picks=[pick, dict(part="bow", rev=1, geometry=True)]))
        self.assertEqual(invalid["error"]["code"], "conflict")
        self.ask("compose", base=1, picks=[pick], protect=["chain"])
        self.db.cache.clear()
        out = self.ask("diff", base=0, previous=1, rev=2)["by_part"]
        self.assertEqual(out["bow"]["state"], "matches_base")
        self.assertEqual(set(out["bow"]["versus_previous"]), {"position", "material"})
        self.assertEqual(out["chain"]["state"], "matches_previous")
        self.assertEqual(out["sleeve"]["state"], "unchanged")
        self.assertEqual(self.db.head, 0)

    def test_raw_scene_uses_active_nodes_without_mesh_names(self):
        raw = model()
        raw.d["meshes"][0].pop("name")
        raw.d["nodes"].append(dict(children=[0], translation=[1, 2, 3], scale=[-1, 1, 1]))
        raw.d["scenes"] = [dict(nodes=[4])]
        parts = raw_parts(raw, np.eye(4))
        self.assertEqual(list(parts), ["node0.0"])
        p = parts["node0.0"]
        np.testing.assert_array_equal(p.v[0], [1000, -3000, 2000])
        np.testing.assert_array_equal(p.f, [[2,1,0]])
