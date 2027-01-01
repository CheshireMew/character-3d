"""Layer, nape and outer-loop guides on the shared head envelope."""

from math import cos, pi, radians, sin

import numpy as np

from .curves import loop, spline
from .flow import curtain, rear_lock, side_arc
from .geometry import arc, ease
from .parameters import finite


def layers(cut):
    # Layered half-capes. Root placement follows a sagittal part line, the
    # broad side follows the skull, the last arc is free to curl in any plane.
    if cut.groups:
        from .bundles import build

        cut.result.update(build(cut.head, cut.cfg))
        has_flank = any(b.get("yaw") for b in cut.groups["bands"].values())
        guided_sides = {1 if b["spine"][0][0] < 0 else -1 for b in cut.groups["bands"].values() if b.get("parent")}
    for layer in range(cut.cfg["layers"]):
        amount = cut.cfg["count"]
        tier = layer / max(1, cut.cfg["layers"] - 1)
        outer = layer == cut.cfg["layers"] - 1 and cut.cfg["layers"] > 1
        start = 63 + 1 * tier
        step = (360 - 2 * start) / amount
        for j in range(amount):
            k = f"{'V' if outer else 'U'}{layer + 1}.{j + 1:02}"
            opt = cut.overrides.get(k, {})
            sign = 1 if j < amount / 2 else -1
            a, b, d, g, l, e = cut.jitter(10 + layer, min(j, amount - 1 - j), sign)
            az = start + (j + 0.5 + 0.32 * (layer % 2 - 0.5) + 0.18 * a) * step
            ang = radians(az)
            az_abs = min(az, 360 - az)
            if cut.groups and outer and az_abs > 111:
                continue
            radial = np.array([sin(ang), -cos(ang), 0.0])
            axis = np.array([cos(ang), sin(ang), 0.0])
            f = (az_abs - start) / (180 - start)
            back = ease((az_abs - 114) / 58)
            ry2 = cut.ry * (1.23 + 0.10 * tier)
            rx2 = cut.side - 13 * (1 - tier) + 5 * d
            fall = np.array([rx2 * radial[0], ry2 * radial[1], 0.0])
            crown_y = cut.root_y + (cut.ry * 0.94) * f
            lift = cut.top - 9 * (1 - tier) + 2 * a
            # Separate the upper veil from the dyed underlayer.
            base = cut.bottom - cut.cfg["length_offset_mm"] + 4 + cut.options["cut_variation_mm"] * g
            at_ear = 1 - ease((az_abs - 65) / 32)
            tip_height = (
                base
                + (cut.options["undercut_mm"] + (13 if cut.dress else 22) * b if outer else tier * 6)
                + 11 * (1 - back)
                - 5 * back
            )
            if not outer:
                tip_height += cut.options["center_raise_mm"] * ease((az_abs - 146) / 30)
            radius = finite(
                opt.get("curl_radius_mm", cut.cfg["curl_radius_mm"] * (0.91 + 0.23 * l)), k + ".radius", 1, 200
            )
            turn = finite(
                opt.get(
                    "curl_angle_deg",
                    float(
                        cut.cfg["curl_angle_deg"] * (0.88 + 0.18 * b) * (1 - (0.43 if outer else 0.21) * at_ear)
                    ),
                ),
                k + ".angle",
                -210,
                210,
            )
            off = finite(opt.get("length_offset_mm", cut.cfg["length_offset_mm"]), k + ".length", -150, 800)
            tip_height += cut.cfg["length_offset_mm"] - off
            root = np.array(
                [
                    cut.part + sign * cut.options["crown_divide_mm"] * 0.2,
                    crown_y,
                    lift - cut.options["root_lift_mm"] - 0.33 * cut.rz * (1 - f) ** 3 - 0.13 * cut.rz * f**4,
                ]
            )
            summit = np.array(
                [
                    0.20 * fall[0] + sign * 7 + cut.part,
                    crown_y * 0.77 + fall[1] * 0.17,
                    lift - 3 - 0.19 * cut.rz * (1 - f) ** 3 - 0.13 * cut.rz * f**4,
                ]
            )
            kind = "veil" if outer else "under"
            if cut.dress:
                p, axis, width = curtain(
                    cut.cfg,
                    tier,
                    outer,
                    cut.top,
                    cut.side,
                    (cut.rx, cut.ry, cut.rz),
                    root,
                    summit,
                    az,
                    start,
                    step,
                    sign,
                    tip_height,
                    radius,
                    turn,
                    (a, b, d, g, l, e),
                )
            else:
                z = tip_height + radius * sin(radians(min(abs(turn), 90)))
                splay = (
                    cut.options["tail_splay_mm"] * (0.8 + 0.22 * a) + (1 - tier) * cut.options["tip_fan_mm"] * e
                )
                # Sweep the profile toward the part at the back. Locks near the
                # ear instead turn toward the cheek. Their lower third is never
                # connected by a horizontal shelf.
                toward_back = ease((az_abs - 65) / 63)
                shift = sign * (
                    cut.options["back_sweep_mm"] * (0.23 + 0.65 * tier) * back
                    - cut.options["tier_sweep_mm"] * (1 - toward_back) * (0.46 + 0.56 * tier) * (1 - 0.66 * at_ear)
                )
                upper = np.array(
                    [
                        fall[0] * 0.61 + cut.part * 0.5,
                        crown_y * 0.31 + fall[1] * 0.63,
                        lift * (0.75 + 0.015 * f) - cut.rz * 0.11 * (1 - f) ** 3,
                    ]
                )
                shoulder = fall * 0.89 + [0, 0, lift * 0.425]
                bow = cut.options["bow_mm"] * (0.4 + 0.55 * d)
                roll_back = sign * (1 - back) * cut.options["curl_sweep_mm"] * (1 + 0.29 * e) * (1 - 0.6 * at_ear)
                lip = fall + radial * splay + axis * (shift + 9 * d + sign * at_ear * 10) + [0, 0, z]
                sweep = fall + radial * (0.53 * splay + bow) + axis * (roll_back * 0.85 + 0.12 * shift + 5 * d)
                sweep[2] = 0.31 * z + 0.27 * lift * 0.425
                shoulder += axis * (0.38 * roll_back)
                lead = lip + axis * (roll_back * 0.4 - 0.32 * shift)
                lead[2] = 0.70 * z + 0.30 * sweep[2]
                lead += radial * (0.21 * splay + 0.48 * bow)
                nodes = [root, summit, upper, shoulder, sweep, lead, lip]
                p = spline(nodes)
                inward = -radial * 0.81 + axis * sign * ((2 * toward_back - 1) * 0.66 + 0.53 * b + at_ear * 0.37)
                p = loop(p, radius, turn, inward)
                width = (rx2 + ry2) * 0.5 * radians(step) * ((1.73 if outer else 1.98) + 0.29 * a)
            cut.add(
                k,
                kind,
                cut.clear_profile(p, width) if at_ear > 0.3 else p,
                axis,
                width,
                10 + 2.4 * d,
                -sign * ((19 + 7 * e) if cut.dress else (14 + 17 * e)),
                axis,
            )
            cut.result[k].update(curl_radius_mm=radius, curl_angle_deg=turn, length_offset_mm=off)
            if cut.groups:
                rank = min(j, amount - 1 - j)
                release = cut.groups["side_release_mm"]
                if (
                    release
                    and sign not in guided_sides
                    and ((outer and (rank == 1 or rank == 4 and not has_flank)) or (not outer and rank == 3))
                ):
                    # This is a local split of a wide side lock. It follows
                    # its parent back into the bob instead of crossing the skull.
                    q = release * (0.59 if rank == 1 else 0.82 if outer else 1.04)
                    delta = 9.0 if rank == 1 else -7.0
                    child = k + ".split"
                    cut.attach(
                        child, k, 0.39, 0.18 * sign, [0, 0, 0], 1.44, 1.67, sign * (49 if outer else 37), kind
                    )
                    drop = 3 if rank == 1 else -6 if outer else -4
                    cut.result[child]["offset"] = [
                        [0, 0, 0, 0],
                        [0.2, sign * q * 0.045, 0, 0],
                        [0.46, sign * q * 0.48, delta, 6],
                        [0.69, sign * q, 1.1 * delta, drop],
                        [0.84, sign * q * 0.79, delta, drop - 3],
                        [1, sign * 2, 0, 8],
                    ]
                if not outer and (rank % 3 != 1 or back > 0.8):
                    continue
            for m in range(cut.cfg["accents"]):
                if cut.dress:
                    # Always leave the branch on the air side of the layer.
                    # With a downward tangent cross(tangent,width) points out.
                    lift = cut.dress["fork_lift_mm"]
                    branch = f"{k}.d{m + 1}"
                    offset = (
                        axis * sign * (6 + 5 * a) * (-1) ** m
                        + radial * (lift + 3 * b)
                        + [0, 0, -cut.options["curl_drop_mm"] + 4 * e]
                    )
                    cut.attach(
                        branch,
                        k,
                        0.30 + 0.11 * m + 0.04 * d,
                        sign * (0.54 + 0.12 * b),
                        offset,
                        0.39 + 0.17 * abs(a),
                        0.55,
                        -sign * 5,
                        kind,
                    )
                    if not outer:
                        # Separate the rolled edges vertically. Alternate a soft
                        # outer curl with a shorter split tucked into the lining.
                        rank = min(j, amount - 1 - j)
                        pitch = cut.dress["curl_fork_spacing_mm"]
                        exposed = (rank + m) % 3 == 1
                        reveal = 0.35 if exposed else -(0.68 + 0.09 * a)
                        cut.result[branch]["tip_offset_mm"][2] -= pitch * reveal
                        gain = cut.dress["curl_fork_scale"] if exposed else 1.0
                        cut.result[branch]["width_scale"] *= gain
                        cut.result[branch]["thickness_scale"] *= gain
                        split = 0.64 - 0.49 * back
                        outward = radial * (9 + 4 * a) * split
                        cut.result[branch]["offset"] = [
                            [0, 0, 0, 0],
                            [0.27, 0, 0, 0],
                            [0.68, *outward[:2], -3 * split],
                            [0.86, *(outward * 0.6)[:2], -7 * split],
                            [1, 0, 0, 4 * split],
                        ]
                    continue
                offset = (
                    axis * sign * (15 + 8 * a) * (1 if m % 2 == 0 else -1)
                    + radial * (13 + 7 * b)
                    + [0, 0, -cut.options["curl_drop_mm"] + 6 * e]
                )
                cut.attach(
                    f"{k}.d{m + 1}",
                    k,
                    0.29 + 0.11 * m + 0.06 * d,
                    sign * (0.48 + 0.19 * b),
                    offset,
                    0.59 + 0.18 * abs(a),
                    0.85,
                    -sign * 12,
                    kind,
                )


