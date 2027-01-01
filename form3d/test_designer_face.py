"""Face and body controls on immutable, in-memory scenes."""

from dataclasses import replace
import unittest

import numpy as np

from . import bases
from .designer_face import controls, deform, full_sources, presets, sick_source
from .geometry import Part, Problem
from .performance import skeleton
from .sources import build


class DesignerFaceTests(unittest.TestCase):
    def test_existing_adjustment_and_linked_clothes(self):
        def part(name, region):
            info = dict(kind="base", region=region, file="fixture", controls={"size": "Fit"},
                        adjustments=["size"], values={"size": .25})
            return Part(name, np.eye(3), np.array([[0, 1, 2], [1, 1, 1]]), origin=info,
                        morphs=np.ones((1, 3, 3)))

        scene = dict(torso=part("torso", "body"), top=part("top", "clothing"))
        slider, = controls(scene)
        self.assertEqual(slider["default"], 25)
        moved = deform(scene, {slider["id"]: 75, "hair.width": 120})
        for name, old in scene.items():
            np.testing.assert_allclose(moved[name].v, old.v + .5)
            self.assertEqual(old.origin["values"], {"size": .25})
            self.assertIs(deform(scene, {slider["id"]: 25})[name], old)
        self.assertFalse(controls(dict(scene, top=replace(scene["top"], locked=True))))
        with self.assertRaises(Problem):
            deform(scene, {slider["id"]: 101})

    def test_native_head_and_body(self):
        scene = build([dict(kind="head", id="head", center_mm=[0, 0, 1470]),
                       dict(kind="body", id="body")])
        edited = deform(scene, {"face.jawWidth": -60, "eyes.outerLift": 35,
                                "mouth.width": 48, "body.waist": -50})
        self.assertIs(edited["body_Left"], scene["body_Left"])
        self.assertTrue(np.any(edited["body"].v != scene["body"].v))
        self.assertIn("_shape", edited["head.lashes.L"].origin)
        self.assertIn("open", edited["head"].origin["_shapes"])
        mouth = edited["head.mouth"]
        for seam in mouth.origin["_shared"]:
            a, b = np.array(seam["pairs"]).T
            np.testing.assert_allclose(mouth.v[a], edited[seam["part"]].v[b])
        self.assertIs(deform(scene, {})["head"], scene["head"])

    def test_portrait_chin_keeps_neck_and_lip_seams(self):
        from .designer_hair import native_sources

        scene = build(native_sources()[:2])
        head = scene["head"]
        ring = head.origin["sides"]
        neck = head.origin["rings"]["neck"]
        self.assertIn("face.chinLength", {c["id"] for c in controls(scene)})
        self.assertGreater(head.v[5 * ring, 2] - head.v[9 * ring, 2], 8)
        # The matching section is just below the neck's short overlap.
        np.testing.assert_allclose(head.v[neck], scene["body"].v[8 * ring:9 * ring], atol=1.e-10)
        for sign in (-1, 1):
            v = deform(scene, {"face.chinLength": sign * 100})
            self.assertIs(v["head.mouth"], scene["head.mouth"])
            self.assertIs(v["head.lashes.L"], scene["head.lashes.L"])
            self.assertGreater(sign * (head.v[9 * ring, 2] - v["head"].v[9 * ring, 2]), 3)
            for side in (-1, 1):
                opts = {"face.chinLength": sign * 100, "face.chinDepth": sign * 100,
                        "face.width": side * 100, "face.jawWidth": side * 100,
                        "mouth.width": side * 100}
                result = deform(scene, opts)
                changed = result["head"]
                np.testing.assert_allclose(changed.v[neck], head.v[neck], atol=1.e-10)
                mouth = result["head.mouth"]
                a, b = np.asarray(mouth.origin["_shared"][0]["pairs"]).T
                for fraction in (0., 1.):
                    def opened(p):
                        return p.v + fraction * np.array(p.origin["_shapes"]["open"])
                    np.testing.assert_allclose(opened(mouth)[a], opened(changed)[b], atol=1.e-10)

    def test_full_proportions_keep_joints_head_frame_and_outfit_together(self):
        scene = build(full_sources())
        options = {c["id"]: c for c in controls(scene)}
        looks = presets(scene)
        self.assertEqual(len({p["id"] for p in looks}), 38)
        self.assertIn("nocturne", {p["id"] for p in looks})
        for look in looks:
            for key, v in look["values"].items():
                self.assertTrue(options[key]["min"] <= v <= options[key]["max"])
                self.assertIn(look["group"], ("character", options[key]["group"]))
        patch = dict(next(p["values"] for p in looks if p["id"] == "archer"))
        patch.update({"body.headSize": 60, "body.handSize": 32, "body.footSize": 47})
        result = deform(scene, patch)
        body, head = result["body"], result["head"]
        self.assertEqual(body.bounds[0, 2], scene["body"].bounds[0, 2])
        np.testing.assert_allclose(body.v[body.origin["rings"]["neck"]],
                                   head.v[head.origin["rings"]["neck"]], atol=1.e-5)
        for seam in body.origin["_shared"]:
            a, b = np.array(seam["pairs"]).T
            np.testing.assert_allclose(body.v[a], result[seam["part"]].v[b], atol=1.e-6)
        bones = {b["name"]: b["head_mm"] for b in skeleton(result)}
        np.testing.assert_allclose(bones["body_Left_wrist"], result["body_Left"].origin["wrist_mm"])
        self.assertGreater(bones["body_head"][2], 1352)
        self.assertNotIn("_designer_head", scene["head"].origin)
        frame = head.origin["_designer_head"]
        self.assertAlmostEqual(frame["scale"], 1.084)
        for key in ("hair.front", "hair.back", "scalp"):
            local = scene[key].v - scene["head"].origin["_anatomy"]["center_mm"]
            np.testing.assert_allclose(result[key].v, local * frame["scale"] + frame["origin"], atol=1.e-8)
        for name in ("top", "skirt", "socks"):
            self.assertGreater(result[name].bounds[1, 2], scene[name].bounds[1, 2])
            self.assertTrue(result[name].origin["_default_outfit"])
            self.assertIsNotNone(result[name].skin)
        locked = dict(scene, top=replace(scene["top"], locked=True))
        self.assertFalse(any(c["group"] == "body" for c in controls(locked)))

    @unittest.skipUnless((bases.LIBRARY / "sick.blend").exists(), "requires the local Sick assembly")
    def test_registered_template_closure(self):
        from scipy.sparse.csgraph import connected_components
        from scipy.spatial import cKDTree

        scene = build([sick_source()])
        face = scene["face"]
        index = list(face.origin["controls"]).index("blink")
        vowel = list(face.origin["controls"]).index("aa")
        looks = {look["id"]: look["values"] for look in presets(scene)}
        self.assertEqual(looks["eyesCat"]["eyes.starPupil"], 0)
        self.assertEqual(looks["eyesStar"]["eyes.catPupil"], 0)
        only_eyes = deform(scene, looks["eyesStar"])
        self.assertIs(only_eyes["hair.front"], scene["hair.front"])
        np.testing.assert_array_equal(only_eyes["face"].morphs[vowel], face.morphs[vowel])
        # Hidden socket walls used to invert the moving upper lid's normal.
        # Check both the rest pose and a simultaneous phoneme and blink.
        style = deform(scene, looks["nocturne"])["face"]
        rim, _ = style.eye_rim
        self.assertEqual(len(rim), 60)
        self.assertIsNone(replace(style, origin={**style.origin, "version": "other"}).eye_rim)
        for weight in (0., .5, 1.):
            posed = style.updated(style.v + weight * style.morphs[index] + .6 * style.morphs[vowel])
            self.assertTrue(np.all(posed.normals[rim, 1] < -.5))
        closed = face.v + face.morphs[index]
        _, island = connected_components(face.graph, directed=False)
        skin = np.flatnonzero(island == np.bincount(island).argmax())
        i, j = skin[np.array(list(cKDTree(closed[skin]).query_pairs(.4)))].T
        # Opposite eyelid points come together from well-separated open positions.
        contact = (np.linalg.norm(face.v[i] - face.v[j], axis=1) > 2) & (closed[i, 2] > 1130)
        self.assertTrue(contact.any())
        i, j = i[contact], j[contact]
        for end in ("min", "max"):
            result = deform(scene, {c["id"]: c[end] for c in controls(scene)})
            new = result["face"]
            self.assertIs(new.skin, face.skin)
            self.assertIn("_designer_head", new.origin)
            self.assertTrue(np.any(result["skirt"].v != scene["skirt"].v))
            target = new.v + new.morphs[index]
            self.assertLess(np.linalg.norm(target[i] - target[j], axis=1).max(), .65)
            scale = next(c[end] for c in controls(scene) if c["id"] == "body.scale") / 100
            self.assertGreater(np.linalg.norm(new.morphs[vowel], axis=1).max(), 5. * scale)
