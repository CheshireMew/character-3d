"""Fringe, temple and forelock guides around the shared eye window."""

from math import cos, radians, sin

import numpy as np

from .curves import loop, spline
from .geometry import arc, ease


def fringe(cut):
    # The eye window and crossing are two independent design quantities. The
    # fringe fans from a low shared part and then sweeps back towards the nose.
    if cut.cfg["bangs"] != "none":
        if cut.atlas:
            # A short inner lock spans the part between the two crown fans.
            # Keep it below the peaks so the part remains readable from above.
            bridge = spline(
                [
                    [cut.part, cut.ry * 0.22, cut.top - 36],
                    [cut.part, cut.ry * 0.10, cut.top - 32],
                    [cut.part, -cut.ry * 0.24, cut.top - 32],
                    [cut.part, -cut.ry * 0.55, cut.root_z - 12],
                    [cut.part, -cut.ry * 0.77, cut.root_z - 32],
                ]
            )
            if any(b.get("zone") == "pair" for b in cut.dress["flow"]["bands"].values()):
                bridge = spline(
                    [
                        [cut.part, cut.ry * 0.72, cut.top - 54],
                        [cut.part, cut.ry * 0.54, cut.top - 43],
                        [cut.part, cut.ry * 0.31, cut.top - 34],
                        [cut.part, cut.ry * 0.07, cut.top - 29],
                        [cut.part, -cut.ry * 0.15, cut.top - 31],
                        [cut.part, -cut.ry * 0.49, cut.root_z - 11],
                        [cut.part, -cut.ry * 0.77, cut.root_z - 32],
                    ]
                )
                cut.add("P.crown", "lining", bridge, [1, 0, 0], 0.20 * cut.rx, 8.0)
            else:
                cut.add("P.crown", "lining", bridge, [1, 0, 0], 0.23 * cut.rx, 7.0)
        for sign, half in [(-1, "L"), (1, "R")]:
            front = sign == 1
            sweep = cut.options["sweep_mm"]
            depth = cut.fore + (4.0 if front else -3.5)
            width = cut.spacing * 0.84
            cross = cut.options["cross_mm"] if cut.cfg["bangs"] == "sweep" else -cut.spacing * 0.27
            if cut.atlas and cut.cfg["bangs"] == "sweep":
                target = abs(cut.atlas["fringe"][int(front)][0]) * (cut.top - cut.bottom)
                cross = 0.45 * cross + 0.55 * np.clip(target, 0.22 * cut.spacing, 0.50 * cut.spacing)
            peak = cut.spacing * 0.35
            zs = cut.eye + (1 if front else 4)
            if cut.dress:
                zs += 2.4 if front else 1.8
            k = "A." + half
            path = spline(
                [
                    [cut.part, cut.root_y, cut.root_z],
                    [cut.part + sign * 0.32 * peak, -cut.fore * 0.77, cut.root_z - 10],
                    [sign * 0.73 * peak, -depth * 0.95, cut.rz * 0.65],
                    [sign * peak, -depth, cut.rz * 0.26],
                    [sign * 0.63 * peak + sweep, -depth + 1, cut.eye + 36],
                    [
                        sweep - sign * cross * (0.24 if cut.dress else 0.34),
                        -depth + 5,
                        cut.eye + (8.3 if cut.dress else 12),
                    ],
                    [sweep - sign * cross, -depth + 13, zs],
                ]
            )
            cut.add(k, "fringe", path, [1.0, 0.0, 0.0], width, 8.0, -sign * 5)
            for m in range(cut.cfg["accents"]):
                delta = [sign * (7 + 6 * m), -4 - m, -4 + 6 * m]
                if cut.dress:
                    delta = [sign * (7 + 6 * m), (-5 if front else 1) - m, (-4.8 if front else -0.5) + 4 * m]
                cut.attach(
                    f"{k}.{m + 1}",
                    k,
                    0.26 + 0.11 * m,
                    sign * (0.67 - 0.34 * m),
                    delta,
                    0.45,
                    0.55,
                    sign * 6,
                    "fringe",
                )
            # Narrow strands at the edges split from the main fan, revealing the brow.
            gap = cut.options["opening_mm"]
            flank = cut.spacing - gap * 0.63
            edges = (cut.cfg["fringe_count"] + int(front)) // 2 - 1
            for j in range(edges):
                a, b, e, g, _, _ = cut.jitter(1, j, sign)
                f = (j + 0.5) / edges
                x = flank + (19 if cut.dress else 14) * (f - 0.5) + 2 * a
                y = cut.fore - 4 + 3 * g - (12 * f if cut.dress else 0)
                tip = sign * (x - 13 + 8 * f) + sweep * 0.5
                tip_z = cut.eye + 2 + 13 * f + 3 * e
                for iris in cut.head.get("eyes", {}).values():
                    dx = (tip - iris["center"][0] + cut.center[0]) / (iris["radii"][0] + 3)
                    if abs(dx) < 1:
                        tip_z = max(
                            tip_z,
                            iris["center"][2] - cut.center[2] + (iris["radii"][1] + 2) * np.sqrt(1 - dx * dx),
                        )
                path = spline(
                    [
                        [cut.part, cut.root_y + 6, cut.root_z + 1],
                        [cut.part + sign * x * 0.42, -cut.fore * 0.77, cut.root_z - 6],
                        [sign * x * 0.9, -y * 0.96, cut.rz * 0.66],
                        [sign * x, -y, cut.rz * 0.21],
                        [sign * x, -y + 4, cut.eye + 27],
                        [tip, -y + 10, tip_z],
                    ]
                )
                cut.add(
                    f"A.{half}.edge{j + 1}",
                    "fringe",
                    path,
                    [1.0, 0.0, 0.0],
                    (18 + 2 * b) * min(1.0, 2.3 / edges),
                    6.0,
                    -sign * 10,
                )
            width = cut.rx * 0.49
            x = cut.spacing + gap * 0.63
            path = spline(
                [
                    [cut.part, cut.root_y, cut.root_z + 4],
                    [cut.part + sign * 0.33 * x, -cut.fore * 0.69, cut.root_z + 1],
                    [sign * 0.72 * x, -cut.fore * 0.86, cut.rz * 0.83],
                    [sign * x, -cut.fore * 0.91, cut.rz * 0.39],
                    [sign * (x + 6), -cut.fore * 0.85, cut.eye + 42],
                    [sign * (cut.spacing + 31), -cut.fore * 0.65, cut.eye + 18],
                ]
            )
            k = "T." + half
            cut.add(
                k,
                "temple",
                cut.clear_profile(path, width),
                [1.0, sign * 0.7, 0.0],
                width,
                10.0,
                -sign * 7,
                [1.0, sign * 0.46, 0.0],
            )
            cut.attach(k + ".split", k, 0.19, -sign * 0.77, [-sign * 12, -23, 3], 0.53, 0.67, sign * 8, "temple")
            cut.result[k + ".split"].update(fit=True, clearance_mm=cut.cfg["clearance_mm"] * 0.6)
            cut.attach(k + ".edge", k, 0.27, sign * 0.66, [sign * 7, 0, -15], 0.52, 0.68, -sign * 10, "temple")
            if cut.atlas:
                # Only height is invariant under the yaw of a three-quarter
                # portrait. Keep the eye clearance and depth of the temple.
                z_tip = cut.top - cut.atlas["crest"][0][1] * (cut.top - cut.bottom)
                rise = np.clip(z_tip - path[-1, 2], -8, 11)
                cut.result[k]["offset"] = [[0, 0, 0, 0], [0.55, 0, 0, 0], [1, -sign * 3, -1, 0.55 * rise]]
                cut.result[k + ".edge"]["tip_offset_mm"] = [
                    sign * 8,
                    2,
                    np.clip(
                        cut.top - cut.atlas["crest"][1][1] * (cut.top - cut.bottom) - path[-1, 2] - 0.55 * rise,
                        -18,
                        -8,
                    ),
                ]
                if sign < 0:
                    # The fine return crosses the near temple, not the eye.
                    cut.attach(k + ".arc", k, 0.18, 0.29, [18, -10, 13], 0.35, 0.39, 8, "thread")
                    cut.result[k + ".arc"].update(fit=True, keep_front=True)
                    cut.result[k + ".arc"]["offset"] = [
                        [0, 0, 0, 0],
                        [0.18, 0.4, -3, 0],
                        [0.51, -5, -7, 2],
                        [0.78, -3, -12, 3],
                        [1, 1, -21, -4],
                    ]
            # A shorter foundation following the upper hairline covers the gaps
            # between the crown, temple and fringe without closing the brow.
            if cut.options["lining_mm"]:
                p = spline(
                    [
                        [cut.part, cut.root_y + 5, cut.root_z - 1],
                        [sign * 0.39 * cut.rx, -cut.fore * 0.60, cut.root_z - 4],
                        [sign * 0.62 * cut.rx, -cut.fore * 0.76, cut.rz * 0.72],
                        [sign * 0.75 * cut.rx, -cut.fore * 0.78, cut.rz * 0.39],
                        [sign * 0.82 * cut.rx, -cut.fore * 0.69, cut.eye + 6],
                    ]
                )
                cut.add(
                    "B." + half,
                    "lining",
                    cut.clear_profile(p, width),
                    [1, sign * 0.9, 0],
                    width + cut.options["lining_mm"],
                    13.0,
                    0,
                    [1, sign * 0.56, 0],
                )
        # Fine surface strands have independent depth and an eye-relative end.
        for m in range(cut.options["tendrils"]):
            side_sign = (-1) ** m
            scale = 1 - 0.06 * m
            drift = side_sign * cut.spacing * scale
            y = cut.fore + 11 + 1.1 * m
            p = spline(
                [
                    [cut.part, cut.root_y - 3, cut.root_z],
                    [cut.part + 0.24 * drift, -cut.fore * 0.94, cut.rz * 0.88],
                    [cut.part + 0.38 * drift, -y, cut.rz * 0.48],
                    [cut.part + 0.21 * drift, -y - 2, cut.eye + 65 + 4 * m],
                    [cut.part - 0.16 * drift, -y, cut.eye + 45 + 4 * m],
                    [cut.part - 0.60 * drift, -y + 4, cut.eye + 39 + 4 * m],
                ]
            )
            cut.add(
                "A.arc" if not m else f"A.arc{m + 1}",
                "thread",
                p,
                [1, 0, 0],
                cut.options["part_arc_mm"] / (1 + 1.6 * m),
                2.2,
            )


