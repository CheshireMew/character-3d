"""Check turn selection without a GLB, a browser or changes to a registry."""
from contextlib import ExitStack
from pathlib import Path
import unittest
from unittest.mock import patch

from .studio import turn as turns


def selection(character, version, *, root=None):
    version = version or "current"
    path = Path(__file__) if version == "old" else Path(turns.__file__)
    return dict(character="nyxie", version=version, files={"runtime": {"path": str(path)}})


def describe(item, style, root):
    width = 410 if item["version"] == "old" else 375
    return dict(version=item["version"], style=style, root=root,
                meshSpanMM=dict(Hair=[width, 300, 320], Face=[160, 250, 200]),
                controls=dict(viewShape=["chin"], viewColor=["iris"], glintProjection="view"))


class TurnSelection(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.select = stack.enter_context(patch.object(turns.reg, "selection", side_effect=selection))
        self.describe = stack.enter_context(patch.object(turns, "describe", side_effect=describe))
        self.invoke = stack.enter_context(patch("form3d.studio.process.invoke", return_value={}))

    def test_style_uses_one_actor_and_plan_writes_nothing(self):
        result = turns.turn(compare_style="hand-drawn")
        self.assertFalse(result["rendered"])
        left, right = result["plan"]["columns"]
        self.assertEqual(left["version"], right["version"])
        self.assertEqual((left["style"], right["style"]), ("standard", "hand-drawn"))
        self.assertEqual(left["controls"]["glintProjection"], "view")
        self.assertEqual(right["controls"]["glintProjection"], "hair")
        self.select.assert_called_once()
        self.describe.assert_called_once()
        self.invoke.assert_not_called()

    def test_portrait_controls_follow_the_selected_column(self):
        left, right = turns.turn(compare_style="anime-portrait")["plan"]["columns"]
        self.assertNotIn("viewHair", left["controls"])
        self.assertNotIn("eyes", left["controls"]["viewShape"])
        self.assertIn("eyes", right["controls"]["viewShape"])
        self.assertIn("jawShadow", right["controls"]["viewColor"])
        self.assertIn("temples", right["controls"]["viewHair"])
        _, held = turns.turn(style="anime-portrait", diagnose="face-color")["plan"]["columns"]
        self.assertEqual(held["controls"]["viewColor"], [])

    def test_cel_hair_preserves_the_illustration_pose(self):
        left, right = turns.turn(style="anime-illustration", compare_style="anime-cel-hair",
                                 face_study=True)["plan"]["columns"]
        self.assertEqual(left["controls"]["hairPaint"], "ink")
        self.assertEqual(right["controls"], {
            **left["controls"], "hairPaint": "cel+depth-lines", "glintProjection": "lock-mask"
        })
        self.invoke.assert_not_called()

    def test_partial_default_preserves_features_and_style_override(self):
        self.select.side_effect = lambda *a, **k: dict(selection(*a, **k), defaultStyle="anime-partial")
        left, right = turns.turn(compare_style="standard")["plan"]["columns"]
        self.assertEqual(left["style"], "anime-partial")
        self.assertEqual(left["controls"]["viewShape"], [])
        self.assertNotIn("iris", left["controls"]["viewColor"])
        self.assertIn("jawShadow", left["controls"]["viewColor"])
        self.assertEqual(right["controls"]["viewShape"], ["chin"])
        self.assertEqual(turns.turn(style="standard")["plan"]["columns"][0]["style"], "standard")
        with self.assertRaisesRegex(ValueError, "上色相同"):
            turns.turn(compare_style="anime-partial")

    def test_model_columns_keep_order_and_scope(self):
        home = Path(__file__).parent
        result = turns.turn(version="trial", version_home=str(home), against="old",
                            proportions=True, style="anime")
        left, right = result["plan"]["columns"]
        self.assertEqual((left["version"], right["version"]), ("old", "trial"))
        self.assertEqual((left["root"], right["root"]), (None, home))
        self.assertEqual(left["style"], right["style"])
        self.assertIsNone(self.select.call_args_list[-1].kwargs.get("root"))
        self.invoke.assert_not_called()

    def fit_default(self):
        self.select.side_effect = lambda *a, **k: dict(selection(*a, **k), defaultStyle="anime-cel-fit")
        self.describe.side_effect = lambda item, s, r: dict(describe(item,s,r), canRefine=item["version"]!="old")

    def test_explicit_baseline_keeps_the_full_body_candidate_and_its_white_border(self):
        self.fit_default()
        spec = turns.turn(against="old", left_style="standard", white_border="right", full_body=True)["plan"]
        self.assertEqual(spec["count"], 360)
        self.assertTrue(spec["fullBody"])
        self.assertIsNone(spec["orbitStartFrame"])
        a,b = spec["columns"]
        self.assertEqual((a["style"],a["whiteBorder"]),("standard",False))
        self.assertEqual((b["style"],b["whiteBorder"]),("anime-cel-fit",True))
        self.assertEqual(b["controls"]["fitLayers"],list(turns.FIT_LAYERS))
        shared = turns.turn(against="old")["plan"]
        self.assertIn("styleNotice",shared)
        self.assertEqual([c["style"] for c in shared["columns"]],["anime-cel-hair"]*2)

    def test_single_draw_overrides_leave_the_reference_untouched(self):
        self.fit_default()
        a,b = turns.turn(compare_style="anime-cel-fit", without_fit="follow,glint")["plan"]["columns"]
        self.assertEqual(a["withoutFit"],[])
        self.assertEqual(a["controls"]["turnResponse"],["tips","ears","hairChain"])
        self.assertEqual(b["controls"]["turnResponse"],[])
        self.assertEqual(b["controls"]["glintProjection"],"lock-mask")
        self.assertEqual(b["controls"]["originalSheer"],["Lining","Chiffon"])
        a,b = turns.turn(layers=["default","default"],white_border="right")["plan"]["columns"]
        self.assertEqual(a["controls"],b["controls"])
        self.assertEqual((a["whiteBorder"],b["whiteBorder"]),(False,True))
        for invalid in (dict(layers=["glb"],white_border="right"),dict(without_fit="glint,glint"),
                        dict(without_fit="face"),dict(style="standard",without_fit="cloth"),
                        dict(continuous=True),dict(full_body=True,face_study=True),
                        dict(left_style="standard"),dict(against="old",proportions=True,left_style="standard")):
            with self.subTest(**invalid), self.assertRaises(ValueError):
                turns.turn(**invalid)
        self.invoke.assert_not_called()

    def test_continuous_samples_pass_the_pose_clock_to_the_worker(self):
        spec = turns.turn(full_body=True, frames=[1,97,233,360],continuous=True)["plan"]
        self.assertTrue(spec["continuous"])
        self.assertIs(spec,self.invoke.call_args.kwargs["turn"])

    def test_same_asset_or_unchanged_spans_are_not_a_head_comparison(self):
        with self.assertRaisesRegex(ValueError, "同一播放文件"):
            turns.turn(version="trial", against="alias", proportions=True)
        self.describe.side_effect = lambda item, style, root: describe({"version":"same"}, style, root)
        with self.assertRaisesRegex(ValueError, "跨度未变"):
            turns.turn(version="trial", against="old", proportions=True)
        self.invoke.assert_not_called()

    def test_diagnosis_holds_only_one_view_input(self):
        left, right = turns.turn(diagnose="face-shape")["plan"]["columns"]
        self.assertEqual(left["controls"]["viewShape"], ["chin"])
        self.assertEqual(right["controls"]["viewShape"], [])
        self.assertEqual(right["controls"]["viewColor"], ["iris"])

    def test_original_views_share_one_pose_and_keep_studio_layers_separate(self):
        self.select.side_effect = lambda *a, **k: dict(selection(*a, **k), defaultStyle="anime-partial")
        spec = turns.turn(head_study=True, seconds=12, layers=["head-clay","base-color","glb","default"])["plan"]
        self.select.assert_called_once()
        self.describe.assert_called_once()
        self.invoke.assert_not_called()
        self.assertEqual(spec["size"], [1920, 576])
        self.assertEqual(spec["cameraStops"][10], dict(frame=601, yaw=360, elevation=-60))
        self.assertEqual(spec["orbitPose"], "neutral")
        head, base, glb, studio = spec["columns"]
        self.assertNotIn("Hair", head["controls"]["visible"])
        self.assertEqual(base["controls"]["surface"], "base-color")
        self.assertEqual(glb["pipeline"], "gltf")
        self.assertEqual(glb["controls"]["viewShape"], [])
        self.assertEqual(glb["controls"]["neckUV"], "file")
        self.assertEqual(studio["style"], "anime-partial")
        self.assertIn("jawShadow", studio["controls"]["viewColor"])
        self.assertNotIn("jawShadow", glb["controls"]["viewColor"])
        with self.assertRaises(ValueError):
            turns.turn(layers=["default", "anime-partial"])

    def test_head_model_comparison_uses_identical_source_pass(self):
        a, b = turns.turn(head_study=True, against="old", layers=["glb"])["plan"]["columns"]
        self.assertEqual((a["version"], b["version"]), ("old", "current"))
        self.assertEqual(a["controls"], b["controls"])
        self.assertEqual(a["pipeline"], "gltf")

    def test_diagnostics_separate_face_from_hair_and_keep_pin(self):
        for mode in ("face-shape", "hair-shape"):
            a, b = [x["controls"] for x in turns.turn(style="anime-cel-hair", diagnose=mode)["plan"]["columns"]]
            self.assertIn("brows", a["viewShape"])
            self.assertEqual(a["viewColor"], b["viewColor"])
            if mode == "face-shape":
                self.assertFalse(b["browProjection"])
                self.assertEqual(b["viewShape"], [])
                self.assertEqual(a["viewHair"], b["viewHair"])
            else:
                self.assertEqual(b["viewHair"], ["hairpin"])
                self.assertIn("hairResponse", a)
                self.assertNotIn("hairResponse", b)
                self.assertEqual(a["viewShape"], b["viewShape"])

    def test_render_needs_independent_review_for_the_second_model(self):
        with patch.object(turns.clearance, "require_motion", side_effect=ValueError("review")) as check:
            with self.assertRaisesRegex(ValueError, "review"):
                turns.turn(version="trial", against="old", frames=[1])
            self.assertEqual(check.call_args.args[0]["version"], "trial")
        self.invoke.assert_not_called()

    def test_rejects_ambiguous_or_ineffective_comparisons(self):
        for values in (dict(against="old", compare_style="anime"), dict(proportions=True),
                       dict(style="standard", compare_style="standard"), dict(compare_style="anime", diagnose="face-color"),
                       dict(style="hand-drawn", diagnose="hair-glint"), dict(version_home="."),
                       dict(layers=[]), dict(layers=["foo"]), dict(head_study=True, face_study=True),
                       dict(layers=["glb", "clay"], against="old"), dict(layers=["clay"], style="standard"),
                       dict(against="old", layers=["head-clay"], proportions=True),
                       dict(layers=["glb","default","clay"], size=[1280,720]),
                       dict(frames=[0]), dict(name="take", plan=True), dict(name="take", flip=True)):
            with self.subTest(**values), self.assertRaises(ValueError):
                turns.turn(**values)
        self.select.assert_not_called()