def nape(cut):
    # Shorter concave inner shell. The nape follows the neck below the jaw.
    # Its own width and cut line are independent of the exposed curled ends.
    for j in range(cut.cfg["nape"]):
        n = cut.cfg["nape"]
        sign = 1 if j < n / 2 else -1
        a, b, d, g, e, _ = cut.jitter(3, min(j, n - 1 - j), sign)
        yaw = radians(
            (78 + 204 * (j + 0.5 + 0.11 * d) / n) if cut.dress else (69 + 222 * (j + 0.5 + 0.11 * d) / n)
        )
        radial = np.array([sin(yaw), -cos(yaw), 0])
        axis = np.array([cos(yaw), sin(yaw), 0])
        radius = cut.rx + (cut.side - cut.rx) * 0.43
        r = radial * np.array([radius, radius * 1.10, 0])
        bottom_z = (
            cut.bottom
            - cut.cfg["length_offset_mm"]
            + cut.options["nape_raise_mm"]
            + cut.options["cut_variation_mm"] * 0.55 * g
        )
        bottom_z += cut.options["center_raise_mm"] * ease(1 - abs(yaw - pi) / 0.55)
        tuck = sign * (19 + 9 * b)
        arc_dir = axis * (-tuck if abs(yaw - pi) > 1 else 0.4 * tuck)
        path = spline(
            [
                r * 0.69 + [0, 0, cut.rz * 0.96],
                r + [0, 0, cut.rz * 0.42],
                r * 1.04 + [0, 0, cut.eye - 14],
                r * 0.98 + arc_dir * 0.32 + [0, 0, bottom_z + 30],
                r * 0.80 + arc_dir + [0, 0, bottom_z + 6],
                r * 0.65 + 1.55 * arc_dir + [0, 0, bottom_z],
            ]
        )
        if cut.dress:
            path -= radial * (cut.dress["tier_spacing_mm"] * 0.61 * ease((arc(path) - 0.25) / 0.40))[:, None]
            if cut.groups:
                # The short nape support must turn in with the coloured
                # lining. Otherwise it peeks out through the ends of the bob.
                rear = ease((0.96 - abs(yaw - pi)) / 0.69)
                recess = cut.groups["liner_inset_mm"] + 0.54 * cut.groups["nape_tuck_mm"]
                path -= radial * (recess * rear * ease((36 - path[:, 2]) / 117))[:, None]
        cut.add(
            f"N{j + 1:02}",
            "nape",
            cut.clear_profile(path, 44),
            axis,
            radius * radians(222 / n) * 2.2 * cut.options["nape_fill"],
            13 + 2 * d,
            sign * (21 if cut.dress else 8),
            axis,
        )