def temples(cut):
    # The framing tiers are tangent-continuous arcs. Each tier inherits its
    # eye and cheek reference heights from the selected head.
    for sign, half in [(-1, "L"), (1, "R")]:
        for j in range(cut.options["cheek_tiers"]):
            a, b, d, g, _, _ = cut.jitter(2, j, sign)
            f = j / max(1, cut.options["cheek_tiers"] - 1)
            x = cut.rx * (0.87 + 0.21 * f) + 3 * b
            target = cut.eye - 31 - cut.options["cheek_step_mm"] * j + 4 * a + sign * 1.4
            tip = cut.options["cheek_reach_mm"] + 6 * f + 2 * g
            if cut.atlas:
                marks = cut.atlas["cheek"]
                u, vv = marks[min(2 * j + int(sign == 1), len(marks) - 1)]
                target = 0.55 * target + 0.45 * np.clip(
                    cut.top - vv * (cut.top - cut.bottom), cut.bottom + 8, cut.eye - 21
                )
                if j == 0:
                    target = 0.60 * target + 0.40 * np.clip(
                        cut.top - cut.atlas["crest"][2][1] * (cut.top - cut.bottom),
                        cut.eye - 44,
                        cut.eye - 22,
                    )
                tip = 0.61 * tip + 0.39 * np.clip(abs(u) * (cut.top - cut.bottom), 0.38 * cut.rx, 0.65 * cut.rx)
            swing = radians(cut.options["cheek_turn_deg"] + 5 * d)
            rad = max(3.0, (x - tip) / (1 - cos(swing) + 0.05))
            rad = min(rad, 0.46 * cut.rz)
            depth = cut.ry * (0.70 - 0.29 * f) + cut.options["temple_depth_mm"]
            z0 = target + rad * sin(swing)
            p = spline(
                [
                    [cut.part, cut.root_y + 16 * j, cut.root_z + 5 + 6 * j],
                    [cut.part + sign * cut.rx * 0.31, cut.root_y - 16 + 13 * j, cut.root_z + 14 + 5 * j],
                    [sign * cut.rx * 0.69, -depth * 0.78 - 25, cut.rz * 0.90 + 4 * j],
                    [sign * x * 0.94, -depth - 4, cut.rz * 0.42],
                    [sign * x, -depth, z0 + 11],
                    [sign * x, -depth, z0],
                ]
            )
            # The inner edge of the lock sits nearer the face than the upper edge.
            p = loop(p, rad, np.degrees(swing), np.array([-sign, -0.20 - 0.41 * f, 0.0]))
            if cut.atlas:
                # Settle each tier under its neighbour at the part. A lifted
                # cheek root otherwise stands clear of the crown in profile.
                p[:, 2] -= (4 + 5 * f) * np.exp(-0.5 * ((arc(p) - 0.106) / 0.078) ** 2)
            p = cut.clear_profile(p, 0.42 * cut.rx)
            if cut.dress:
                p[:, 1] += ease((arc(p) - 0.31) / 0.36) * j * cut.dress["tier_spacing_mm"] * 0.61
            # The bottom hook must not project beyond the nose in profile.
            # Keep the cheek endpoint close to the face even if a tier is taller.
            y_goal = cut.eye_front - cut.options["jaw_depth_mm"] + f * cut.rx * 0.19
            p[:, 1] += ease((arc(p) - 0.67) / 0.33) * (y_goal - p[-1, 1])
            if cut.dress:
                p[:, 0] -= sign * ease((arc(p) - 0.66) / 0.34) * (2 + 4 * f)
            width = (0.34 + 0.06 * f) * cut.rx
            k = f"C.{half}{j + 1}"
            cut.add(
                k,
                "cheek",
                p,
                [1, sign * 0.72, -0.2],
                width,
                10.0 - 2 * f,
                -sign * (2 + f * 6),
                [1, sign * 0.57, 0],
            )
            if cut.cfg["accents"]:
                q = cut.options["cheek_fork_mm"]
                cut.attach(
                    k + ".fine",
                    k,
                    0.39,
                    sign * 0.73,
                    [sign * (6 + 3 * a), -4, -q + g * 5],
                    0.61,
                    0.8,
                    sign * 9,
                    "cheek",
                )


