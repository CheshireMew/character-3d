"""Guide editing and independent single-lock previews."""

from unittest import TestCase

import numpy as np
from scipy.spatial import cKDTree

from .designer_axis_loft import branch_layout
from .designer_axis_panels import make, obj, validate_flow
from .designer_axis_solid import build, section
from .designer_hair_axes import resolve
from .designer_mcp import run_tool
from .designer_web import Workspace
from .geometry import Part, Problem
from .session import Session


class HairAxesTests(TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.project.close)
        conn = self.session.project.connect(create=True)
        conn.executescript(
            "PRAGMA user_version=1; CREATE TABLE commits(seq INTEGER, rev INTEGER); INSERT INTO commits VALUES(0,7);"
        )
        self.axes = [
            {"id": "tip", "parent": "branch", "at": 0.6, "points": [[4, 2, -8]]},
            {
                "id": "branch",
                "parent": "main",
                "node": 1,
                "points": [[-4, 0, -9], [-12, 0, -16]],
            },
            {
                "id": "main",
                "mirror": True,
                "points": [[1, 1, 84], [3, 1, 55], [4, 1, 16]],
            },
        ]

    def run_axes(self, action, **args):
        return run_tool(self.session, "form3d_" + action + "_hair_axes", args)

    def test_rails_change_edges_and_crest_without_moving_the_tip(self):
        from .designer_axis_flow import Surface, FlowPanel

        surface = Surface({"root": [0, 65, 90], "drop": 100, "reach": 23})
        profile = [[0, 1, 1, 1, .5], [.5, .6, 1.2, .75, .3], [1, 1, 1, 1, .5]]
        base = {"width": 20, "thickness": 4}
        panel = FlowPanel(surface, "leaf", dict(base, rails=profile))
        a, b, depth, _ = panel.strip(np.array([.5, 1.]), 0, 1)
        np.testing.assert_allclose([a[0], b[0], depth[0]], [-6., 12., 3.])
        self.assertAlmostEqual(a[1], b[1])
        mesh = panel.net({"step": 5, "columns": 8})
        grid = mesh.skins[0]
        row = grid[len(grid)//2]
        thickness = np.linalg.norm(mesh.vertices[row[0]] - mesh.vertices[row[1]], axis=1)
        self.assertLess(thickness.argmax(), len(thickness)//2)
        diagonals = {tuple(sorted(pair)) for pair in mesh.quads[:, [0, 2]]}
        for skin in (0, 1):
            # Skin winding is opposite, but the triangulated diagonals
            # must pass through the same lateral and longitudinal corners.
            pair = grid[0, skin, 0], grid[1, skin, 1]
            self.assertIn(tuple(sorted(pair)), diagonals)
        for bad in ([profile[1], profile[2]], [*profile, profile[2]],
                    [profile[0], [1, 1, .9, .7, .01]]):
            with self.assertRaises(Problem):
                FlowPanel(surface, "leaf", dict(base, rails=bad))

    def test_contact_repair_preserves_projected_edges_and_thickness(self):
        from .designer_axis_flow import Surface, FlowPanel
        from .designer_layers import carry_sections

        panel = FlowPanel(Surface({"root": [0, 65, 90], "drop": 100, "reach": 23}),
                          "leaf", {"width": 28, "thickness": 4})
        mesh = panel.net({"step": 5, "columns": 4})
        rest = mesh.vertices.copy()
        ring = mesh.skins[0][7]
        mesh.vertices[ring[0, 1]] += panel.z * 6
        correction = carry_sections(mesh, rest, panel.z)
        self.assertAlmostEqual(correction, 6)
        np.testing.assert_allclose(mesh.vertices[ring], rest[ring] + 6 * panel.z)
        np.testing.assert_allclose(mesh.vertices @ panel.x, rest @ panel.x)
        np.testing.assert_allclose(mesh.vertices[:, 2], rest[:, 2])

    def test_coverage_distinguishes_holes_from_occlusion(self):
        from .designer_hair_review import coverage

        def plane(z, size):
            v = np.array([[-1., -1., 0], [1., -1., 0], [0., 1., 0]])
            return Part("plane", v * size + [0, 0, z], np.array([[0, 1, 2]]))

        head = {"scalp": plane(0, 1)}
        near, far = plane(1, 100), plane(-1, 100)
        self.assertEqual(coverage(near, {}, 30, 8)["status"], "unavailable")
        self.assertEqual(coverage(near, head, 30, 8)["escaped"], 0)
        leak = coverage(far, head, 30, 8)
        self.assertEqual(leak["escaped"], 240)
        self.assertEqual(leak["exposedSites"], 30)
        head["face"] = near
        self.assertEqual(coverage(far, head, 30, 8)["blockedByHead"], 240)

    def test_bob_exposed_guides_keep_the_support_and_delay_departure(self):
        from .designer_hair_axes import patch

        def flows(**spec):
            plan = patch({"axes": []}, {"bob": spec})
            return {r["id"]: r["flow"] for r in plan["axes"]}

        old = flows(relief=0, stagger=0)
        new = flows()
        for field in ("around", "start", "width", "rootWidth"):
            self.assertEqual(new["nape"][field], old["nape"][field])
        self.assertGreater(new["nape"]["end"], old["nape"]["end"])
        self.assertGreater(new["rim.0"]["end"], old["rim.0"]["end"])
        ramp = new["nape"]["rails"]
        self.assertEqual(ramp[1][1:3], [1, 1])
        self.assertLess(ramp[-1][1], ramp[-2][1])
        self.assertNotIn("rails", old["fringe.over"])
        self.assertNotEqual(new["fringe.inner"]["rails"][2][-1], new["fringe.over"]["rails"][2][-1])
        for role in ("fringe.over", "weave.near", "return"):
            self.assertGreater(new[role]["forks"][0]["at"], old[role]["forks"][0]["at"])
        with self.assertRaises(Problem):
            flows(relief=1.2)

    def test_bob_families_redistribute_forks_without_losing_the_base(self):
        from .designer_bob import SHAPES, Shape
        from .designer_hair_axes import patch

        plans = []
        for style in SHAPES:
            doc = patch({"axes": []}, {"bob": {"shape": style}})
            self.assertEqual(doc, patch({"axes": []}, {"bob": doc["bob"]}))
            locks = {r["id"]: r["flow"] for r in doc["axes"]}
            self.assertTrue(all(k in locks for k in ("rim.2", "side.1", "nape")))
            self.assertTrue(locks["return"]["arc"]["part"])
            if style == "airy":
                first, second = (locks[k]["arc"] for k in ("sidesweep", "backsweep"))
                self.assertTrue(first["part"] and second["part"])
                self.assertGreater(second["root"][0], first["root"][0])
                self.assertGreater(second["widest"][0], first["widest"][0])
                self.assertGreater(second["tip"][1], first["tip"][1])
                self.assertLess(second["tip"][0], second["widest"][0])
            plans.append(tuple(k for k, v in locks.items() if v.get("forks")))
            shape = Shape(doc["bob"])
            xyz = np.array([[126., -35., 4.], [126., 45., 4.]])
            moved = shape.points(xyz)
            self.assertGreater(moved[1, 0], moved[0, 0])
            np.testing.assert_allclose(shape.original(moved), xyz, atol=.002)
        self.assertEqual(len(set(plans)), len(SHAPES))

    def test_parting_keeps_two_closed_inlets_and_follows_the_sweep(self):
        from .designer_bob import Shape, settings
        from .designer_hair_axes import patch

        plan = patch({"axes": []}, {"bob": {"bias": .7}})
        self.assertFalse(plan["layout"]["joinRoots"])
        self.assertFalse(any("join" in a["flow"].get("arc", {}) for a in plan["axes"]))
        top = np.array([[0., -58., 112.], [0., 62., 112.], [0., -58., 0.]])
        for sign in (1, -1):
            form = Shape(settings({"bias": .7, "direction": sign}))
            bank = form.points(top)
            self.assertGreater((bank[0, 0] - bank[1, 0]) * sign, 2)
            self.assertEqual(bank[2, 0], 0)
            np.testing.assert_allclose(form.original(bank), top, atol=.002)

    def test_comb_preserves_forehead_and_separates_nape_from_cheek(self):
        from .designer_bob import Shape, settings

        # Same height at the brow and occiput. The cheek return must not
        # be swept back with the larger mass behind the ear.
        points = np.array([[5., -91., 18.], [90., -40., -33.],
                           [135., 4., -27.], [15., 112., 18.],
                           [2., 86., -102.], [68., 86., -102.]])
        origin = Shape(settings({"sweepBack": 0})).points(points)
        for hand in (-1, 1):
            comb = Shape(settings({"sweepBack": 1, "direction": hand}))
            moved = comb.points(points)
            delta = moved - origin
            self.assertLess(np.max(abs(delta[:2, 1])), .5)
            self.assertGreater(delta[2, 1], 3)
            self.assertGreater(delta[3, 1], 15)
            self.assertLess(delta[-2, 2], -3)
            self.assertGreater(delta[-1, 2], 3)
            np.testing.assert_allclose(comb.original(moved), points, atol=.002)

    def test_hem_turn_follows_the_guide_and_keeps_the_shared_course(self):
        from .designer_layers import tip_roll
        from .designer_bob import Shape, settings

        path = np.linspace([90., 54., -28.], [66., 6., -98.], 31)
        move = tip_roll(path,.85,32,6,3)
        np.testing.assert_array_equal(move[:17],0.)
        self.assertLess(move[:,2].min(), -1)
        self.assertGreater(move[-1,2], 4)
        mirror = np.array([-1.,1.,1.])
        np.testing.assert_allclose(tip_roll(path*mirror,.85,32,6,3), move*mirror)
        turn = tip_roll(path,.85,32,2,18,"under")
        np.testing.assert_array_equal(turn[:17], 0.)
        self.assertLess(turn[-1,1], -12)
        np.testing.assert_array_equal(turn[:,0], 0.)
        # Check the inverse on both sides of the compression interval.
        shape = Shape(settings(dict(shape="airy",roundHem=1,sweepBack=1,length=.12)))
        x = np.full(64,94.)
        y = np.full(64,20.)
        z = np.linspace(-125.,-60.,64)
        b,h = shape.comb(x,y,z)
        self.assertTrue((np.diff(h)>0).all())
        np.testing.assert_allclose(shape.comb(x,b,h,undo=True), (y,z), atol=.002)

    def test_neck_retry_preserves_the_rest_of_the_style(self):
        from unittest.mock import patch
        from .designer_bob import reshape, settings

        request = settings({"shape":"airy","length":.2,"roundHem":.96})
        with patch("form3d.designer_bob._reshape",
                   side_effect=[Problem("shape","fold"), ({},{},{},0)]):
            *_, result = reshape(request)
        self.assertEqual(result["styling"]["requested"],request)
        self.assertLess(result["bob"]["roundHem"],request["roundHem"])
        self.assertEqual(result["bob"],dict(request,roundHem=result["bob"]["roundHem"]))
        self.assertEqual(settings(result["bob"]),result["bob"])

    def test_parting_arc_is_solved_above_contacts_on_both_banks(self):
        from types import SimpleNamespace
        from .designer_layers import fair_root

        x = np.array([0., 2., 7., 14., 24., 33., 40., 44.])
        grid = np.arange(len(x) * 8).reshape(-1, 2, 4)
        for side in (-1, 1):
            rings = np.empty((*grid.shape, 3))
            rings[..., 0] = side * x[:, None, None]
            rings[..., 1] = np.arange(4)
            rings[..., 2] = np.array([65., 66., 68., 64., 56., 55., 49., 44.])[:, None, None]
            rings[:, 1, :, 2] += 2
            rings[4, :, -1, 2] -= 2
            start = rings.copy()
            net = SimpleNamespace(vertices=rings.reshape(-1, 3), skins=[grid], forks=[grid[-1]])
            self.assertGreater(fair_root(net, np.array([side, 0., 0.])), 0)
            self.assertTrue(np.all(rings[..., 2] >= start[..., 2] - 1e-7))
            np.testing.assert_array_equal(rings[[0, -1]], start[[0, -1]])
            np.testing.assert_allclose(rings[:, 1] - rings[:, 0], start[:, 1] - start[:, 0])
            for bank in (0, -1):
                slopes = np.diff(rings[:, 0, bank, 2]) / np.diff(x)
                self.assertTrue(np.all(np.diff(slopes) <= 1e-6))
            # A new obstacle should not make repeated retries inflate the crown.
            rings[4, :, :, 2] += 3.
            direction = np.array([side, 0., 0.])
            self.assertGreater(fair_root(net, direction, clearance_only=True), 0.)
            self.assertLess(fair_root(net, direction, clearance_only=True), 1e-8)

    def test_free_tips_keep_fork_and_tip_and_turn_without_squeezing(self):
        from .designer_axis_guard import reversal
        from .designer_layers import release_profile, turn_sections

        path = np.column_stack((np.zeros((31, 2)), np.linspace(75, -60, 31)))
        section = np.array([[[-1., -3., 0.], [-1., 3., 0.]], [[1., -3., 0.], [1., 3., 0.]]])
        rings = path[:-1, None, None, :] + section
        for rank in range(2):
            lift = release_profile(path, .85, rank)
            self.assertEqual(reversal(lift), 0)
            self.assertEqual(lift[-1], 0)
            self.assertGreater(max(lift), 5)
            for side in (-1, 1):
                motion = turn_sections(rings, path, lift, side, rank)
                np.testing.assert_array_equal(motion[:4], 0)
                moved = rings + motion
                widths = np.linalg.norm(moved[:, :, 1] - moved[:, :, 0], axis=-1)
                np.testing.assert_allclose(widths, 6)
                np.testing.assert_allclose(motion.mean((1,2))[:, 0], side * lift[:-1], atol=1e-10)

    def test_sweeps_keep_seats_and_section_thickness_while_airborne(self):
        from .designer_bob import Shape, settings

        shape = Shape(settings({"shape": "airy", "length": .15, "sweepBack": .9}))
        for hand, suffix in ((1, ""), (-1, ".mirror")):
            lock = np.array([[.3, 10., 115.], [100., 58., -21.],
                             [104., 58., -21.], [94., 40., -95.]])
            lock[:, 0] *= hand
            seated = shape.points(lock)
            for panel in ("sidesweep", "backsweep"):
                free = shape.points(lock, panel=panel + suffix)
                offset = free - seated
                np.testing.assert_allclose(offset[[0, -1]], 0)
                np.testing.assert_allclose(offset[1], offset[2])
                self.assertGreater(offset[1, 0] * hand, 0)
                self.assertGreater(offset[1, 1], 0)
                self.assertEqual(offset[1, 2], 0)

    def test_bob_seed_and_slider_replay_without_borrowing_prior_guides(self):
        from .designer_bob import Shape, settings
        from .designer_hair_axes import patch

        a = patch({"axes": self.axes}, {"bob": {"seed": 3}})
        b = patch({"axes": []}, {"bob": {"seed": 3}})
        self.assertEqual(a, b)
        self.assertEqual(patch(b, {"bob": b["bob"]}), b)
        self.assertNotIn("cut", b)
        long = patch(b, {"bob": {"length": 1}})
        self.assertEqual(long["axes"], b["axes"])
        low = patch(b, {"bob": {"length": 0}})

        def tips(doc):
            return {r["id"]: r["samples"][-1] for r in resolve(doc)}

        x, y = tips(long), tips(low)
        self.assertEqual(x["fringe.over"], y["fringe.over"])
        self.assertLess(x["return"][2], y["return"][2] - 40)
        self.assertGreater(y["nape"][2] - x["nape"][2], 0)
        self.assertLess(y["nape"][2] - x["nape"][2], y["return"][2] - x["return"][2])
        self.assertNotIn("bob", patch(b, {"replace": True, "cut": {}}))
        with self.assertRaises(Problem):
            patch(b, {"bob": {"seed": -1}})
        for v in (0, 1):
            for c in (0, 1):
                shape = Shape(settings({"length": v, "volume": v, "curl": c}))
                points = np.linspace([-160, 17, -135], [160, 17, 109], 500)
                moved = shape.points(points)
                self.assertTrue((np.diff(moved[:, 2]) > 0).all())
                np.testing.assert_allclose(shape.original(moved), points, atol=0.002)

    def test_contact_index_keeps_crossings_even_with_distant_triangle_vertices(self):
        from .designer_hair_cage import ContactIndex, contact_points

        index = ContactIndex()
        a = Part(
            "a",
            np.array([[-20, -20, 0], [0, 20, 0], [20, -20, 0]], float),
            np.array([[0, 1, 2]]),
        )
        for x in [0, 19, 0]:
            b = Part(
                "b",
                np.array([[x, 0, -20], [x, 1, 20], [x + 1, 0, 10]], float),
                np.array([[0, 1, 2]]),
            )
            np.testing.assert_array_equal(index(a, b), contact_points(a, b))

    def test_cut_edits_regenerate_without_accumulating_or_losing_adjustments(self):
        self.run_axes("edit", if_rev=7, if_axes_rev=0, cut={"layers": 1, "wisps": 0})
        before = self.run_axes("get")["draft"]
        self.run_axes(
            "edit",
            if_rev=7,
            if_axes_rev=1,
            cut={"layers": 2, "opening": 142},
            axes=[{"id": "frame", "flow": {"arc": {"kick": 0.28}}}],
        )
        after = self.run_axes("get")["draft"]

        def flows(d):
            return {r["id"]: r["flow"] for r in d["axes"]}

        self.assertIn("tier.1.L", flows(after))
        self.assertGreater(
            flows(after)["frame"]["arc"]["widest"][0],
            flows(before)["frame"]["arc"]["widest"][0],
        )
        self.run_axes(
            "edit", if_rev=7, if_axes_rev=2, cut={"layers": 1, "opening": 132}
        )
        rebuilt = self.run_axes("get")["draft"]
        flows(before)["frame"]["arc"]["kick"] = 0.28
        self.assertEqual(rebuilt, before)
        with self.assertRaises(Problem):
            self.run_axes("edit", if_rev=7, if_axes_rev=3, cut={"layers": 3.5})
        self.assertEqual(self.run_axes("get")["axes_rev"], 3)

    def test_wrap_moves_both_skins_around_the_temple_without_shifting_the_part(self):
        from .designer_axis_flow import Surface

        spec = {"root": [0, 51, 110], "drop": 133, "reach": 54}
        old = Surface(spec)
        curved = Surface({**spec, "wrap": 1})
        x = np.array([-76, 0, 76, 76], dtype=float)
        z = np.array([-25, -25, -25, 110], dtype=float)
        move = old.depth(x, z) - curved.depth(x, z)
        self.assertGreater(move[0], 10)
        np.testing.assert_allclose(move, [move[2], 0, move[0], 0])
        self.assertGreater(curved.around_ear(76, -25), move[2])
        with self.assertRaises(Problem):
            Surface({**spec, "wrap": 1.1})

    def test_far_lock_can_look_curled_from_front_but_straight_at_45_degrees(self):
        from types import SimpleNamespace

        from .designer_axis_guard import turn_in

        panel = SimpleNamespace(name="lock", returns={"child": True}, view="side")
        path = np.array([[75, -10, 30], [110, -20, -30], [80, -50, -65]], float)
        issues = []
        result = turn_in([(panel, ([("lock", path, 0)], []))], 5, issues)
        self.assertEqual(result[0]["insetMm"], 30)
        self.assertEqual(result[-1]["insetMm"], 0)
        self.assertEqual(len(issues), 1)
        self.assertIn("-45", issues[0])

    def test_side_gap_is_checked_below_the_crown_without_penalizing_face_opening(self):
        from types import SimpleNamespace

        from .designer_axis_guard import flank_gaps

        def strip(key, a, b):
            p = np.array([[x, -5, z] for x in (a, b) for z in (-100, 0)], float)
            return Part(key, p, np.array([[0, 1, 2], [1, 2, 3]], np.int64))

        model = {
            "a": strip("a", -130, -61),
            "b": strip("b", 61, 102),
            "c": strip("c", 108, 131),
        }
        issues = []
        profile = SimpleNamespace(top=120, peak=-40, hem=-65, width=130)
        report = flank_gaps(model, profile, 2, issues)
        self.assertEqual(report["left"]["gapMm"], 0)
        self.assertEqual(report["right"]["gapMm"], 6)
        self.assertEqual(report["right"]["panels"], ["b", "c"])
        self.assertEqual(len(issues), 1)

    def test_profile_detects_one_sided_occlusion_in_front_of_eye(self):
        from .designer_axis_guard import face_profile

        def plane(name, x, lo, hi):
            v = np.array([[x, y, z] for y in (-80, -40) for z in (lo, hi)], float)
            return Part(name, v, np.array([[0, 1, 2], [1, 3, 2]], np.int64))

        head = {"face": plane("face", 0, -90, 80)}
        hair = {"hair.outer": plane("hair.outer", 42, -41, -15)}
        issues = []
        seen = face_profile(hair, head, 0.5, issues)
        self.assertEqual(len(issues), 1)
        self.assertIn("outer", issues[0])
        self.assertEqual(seen["side"]["eye"]["fraction"], 0)
        self.assertEqual(seen["left"]["eye"]["fraction"], 1)
        self.assertEqual(seen["side"]["cheek"]["fraction"], 1)

    def test_graduation_preserves_front_and_legacy_guides(self):
        from .designer_axis_cut import Cut, parameters, recut

        spec = parameters({"back": "cascade", "layers": 2})
        axes, layout = Cut(spec).build()
        draft = {"axes": axes, "layout": layout, "cut": spec}
        before = {a["id"]: a["flow"] for a in axes}
        recut(draft, {"graduation": 0.8})
        after = {a["id"]: a["flow"] for a in draft["axes"]}
        for name in ("fringe.over", "frame", "jaw", "return"):
            self.assertEqual(after[name], before[name])
        self.assertEqual(after["return"]["forks"][0]["id"], "wisp.0")
        self.assertNotIn("wisp.0", after)
        self.assertIn("hem.0", after)
        self.assertGreater(
            after["tier.0.L"]["arc"]["tip"][1], before["tier.0.L"]["arc"]["tip"][1]
        )
        recut(draft, {"graduation": 0})
        self.assertEqual(draft["axes"], axes)
        old = parameters({"back": "drape"})
        old.pop("graduation")
        old.pop("back")
        old.pop("flyaway")
        axes, layout = Cut(old).build()
        draft = {"axes": axes, "layout": layout, "cut": old}
        recut(draft, {"curl": 0.7})
        self.assertEqual(draft["cut"]["back"], "drape")
        self.assertEqual(draft["cut"]["flyaway"], "trailing")
        self.assertIn("wisp.0", {row["id"] for row in draft["axes"]})
        self.assertFalse(any(row["id"].startswith("hem.") for row in draft["axes"]))

    def test_changing_the_back_preserves_a_custom_path_and_transfers_width(self):
        self.run_axes(
            "edit",
            if_rev=7,
            if_axes_rev=0,
            cut={"back": "cascade", "layers": 1},
            axes=[
                {"id": "tier.0.L", "flow": {"arc": {"tip": [-8, -55]}}},
                {"id": "tier.0.R", "flow": {"width": 39}},
            ],
        )
        self.run_axes("edit", if_rev=7, if_axes_rev=1, cut={"back": "drape"})
        guides = {a["id"]: a["flow"] for a in self.run_axes("get")["draft"]["axes"]}
        self.assertEqual(guides["tier.0.L"]["arc"]["tip"], [-8, -55])
        self.assertNotIn("around", guides["tier.0.L"])
        self.assertEqual(guides["tier.0.R"]["width"], 39)
        self.assertNotIn("arc", guides["tier.0.R"])

    def test_rear_arcs_follow_the_selected_side_and_keep_their_projection(self):
        from .designer_groom import ArcPanel
        from .designer_layers import fair_depth

        guide = {
            "root": [2, 110],
            "widest": [64, 18],
            "tip": [-8, -42],
            "view": "back",
            "side": -1,
        }
        lock = ArcPanel("outer", {"arc": guide, "width": 27})
        other = ArcPanel("opposite", {"arc": guide, "width": 27}, mirror=True)
        layout = {"step": 7, "columns": 3}
        cage = lock.net(layout)
        before = cage.vertices.copy()
        self.assertGreater(before[:, 1].min(), 0)
        self.assertGreater(before[:, 0].max(), 60)
        np.testing.assert_allclose(other.net(layout).vertices, before * [-1, 1, 1])
        cage.vertices[:, 1] += 12 * np.exp(-(((cage.uv[:, 1] - 0.5) / 0.06) ** 2))
        raised = cage.vertices.copy()
        self.assertGreater(fair_depth(lock, cage, 0.7), 0)
        np.testing.assert_allclose(cage.vertices[cage.root], raised[cage.root])
        np.testing.assert_allclose(cage.vertices[:, [0, 2]], before[:, [0, 2]])
        self.assertTrue(np.all(cage.vertices[:, 1] >= raised[:, 1]))

    def test_face_arc_keeps_a_single_bow_on_both_sides(self):
        axes = [
            {
                "id": "lock",
                "flow": {
                    "pair": True,
                    "width": 23,
                    "thickness": 6,
                    "arc": {
                        "root": [1, 110],
                        "widest": [77, 2],
                        "tip": [40, -61],
                        "kick": 0.16,
                    },
                    "forks": [
                        {
                            "at": 0.75,
                            "side": -1,
                            "share": 0.32,
                            "splay": 6,
                            "stagger": 9,
                        }
                    ],
                },
            }
        ]
        layout = {
            "surface": {"root": [0, 50, 110], "drop": 135, "reach": 55},
            "cohesion": 0.95,
            "guard": {"strict": False},
            "step": 7,
        }
        curves = resolve({"axes": axes, "layout": layout})
        _, _, report = make(curves, layout, {})
        arcs = report["guard"]["arcs"]
        self.assertEqual({p["panel"] for p in arcs}, {"lock", "lock.mirror"})
        for row in arcs:
            self.assertEqual(row["samples"], 91)
            self.assertLess(max(row["innerReversalMm"], row["outerReversalMm"]), 0.1)
        self.assertTrue(all(p["depthDriftMm"] < 2 for p in report["guard"]["pairs"]))

    def test_welded_pair_has_one_closed_cage_and_two_measurable_sides(self):
        axes = [
            {
                "id": "bow",
                "flow": {
                    "arc": {"root": [0.5, 110], "widest": [77, 2], "tip": [40, -61]},
                    "width": 24,
                    "pair": True,
                },
            }
        ]
        layout = {
            "joinRoots": True,
            "surface": {"root": [0, 50, 110], "drop": 135, "reach": 55},
        }
        curves = resolve({"axes": axes, "layout": layout})
        physical, cages, report = make(curves, layout, {})
        self.assertEqual(list(physical), ["hair.bow"])
        cage = cages["bow"]
        self.assertEqual(len(cage.tails), 2)
        self.assertGreater(len(cage.root), 2)
        self.assertTrue((cage.vertices[cage.root, 0] == 0).all())
        self.assertTrue(report["closed"])
        self.assertEqual(
            {a["panel"] for a in report["guard"]["arcs"]}, {"bow", "bow.mirror"}
        )

    def test_join_unequal_back_arcs_keeps_both_guides_and_all_branches(self):
        axes = [
            {
                "id": "a",
                "flow": {
                    "width": 24,
                    "arc": {
                        "view": "back",
                        "side": -1,
                        "root": [0.3, 105],
                        "widest": [65, 0],
                        "tip": [23, -57],
                    },
                },
            },
            {
                "id": "b",
                "flow": {
                    "width": 27,
                    "arc": {
                        "view": "back",
                        "join": "a",
                        "root": [0.3, 105],
                        "widest": [62, 3],
                        "tip": [21, -71],
                    },
                    "forks": [
                        {"side": 1, "at": 0.73, "share": 0.34, "splay": 7, "stagger": 7}
                    ],
                },
            },
        ]
        layout = {
            "joinRoots": True,
            "surface": {"root": [0, 50, 110], "drop": 135, "reach": 55},
        }
        curves = resolve({"axes": axes, "layout": layout})
        self.assertEqual([c["id"] for c in curves if "flow" in c], ["a", "b"])
        parts, cages, report = make(curves, layout, {})
        self.assertEqual(list(parts), ["hair.a"])
        self.assertEqual(len(cages["a"].tails), 3)
        self.assertEqual(len(report["rootWelds"]), 1)
        self.assertTrue((cages["a"].vertices[cages["a"].root, 0] == 0).all())
        axes[1]["flow"]["arc"]["side"] = -1
        with self.assertRaisesRegex(Problem, "arc.join"):
            resolve({"axes": axes, "layout": layout})

    def test_side_arc_guard_rejects_a_second_hump_after_clearance(self):
        from .designer_axis_guard import inspect, tails
        from .designer_groom import ArcPanel
        from .designer_hair_cage import part_of, subdivide
        from .designer_layers import fair_depth

        panel = ArcPanel(
            "lock",
            {
                "width": 9,
                "arc": {
                    "view": "side",
                    "root": [-45, 64],
                    "widest": [13, -46],
                    "tip": [-12, -78],
                    "swing": 0.8,
                    "reach": 125,
                },
            },
        )
        net = panel.net({"step": 6})
        t = net.uv[:, 1]
        net.vertices -= 9 * np.exp(-(((t - 0.54) / 0.064) ** 2))[:, None] * panel.z

        def check():
            surface = subdivide(net)
            part = part_of(surface, panel.name)
            return inspect(
                [(panel, tails(panel, surface))],
                {part.name: part},
                {"strict": True, "maxGap": 50},
            )

        with self.assertRaisesRegex(Problem, "额外回折"):
            check()
        uv_plane = net.vertices @ panel.x
        fair_depth(panel, net, 0.6)
        np.testing.assert_allclose(net.vertices @ panel.x, uv_plane)
        self.assertLess(check()["arcs"][0]["depthReversalMm"], 1)

    def test_local_returns_share_the_inlet_and_reject_a_low_exposed_cap(self):
        from .designer_axis_cut import Cut, parameters

        axes, layout = Cut(
            parameters({"wisps": 2, "length": 218, "width": 255})
        ).build()
        layout = {
            k: layout[k]
            for k in ("surface", "step", "columns", "fairDepth", "cohesion")
        }
        layout["guard"] = {"strict": True, "rootFloor": 100, "maxGap": 200}
        axes = [a for a in axes if a["id"] == "return"]
        flow = axes[0]["flow"]
        flow["pair"] = False

        def build():
            return make(resolve({"axes": axes, "layout": layout}), layout, {})

        parts, cages, report = build()
        self.assertEqual(len(parts), 1)
        self.assertEqual(len(cages["return"].forks), 2)
        self.assertEqual(len(cages["return"].tails), 3)
        children = {
            p["panel"] for p in report["guard"]["arcs"] if p.get("parent") == "return"
        }
        self.assertEqual(children, {"wisp.0", "wisp.1"})
        flow["arc"]["root"][1] = 85
        with self.assertRaisesRegex(Problem, "露出独立发根"):
            build()

    def test_branch_curl_edits_survive_changing_the_fork_count(self):
        from .designer_hair_axes import patch

        draft = patch({"axes": []}, {"cut": {"wisps": 1}})
        update = {"forks": {"wisp.0": {"arc": {"kick": 0.22}}}}
        edited = patch(draft, {"axes": [{"id": "return", "flow": update}]})
        changed = patch(edited, {"cut": {"wisps": 2}})
        flows = {a["id"]: a["flow"] for a in changed["axes"]}
        cuts = {c["id"]: c["arc"] for c in flows["return"]["forks"]}
        self.assertEqual(set(cuts), {"wisp.0", "wisp.1"})
        self.assertEqual(cuts["wisp.0"]["kick"], 0.22)
        self.assertIn("tip", cuts["wisp.0"])
        self.assertTrue(resolve(changed))

    def test_return_profile_and_branch_are_one_shared_cage(self):
        layout = {
            "surface": {"root": [0, 50, 119], "drop": 155, "reach": 63},
            "step": 6,
            "columns": 4,
        }
        flow = {
            "spine": [
                [0, -50, 119],
                [21, -95, 84],
                [36, -109, 32],
                [22, -105, -14],
                [-5, -99, -36],
                [-21, -94, -27],
            ],
            "width": 30,
            "thickness": 7,
            "profile": [
                [0, 1, 1, 0.6, 0, 0],
                [0.5, 1.12, 0.85, 1, 12, 0.14],
                [1, 0.85, 0.88, 0.7, 12, 0.12],
            ],
            "forks": [
                {
                    "at": 0.66,
                    "side": 1,
                    "share": 0.36,
                    "stagger": 7,
                    "splay": 7,
                    "path": [[1, 0, 1], [4, 0, 6]],
                }
            ],
        }
        doc = {"layout": layout, "axes": [{"id": "leaf", "flow": flow}]}
        curves = resolve(doc)
        model, _, report = make(curves, layout, {})
        self.assertEqual(len(model), 1)
        self.assertTrue(report["closed"])
        self.assertGreater(min(report["panels"][0]["tipRiseMm"].values()), 3)
        flow["forks"][0]["upturn"] = 3
        updated = resolve(doc)
        np.testing.assert_allclose(curves[0]["samples"], updated[0]["samples"])
        np.testing.assert_allclose(curves[1]["samples"][0], updated[1]["samples"][0])
        self.assertAlmostEqual(
            updated[1]["samples"][-1][2] - curves[1]["samples"][-1][2], 3
        )
        flow["profile"][1][0] = 1
        with self.assertRaises(Problem):
            resolve(doc)

    def test_multiview_fit_corrects_mesh_and_replays_through_mcp(self):
        frame = {"origin": [160, 200], "pixelsPerMm": 2}
        params = {
            "if_rev": 7,
            "if_axes_rev": 0,
            "frame": frame,
            "sideFrame": frame,
            "axes": [
                {"id": "stem", "flow": {"width": 16, "thickness": 5, "drop": 105}}
            ],
            "layout": {"surface": {"root": [0, 20, 80], "drop": 105, "reach": 54}},
        }
        goals = [
            {
                "view": "front",
                "id": "stem",
                "points": [[182, 100], [184, 170], [181, 210]],
            },
            {"view": "side", "id": "stem", "points": [[51, 100], [27, 170], [20, 210]]},
        ]
        fit = {"targets": goals, "iterations": 2, "limitMm": 8}

        def preview(args, opts):
            return run_tool(
                self.session,
                "form3d_preview_hair_panels",
                dict(args, fit=opts, views=["front"], size=150),
            )

        fitted = preview(params, fit)["fit"]
        self.assertLess(fitted["afterMm"], fitted["beforeMm"])
        self.assertEqual(self.run_axes("get")["axes_rev"], 0)
        self.run_axes("edit", **params)
        self.run_axes("edit", if_rev=7, if_axes_rev=1, axes=fitted["patch"])
        check = preview({"if_rev": 7, "if_axes_rev": 2}, dict(fit, iterations=0))["fit"]
        self.assertEqual(fitted["afterMm"], check["beforeMm"])
        self.assertFalse(check["patch"])

    def test_shared_crown_order_visibility_and_lanes(self):
        from .designer_layers import distribute

        # When both layers have room, an overlap is shared in both directions.
        np.testing.assert_allclose(
            distribute(np.array([20.0, 22.0]), np.array([26.0, 25.0]), 10.0, 0.0),
            [-2, 2],
        )
        np.testing.assert_allclose(
            distribute(np.array([20.0, 22.0]), np.array([26.0, 25.0]), 20.0, 0.0),
            [0, 4],
        )
        layout = {
            "surface": {"root": [0, 20, 80], "drop": 106, "reach": 57},
            "mantle": {
                "radii": [78, 82, 84],
                "equator": 10,
                "part": {},
                "lining": {"end": -39},
                "balance": {"maxShift": 20},
            },
            "over": [["tip", "wall"]],
            "maxTriangles": 48000,
            "guard": {
                "visibility": [
                    {
                        "view": "back",
                        "rect": [-9, 5, 9, 35],
                        "panels": ["tip"],
                        "min": 0.5,
                    }
                ]
            },
        }
        axes = [
            {
                "id": "tip",
                "flow": {
                    "around": 180,
                    "start": 22,
                    "end": -50,
                    "width": 38,
                    "thickness": 5,
                    "depth": 4,
                    "bend": [8, -8, 0],
                },
            },
            {
                "id": "wall",
                "flow": {
                    "around": 180,
                    "start": 13,
                    "end": -68,
                    "width": 61,
                    "forks": [{"at": 0.73, "side": 1}],
                    "lanes": [[0, -3, -7], [0, 3, 7]],
                },
            },
            {
                "id": "side",
                "flow": {
                    "around": 90,
                    "start": 13,
                    "anchor": 0,
                    "pair": True,
                    "width": 26,
                    "end": -60,
                },
            },
        ]
        rows = resolve({"layout": layout, "axes": axes})
        model, _, report = make(rows, layout, {})
        self.assertEqual(list(model)[:3], ["hair.underlayer", "hair.wall", "hair.tip"])
        self.assertTrue(report["guard"]["visibility"][0]["passed"])
        self.assertEqual(report["panels"][1]["tips"], ["wall", "wall.1"])
        self.assertIsNotNone(report["panels"][-1]["rootGapMm"])
        self.assertLessEqual(max(p["shiftMm"] or 0 for p in report["panels"]), 20)
        with self.assertRaises(Problem):
            make(rows, dict(layout, over=[["wall", "tip"], ["tip", "wall"]]), {})
        axes[1]["flow"]["lanes"].pop()
        with self.assertRaises(Problem):
            resolve({"layout": layout, "axes": axes})

    def test_shared_silhouette_moves_spines_and_measures_final_panels(self):
        from .designer_hair_axes import patch

        doc = {
            "layout": {
                "surface": {"root": [0, 25, 84], "drop": 108, "reach": 48},
                "mantle": {"radii": [80, 85, 88], "equator": 8},
                "maxTriangles": 30000,
            },
            "axes": [
                {
                    "id": "sides",
                    "flow": {
                        "around": 90,
                        "pair": True,
                        "end": -70,
                        "width": 20,
                        "spine": [
                            [4, 0, 96],
                            [55, 0, 70],
                            [81, 0, 20],
                            [84, 0, -25],
                            [79, 0, -70],
                        ],
                    },
                },
                {"id": "bang", "flow": {"width": 12, "drop": 100}},
            ],
        }

        def edit(source, shape):
            return patch(source, {"layout": {"mantle": {"silhouette": shape}}})

        raw = resolve(doc)
        wide = edit(doc, {"halfWidth": 102, "widestAt": -10, "hem": -52, "flare": -8})
        rounded = edit(wide, {"roundness": 2.3})
        rows = resolve(rounded)
        side, mirror, bang = [np.array(r["samples"]) for r in rows]
        np.testing.assert_allclose(side * [-1, 1, 1], mirror)
        np.testing.assert_allclose(bang, raw[2]["samples"])
        self.assertGreater(side[:, 0].max(), 97)
        self.assertGreater(side[21, 0], resolve(wide)[0]["samples"][21][0])
        self.assertLess(side[-1, 0], side[:, 0].max())
        self.assertEqual(raw, resolve(edit(rounded, None)))
        model, _, report = make(rows, rounded["layout"], {})
        self.assertGreater(model["hair.sides"].v[:, 0].max(), 97)
        shape = report["guard"]["silhouette"]
        self.assertEqual(shape["missing"], 0)
        self.assertLess(shape["maxErrorMm"], 6)
        strict = edit(rounded, {"tolerance": 0.1})
        strict["layout"]["guard"] = {"strict": True, "maxGap": 200}
        with self.assertRaisesRegex(Problem, "外轮廓偏差"):
            make(rows, strict["layout"], {})
        with self.assertRaises(Problem):
            edit(rounded, {"hem": 20})

    def test_draped_pair_lining_and_upward_loop(self):
        layout = {
            "surface": {"root": [0, 30, 90], "drop": 100, "reach": 55},
            "mantle": {
                "radii": [82, 90, 89],
                "equator": 12,
                "lining": {"end": -50},
                "columns": 2,
            },
            "maxTriangles": 50000,
        }
        lock = {
            "around": 70,
            "start": 15,
            "end": -82,
            "pair": True,
            "sweep": 35,
            "curl": -18,
            "width": 52,
            "rootWidth": 23,
            "thickness": 7,
            "forks": [{"at": 0.75}],
        }
        sprout = {
            "loop": {
                "root": [0, 0, 104],
                "radius": 16,
                "pitch": -30,
                "turn": 210,
                "rise": 10,
            },
            "width": 6,
            "thickness": 3,
        }
        rows = resolve(
            {
                "layout": layout,
                "axes": [
                    {"id": "lock", "flow": lock},
                    {"id": "sprout", "flow": sprout},
                ],
            }
        )
        guides = {row["id"]: np.array(row["samples"]) for row in rows}
        for key in ("", ".1"):
            np.testing.assert_allclose(
                guides["lock" + key] * [-1, 1, 1], guides["lock.mirror" + key]
            )
        self.assertGreater(guides["sprout"][:, 2].max(), 110)
        model, _, info = make(rows, layout, {})
        self.assertEqual(
            set(model),
            {"hair.underlayer", "hair.lock", "hair.lock.mirror", "hair.sprout"},
        )
        self.assertEqual(info["tips"], 5)
        self.assertTrue(info["closed"])
        with self.assertRaises(Problem):
            resolve(
                {
                    "layout": layout,
                    "axes": [{"id": "lock", "flow": dict(lock, end=120)}],
                }
            )

    def test_surface_mcp_patch_and_inherited_back_forks(self):
        layout = {
            "surface": {"view": "back", "root": [0, 35, 90], "drop": 150, "reach": 62}
        }
        flow = {
            "sweep": 18,
            "width": 34,
            "curl": -7,
            "forks": [
                {"id": "early", "side": -1, "at": 0.4, "stagger": 48, "splay": 7},
                {"id": "late", "side": 1, "at": 0.8, "share": 0.4, "splay": 5},
            ],
        }
        self.run_axes(
            "edit",
            if_rev=7,
            if_axes_rev=0,
            layout=layout,
            axes=[{"id": "back", "flow": flow}],
        )
        self.run_axes(
            "edit",
            if_rev=7,
            if_axes_rev=1,
            axes=[
                {"id": "back", "flow": {"curl": -13, "forks": {"early": {"splay": 8}}}}
            ],
            layout={"surface": {"radius": 135}},
        )
        saved = self.run_axes("get", samples=True)
        flow["forks"][0]["splay"] = 8
        self.assertEqual(saved["draft"]["axes"][0]["flow"], dict(flow, curl=-13))
        layout = saved["draft"]["layout"]
        rows = saved["curves"]
        self.assertEqual(saved["counts"]["tips"], 3)
        for row in rows:
            x, y, z = np.asarray(row["samples"]).T
            expected = 35 + 62 * (1 - (1 - (90 - z) / 150) ** 2.6) - x * x / 270
            np.testing.assert_allclose(y, expected, atol=2e-5)
        model, cages, report = make(rows, layout, {})
        self.assertEqual(len(model), 1)
        self.assertEqual(len(cages["back"].forks), 2)
        self.assertEqual(len(report["guard"]["pairs"]), 2)
        self.assertTrue(report["closed"])
        self.assertEqual(report["selfIntersections"], 0)
        with self.assertRaisesRegex(Problem, "张角"):
            make(rows, dict(layout, guard={"maxAngle": 0.01, "strict": True}), {})

    def test_surface_lines_grooves_and_true_cuts(self):
        layout = {
            "surface": {"root": [0, 20, 70], "drop": 91, "reach": 38},
            "columns": 8,
        }

        def panel(**params):
            curves = resolve(
                {"layout": layout, "axes": [{"id": "test", "flow": params}]}
            )
            model, _, stats = make(curves, layout, {})
            return model["hair.test"], stats["tips"]

        smooth, _ = panel()
        line, tips = panel(marks=[{"kind": "line", "across": 0.35}])
        self.assertEqual(tips, 1)
        np.testing.assert_array_equal(smooth.v, line.v)
        self.assertIsNotNone(line.texture)
        groove, tips = panel(marks=[{"kind": "groove", "across": 0.5}])
        self.assertEqual(tips, 1)
        np.testing.assert_array_equal(smooth.f, groove.f)
        self.assertGreater(np.abs(smooth.v - groove.v).max(), 0.25)
        cut, tips = panel(forks=[{"at": 0.72, "side": -1}])
        self.assertEqual(tips, 2)
        self.assertGreater(len(cut.f), len(smooth.f))
        with self.assertRaises(Problem):
            panel(forks=[{"at": 0.85, "lift": 40}])

    def test_surface_checks_the_side_when_front_is_covered(self):
        layout = {"surface": {"root": [0, 18, 60], "drop": 97, "reach": 36}}
        rows = resolve(
            {
                "layout": layout,
                "axes": [
                    {"id": "base", "flow": {"width": 21}},
                    {"id": "top", "flow": {"width": 17, "depth": 19}},
                ],
            }
        )
        _, _, info = make(rows, layout, {})
        check = info["guard"]
        self.assertFalse(check["passed"])
        self.assertEqual(check["views"]["front"]["gapMm"], 0)
        self.assertGreater(check["views"]["side"]["gapMm"], 5)
        ends = check["views"]["side"]["edges"]
        self.assertEqual({e["panel"] for e in ends}, {"hair.top", "hair.base"})
        self.assertGreater(ends[1]["xMm"] - ends[0]["xMm"], 5)

    def test_join_detects_exposed_head_even_with_full_background_coverage(self):
        from .designer_axis_guard import inspect

        def strip(name, left, right, depth, top=20):
            return Part(
                name,
                [[x, depth, z] for z in (0, top) for x in (left, right)],
                [[0, 1, 2], [1, 3, 2]],
            )

        model = {
            "hair.a": strip("hair.a", -12, -2, -10),
            "hair.b": strip("hair.b", 2, 12, -8),
            "hair.lining": strip("hair.lining", -15, 15, 5),
        }
        head = {"scalp": strip("scalp", -10, 10, -4, 10)}
        rule = {"panels": ["a", "b"], "heights": [1, 19], "views": ["front", 45]}
        spec = {"maxGap": 200, "joins": [rule]}
        report = inspect([], model, spec, head)
        self.assertEqual(report["views"]["front"]["gapMm"], 0)
        front, oblique = report["joins"]
        self.assertEqual(front["gapMm"], 4)
        self.assertEqual(set(front["exposed"]), {"scalp", "hair.lining"})
        self.assertAlmostEqual(oblique["gapMm"], 6 / np.sqrt(2), places=3)
        self.assertFalse(report["passed"])
        with self.assertRaisesRegex(Problem, "a/b"):
            inspect([], model, dict(spec, strict=True), head)
        # The two panels can overlap in projection while remaining separate in depth.
        model["hair.a"] = strip("hair.a", -12, 5, -10)
        self.assertTrue(inspect([], model, dict(spec, strict=True), head)["passed"])
        rule["heights"] = [21, 25]
        self.assertFalse(inspect([], model, spec, head)["passed"])

    def test_join_rules_follow_mirrors_and_reject_unknown_panels_on_edit(self):
        layout = {
            "surface": {"root": [0, 20, 80], "drop": 106, "reach": 57},
            "mantle": {"radii": [78, 82, 84], "equator": 10},
        }
        axes = [
            {"id": "arc", "flow": {"around": 60, "pair": True, "end": -48, "width": 25}}
        ]
        rule = {"panels": ["arc", "arc.mirror"], "heights": [5, 40]}
        layout["guard"] = {"joins": [rule]}
        self.run_axes("edit", if_rev=7, if_axes_rev=0, axes=axes, layout=layout)
        with self.assertRaisesRegex(Problem, "arc.mirror"):
            self.run_axes(
                "edit",
                if_rev=7,
                if_axes_rev=1,
                axes=[{"id": "arc", "flow": {"pair": False}}],
            )
        self.assertEqual(self.run_axes("get")["axes_rev"], 1)

    def test_comb_across_distinct_locks_is_reported(self):
        layout = {"surface": {"root": [0, 16, 60], "drop": 85, "reach": 30}}
        rows = resolve(
            {
                "layout": layout,
                "axes": [
                    {
                        "id": f"tuft{i}",
                        "flow": {"offset": x, "width": 8, "thickness": 2},
                    }
                    for i, x in enumerate((-11, 0, 11))
                ],
            }
        )
        _, _, info = make(rows, layout, {})
        self.assertIn(
            {"view": "front", "tips": ["tuft0", "tuft1", "tuft2"]},
            info["guard"]["combs"],
        )

    def test_registered_side_and_back_and_layout_survive_reload(self):
        frame = {"origin": [150, 200], "pixelsPerMm": 2}
        axes = [
            {
                "id": "rear",
                "group": "back",
                "back": [[158, 60, 0], [166, 140, 0], [174, 240, 0]],
                "side": [[198, 60], [266, 140], [298, 240]],
            }
        ]
        layout = {"panels": [{"roots": ["rear"]}]}
        self.run_axes(
            "edit",
            if_rev=7,
            if_axes_rev=0,
            axes=axes,
            backFrame=frame,
            sideFrame=frame,
            layout=layout,
        )
        data = self.run_axes("get", samples=True)
        self.assertEqual(data["draft"]["layout"], layout)
        self.assertEqual(
            data["curves"][0]["controls"], [[-4, 24, 70], [-8, 58, 30], [-12, 74, -20]]
        )
        _, _, info = make(data["curves"], layout, {})
        self.assertEqual(info["tips"], 1)
        axes[0]["side"][1][1] = 160
        with self.assertRaises(Problem):
            self.run_axes("preview", if_rev=7, if_axes_rev=1, axes=axes)

    def test_panel_shared_splits_subdivision_and_budget(self):
        axes = [
            {
                "id": "a",
                "points": [
                    [-1, -40, 88],
                    [-8, -73, 58],
                    [-21, -86, 15],
                    [-24, -85, -12],
                ],
                "section": {"width": 17, "thickness": 6},
            },
            {
                "id": "b",
                "points": [[1, -40, 88], [9, -75, 59], [26, -86, 8], [29, -87, -19]],
                "section": {"width": 18, "thickness": 5},
            },
            {
                "id": "c",
                "parent": "b",
                "at": 0.4,
                "points": [[0, -2, -21], [-4, 0, -48]],
                "section": {"width": 8, "thickness": 3},
            },
        ]
        rows = resolve({"axes": axes})
        layout = {"panels": [{"roots": ["a", "b"], "cuts": {"a/c": [0.62, 4]}}]}
        model, cages, info = make(rows, layout, {})
        self.assertEqual(info["tips"], 3)
        self.assertEqual(len(model), 1)
        self.assertEqual(len(cages["a"].forks), 2)
        self.assertIn(b"o a", obj(cages))
        p = model["hair.a"]
        self.assertEqual(
            len(p.f), 8 * len(cages["a"].quads) + 6 * len(cages["a"].triangles)
        )
        for row in rows:
            self.assertLess(cKDTree(p.v).query(row["samples"][-1])[0], 1e-6)
        for grid, _ in cages["a"].tails:
            g = cages["a"].vertices[grid].mean(1)
            self.assertTrue(
                (np.diff(np.linalg.norm(g[:, 0] - g[:, -1], axis=1)) <= 1e-6).all()
            )
        with self.assertRaisesRegex(Problem, "预算"):
            make(rows, dict(layout, maxTriangles=100), {})

    def test_root_fits_a_support_without_moving_the_projected_tip(self):
        data = resolve(
            {
                "axes": [
                    {
                        "id": "solo",
                        "points": [[0, -5, 60], [1, -16, 25], [5, -13, 0]],
                        "section": {"width": 10},
                    }
                ]
            }
        )
        base = Part(
            "face",
            np.array(
                [[-70.0, 0, -10], [70.0, 0, -10], [70.0, 0, 100], [-70.0, 0, 100]]
            ),
            np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64),
        )
        model, _, r = make(
            data, {"panels": [{"roots": ["solo"]}], "seat": 0.35}, {}, {"face": base}
        )
        self.assertAlmostEqual(r["panels"][0]["rootGapMm"], 0.35, places=2)
        self.assertLess(cKDTree(model["hair.solo"].v).query([5, -13, 0])[0], 1e-6)

    def test_curve_guard_preserves_a_curl_but_rejects_repeated_waves(self):
        t = np.linspace(0, 1, 160)

        def check(x):
            validate_flow(
                np.c_[x, np.zeros_like(t), -80 * t], "sample", np.array([1, 0, 0])
            )

        check(15 * np.sin(t * np.pi))
        with self.assertRaises(Problem):
            check(3 * np.sin(12 * t * np.pi))

    def test_nested_fork_and_its_mirror_keep_all_poles(self):
        curves = resolve({"axes": self.axes})
        parts = []
        for root in ("main", "main~"):
            part, rows = build(curves, root, {})
            self.assertEqual(len(set(part.origin["fork_vertices"])), 2)
            tree = cKDTree(part.v)
            for row in rows:
                self.assertLess(tree.query(row["samples"][-1])[0], 1e-8)
            parts.append(part)
        distances = cKDTree(parts[0].v).query(parts[1].v * [-1, 1, 1])[0]
        self.assertLess(distances.max(), 1e-8)

    def test_outer_edge_runs_through_the_shoulder_without_a_corner(self):
        rows = resolve(
            {
                "axes": [
                    {
                        "id": "a",
                        "points": [[0, 0, 90], [3, 0, 60], [4, 0, 24], [0, 0, 0]],
                        "section": {"width": 15},
                    },
                    {
                        "id": "b",
                        "parent": "a",
                        "at": 0.32,
                        "points": [[3.5, 0, -18], [8.5, 0, -39], [5, 0, -58]],
                        "section": {"width": 6},
                    },
                ]
            }
        )
        layout = branch_layout(rows, {r["id"]: section(r, r["section"]) for r in rows})
        edge = np.vstack([layout["guides_mm"][1], layout["forks"][1]["guides_mm"][1]])
        slope = np.diff(edge[:, 0]) / -np.diff(edge[:, 2])
        self.assertLess(np.abs(np.diff(slope)).max(), 0.04)

    def test_follow_restore_and_conflicts(self):
        first = self.run_axes("edit", if_rev=7, if_axes_rev=0, axes=self.axes)
        self.assertEqual(first["counts"]["branches"], 4)
        now = self.run_axes("get", samples=True)
        before = {r["id"]: r for r in now["curves"]}
        self.assertEqual(before["branch"]["controls"][0], [3, 1, 55])
        self.assertEqual(before["branch~"]["controls"][0], [-3, 1, 55])
        changed = self.run_axes(
            "preview",
            if_rev=7,
            if_axes_rev=1,
            samples=True,
            axes=[{"id": "main", "points": [[1, 1, 84], [9, 1, 55], [4, 1, 16]]}],
            isolate=["branch"],
        )
        after = {r["id"]: r for r in changed["curves"]}
        self.assertEqual(after["branch"]["controls"][0], [9, 1, 55])
        self.assertEqual(after["branch"]["controls"][-1], [-3, 1, 39])
        self.assertNotEqual(after["tip"]["controls"], before["tip"]["controls"])
        self.assertNotIn('data-id="main"', changed["plots"]["front"])
        self.assertEqual(self.run_axes("get")["axes_rev"], 1)
        for rev, ix in ((7, 0), (6, 1)):
            with self.assertRaises(Problem) as err:
                self.run_axes("edit", if_rev=rev, if_axes_rev=ix, remove=["branch"])
            self.assertEqual(err.exception.code, "stale")
        with self.assertRaises(Problem):
            self.run_axes(
                "edit",
                if_rev=7,
                if_axes_rev=1,
                axes=[{"id": "main", "parent": "tip", "at": 0.4}],
            )
        with self.assertRaises(Problem):
            self.run_axes(
                "edit",
                if_rev=7,
                if_axes_rev=1,
                axes=[{"id": "main", "points": [[0, 0, 1], [0, 0, 0]]}],
            )
        result = self.run_axes("edit", if_rev=7, if_axes_rev=1, remove=["branch"])
        self.assertEqual(result["counts"]["branches"], 0)
        self.run_axes("edit", if_rev=7, if_axes_rev=2, restore=1)
        restored = self.run_axes("get")
        self.assertEqual(restored["axes_rev"], 3)
        self.assertEqual(restored["draft"], now["draft"])
        self.assertEqual(self.session.project.head, 7)

    def test_designer_and_mcp_share_back_orientation(self):
        work = Workspace()
        work.db = self.session.project
        work.current = {"rev": 7}
        frame = {"origin": [300, 300], "pixelsPerMm": 2}
        work.handle(
            "/api/edit_hair_axes",
            {
                "session": work.session,
                "if_rev": 7,
                "if_axes_rev": 0,
                "backFrame": frame,
                "axes": [
                    {
                        "id": "rear",
                        "back": [[304, 180, 55], [308, 300, 96], [340, 402, 89]],
                    }
                ],
            },
        )
        one = self.run_axes("get", samples=True)
        self.assertEqual(one["curves"][0]["controls"][0], [-2, 55, 60])
        out = work.handle(
            "/api/preview_hair_axes",
            {
                "session": work.session,
                "if_rev": 7,
                "if_axes_rev": 1,
                "views": ["back"],
                "samples": True,
                "axes": [
                    {
                        "id": "child",
                        "parent": "rear",
                        "node": 1,
                        "back": [[360, 392, 90]],
                    }
                ],
            },
        )
        self.assertEqual(out["curves"][1]["controls"], [[-4, 96, 0], [-30, 90, -46]])
        self.assertIn('data-view="back"', out["plots"]["back"])
        self.assertEqual(len(self.run_axes("get")["draft"]["axes"]), 1)