def rear_veil(cut):
    # Rear veil: a family of drawn arcs on an elliptic section. The tip crosses
    # the center plane, but its depth still tracks the curved back of the head.
    for sign, half in [(-1, "L"), (1, "R")]:
        for j in range(cut.options["back_pairs"]):
            f = j / max(1, cut.options["back_pairs"] - 1)
            a, b, e, g, _, _ = cut.jitter(7, j, sign)
            k = f"D.{half}{j + 1}"
            if cut.dress:
                p = rear_lock(
                    cut.cfg,
                    sign,
                    j,
                    cut.eye,
                    cut.part,
                    cut.side,
                    cut.ry,
                    cut.rz,
                    cut.top,
                    (a, b, e, g, 0.0, 0.0),
                )
            else:
                x = (0.34 + 0.50 * f) * cut.side
                reach = cut.options["back_cross_mm"] * (1 - f) - 0.17 * cut.rx * f + 8 * e
                z = cut.eye - 9 - f * 45 + 9 * a + 8 * sign
                depth = cut.ry * 1.33 + 3 + 0.5 * cut.options["tail_splay_mm"] + 1 * sign + 3 * g

                def point(fraction, height, scale):
                    xx = fraction * x
                    return [
                        sign * xx,
                        scale * depth * np.sqrt(max(0.08, 1 - (xx / (cut.side * 1.07)) ** 2)),
                        height,
                    ]

                p = spline(
                    [
                        [cut.part, cut.ry * 0.28, cut.top - 24],
                        point(0.34, cut.top - 33, 0.48),
                        point(0.76, cut.top * (0.56 - 0.13 * f), 0.77),
                        point(1.0, cut.rz * 0.34, 0.975),
                        point(0.77, 0.50 * z + cut.rz * 0.16, 1.025),
                        point(0.37, 0.90 * z, 1.075),
                        point(-reach / x, z + (f - 0.6) * 14, 1.015),
                    ]
                )
            cut.add(k, "lace", p, [1, 0, 0], 12 + 10 * f + 3 * b, 4 + 1.2 * f, -sign * 11, [1, -sign * 0.36, 0])
            if cut.cfg["accents"]:
                cut.attach(
                    k + ".edge",
                    k,
                    0.31,
                    sign * 0.72,
                    [-sign * 9, (-2 if cut.dress else 4), -7],
                    0.41,
                    0.65,
                    sign * 10,
                    "lace",
                )