def forelock(cut):
    # A single large forelock. The size and direction are independent of the cap.
    if cut.cfg["ahoge"]:
        # Begin inside the parted crown, at the same height as the lowest root
        # at this longitude. The full ellipse preserves a downward-facing tip.
        embed = cut.options["root_lift_mm"] + cut.rz * 0.07
        origin = np.array([cut.part, -cut.ry * 0.14, cut.top - embed])
        d = cut.options["tuft_direction"]
        s = cut.options["tuft_span_mm"] * 0.5
        h = cut.options["tuft_height_mm"]
        angles = np.linspace(-1.84, -6.66 if cut.dress else -6.405, 181)
        t = (1 + np.sin(angles)) * 0.5
        x = s * (np.cos(angles) - 0.07 + 0.88 * (1 - t) ** 3)
        if cut.dress:
            x -= s * 0.88 * (1 - t) ** 3 * ease((-angles - 3.30) / 1.7)
        depth = x * 0.86
        if cut.atlas:
            depth = x * 0.44 + (h * 0.24) * t - 0.19 * cut.ry * ease((-angles - 5.18) / 1.44)
        p = np.stack((d * x, depth, (h + embed) * t), 1)
        if cut.atlas:
            # Start inside the parting, then join the rising tangent of
            # the arc. The curl may otherwise hover just clear of the cap.
            a = ease(arc(p) / 0.215)
            p[:, 0] *= 0.12 + 0.88 * a
            p[:, 1] *= 0.32 + 0.68 * a
            p[:, 2] -= (1 - a) * (33 - embed)
        cut.add("F01", "tuft", p + origin, [0, 0, 1], cut.options["tuft_width_mm"], 11.0, -6.0, [1.0, 0.23, 1.0])
        if cut.cfg["accents"]:
            cut.attach("F01.rim", "F01", 0.12, -0.86, [0.9, -1.0, 0.0], 0.15, 0.19, kind="thread")
            if "F01.rim" in cut.result:
                cut.result["F01.rim"]["bend"] = [[0, 0, 0], [0.34, -4.0, 0], [0.68, -1.6, 0], [1, 0, 0]]