def outer_loops(cut):
    # Separate outer loops with an open space between each loop and the silhouette.
    for j in range(cut.cfg["wisps"]):
        sign = (-1) ** j
        idx = j // 2
        a, b, d, g, e, f = cut.jitter(4, idx, sign)
        pos = idx / max(1, (cut.cfg["wisps"] - 1) // 2)
        az = radians(sign * (68 + 88 * pos + 3 * a))
        radial = np.array([sin(az), -cos(az), 0.0])
        root = np.array([sign * cut.rx * 0.52, -cut.ry * 0.38, cut.top * 0.74])
        if cut.dress and idx in (1, 2):
            q = side_arc(cut.cfg, root, sign, cut.side, cut.ry, cut.rz, cut.eye, idx, (a, b, d, g, e, f))
        else:
            reach = cut.side + cut.options["loop_reach_mm"] * (1.10 - 0.37 * pos + 0.29 * b)
            h = cut.eye - 4 - pos * 34 + 15 * d + cut.options["loop_lift_mm"] * (1 - pos)
            if idx % 2:
                h -= 20
            zmid = h + 42 + 10 * e
            outside = np.array([sign * reach, cut.ry * radial[1], h])
            sweep = np.array([sign * (reach - 26 - 8 * g), 0.94 * cut.ry * radial[1], zmid])
            shoulder = cut.side - 5 + 9 * b - 16 * pos
            guide = spline(
                [
                    root,
                    [sign * cut.rx * 0.94, -cut.ry * 0.53 + 79 * pos, cut.rz * 0.91],
                    [sign * shoulder, cut.ry * radial[1] * 0.59 - 18 * (1 - pos), max(cut.rz * 0.47, zmid + 28)],
                    sweep,
                    outside + [sign * (-8 + 2 * g), -6 * a, 21],
                    outside,
                ]
            )
            rad = 26 + 5 * b
            q = loop(
                guide, rad, (0.89 + 0.12 * d) * cut.options["loop_turn_deg"], np.array([-sign, 0.55 * a, 0.0])
            )
        name = f"W{j + 1:02}"
        aim = [1, sign * 0.85, 0] if cut.dress and idx in (1, 2) else [1, 0, 0]
        cut.add(
            name,
            "loop",
            cut.clear_profile(q, 6),
            [sign, 0, 0],
            cut.options["wisps_width_mm"] * (1 + 0.6 * g),
            2.5,
            12 * f,
            aim,
        )
        if cut.cfg["accents"] and idx % 2 == 0:
            cut.attach(name + ".line", name, 0.18, sign * 0.85, [sign * 5, -2, -8], 0.28, 0.40, 0, "loop")
            if name + ".line" in cut.result:
                cut.result[name + ".line"]["offset"] = [
                    [0, 0, 0, 0],
                    [0.10, 0, 0, 0],
                    [0.42, sign * 12, -5, 10],
                    [0.75, sign * 4, -2, 2],
                    [1, 0, 0, 0],
                ]
