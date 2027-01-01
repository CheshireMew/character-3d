"""Linked bob controls in the Designer head frame.

Choose a family of compatible partings, tiers and subsidiary tips before
building the cage. Length and volume then move neighbouring layers together.
"""

from dataclasses import replace
from random import Random

import numpy as np

from .designer_axis_cut import Cut, fork, parameters
from .designer_axis_flow import scalar
from .designer_bob_shape import Outline, Shape
from .validation import Problem, fields, require

FRINGES = ("cross", "sweep", "curtain")
SHAPES = ("layered", "airy", "sleek")
CONTROLS = ("length", "volume", "curl", "tuft", "nape", "flare", "air", "bias", "weave",
            "relief", "stagger", "sweepBack", "roundHem")


def settings(delta, old=None):
    fields(delta, "seed fringe direction shape " + " ".join(CONTROLS))
    seed = delta.get("seed")
    require(
        "seed" not in delta or type(seed) is int and 0 <= seed < 2**31,
        "seed 需要非负的 31 位整数",
    )
    if seed is not None:
        rng = Random(seed)
        spec = {
            "seed": seed,
            "fringe": FRINGES[seed % len(FRINGES)],
            "direction": rng.choice([-1, 1]),
            "length": rng.random(),
            "volume": rng.random(),
            "curl": rng.random(),
            "tuft": rng.uniform(0.35, 0.82) if rng.random() < 0.37 else 0,
        }
    else:
        spec = dict(
            old
            or {
                "fringe": "cross",
                "direction": 1,
                "length": 0.36,
                "volume": 0.49,
                "curl": 0.72,
                "tuft": 0,
            }
        )
    spec.setdefault(
        "shape", Random(seed ^ 0x503).choice(SHAPES) if seed is not None else "layered"
    )
    spec.setdefault("nape", 1)
    spec.setdefault("flare", rng.uniform(0.5, 1) if seed is not None else 0.88)
    spec.setdefault("air", 0.75 if seed is None else rng.uniform(0.38, 0.94))
    spec.setdefault("bias", 0.52 if seed is None else rng.uniform(0.22, 0.86))
    spec.setdefault("weave", rng.uniform(0.38, 0.95) if seed is not None else 0.76)
    spec.setdefault("relief", 0.82)
    spec.setdefault("stagger", 0.8)
    spec.setdefault("sweepBack", .86)
    spec.setdefault("roundHem", 1)
    # A loose outer layer exposes the short banks at the nape when the
    # cross-over is too shallow. Keep explicit art direction replayable.
    if seed is not None and delta.get("shape", spec["shape"]) == "airy":
        spec["weave"] = max(.76, spec["weave"])
    spec.update(delta)
    require(spec["shape"] in SHAPES, "shape 需要 layered、airy 或 sleek")
    require(spec["fringe"] in FRINGES, "fringe 需要 cross、sweep 或 curtain")
    require(
        type(spec["direction"]) is int and spec["direction"] in (-1, 1),
        "direction 需要 1 或 -1",
    )
    for k in CONTROLS:
        spec[k] = round(scalar(spec, k, None, 0, 1), 6)
    return spec


def interleave(rows, locks, cut, amount, feathered=False):
    """Hand off the rear silhouette from the crown to the nape.

    Alternate the covering side on successive courses. Distances are in
    the guide chart, before fitting depth to the occupied layers.
    """
    if not amount:
        return
    span = cut["length"]
    half = cut["width"] / 2
    hand = cut["direction"]
    bed = locks["weave.base"]
    # A covering lock crosses over the collar pair and under the upper
    # crossing pair. Its edges turn with the tangent, even near the tips.
    row = next(r for r in rows if r["flow"] is bed)
    rows.remove(row)
    rows.insert(next(i for i, r in enumerate(rows) if r["id"] == "weave.far"), row)
    end = bed["end"]
    marks = bed["marks"]
    bed.clear()
    bed.update(
        width=half * (0.31 + 0.028 * amount),
        rootWidth=half * 0.155,
        thickness=4.6,
        belly=0.39,
        marks=marks,
        arc={
            "view": "back", "side": -hand,
            "root": [0, 114], "entry": 0.41,
            "widest": [half * (0.05 + amount * 0.042), 31],
            "tip": [-half * (0.09 + (.14 if feathered else .086) * amount),
                    end + span * (.126 - (.108*amount if feathered else 0))],
            "kick": 0.09, "reach": 115, "radius": 128, "tuck": 0.17,
        },
    )
    # Move the nape's maximum spread above the shoulder of the central
    # return. The inner edges then follow a broad arc instead of two rails.
    for side in ("L", "R"):
        lining = locks["collar." + side]
        rail = lining["arc"]
        sign = rail["side"] * hand
        rail["widest"][0] = max(rail["root"][0]+6,
                               rail["widest"][0] + amount*half*(-.072+.024*sign))
        rail["widest"][1] += amount * span * (.26 - .025 * sign)
        rail["tip"][0] -= amount * half * (.247 - .031 * sign)
        rail["tip"][1] += amount * span * (.074 + .006 * sign)
        rail["kick"] += amount * .29
        lining["width"] += amount * half * .059
        rail["tuck"] = 0.31 - 0.18 * amount
        for split in lining["forks"]:
            split["at"] -= 0.07 * amount
            split["share"] -= 0.09 * amount
        for i in range(cut["layers"]):
            p = locks[f"tier.{i}.{side}"]
            guide = p["arc"]
            t = i / (cut["layers"] - 1)
            cover = (-1) ** i * sign
            if i == 0:
                p["rootWidth"] *= 0.55
                guide["root"][0] *= 0.76
                guide["entry"] = 0.12
            # Allocate each arc a distinct vertical band. Inner arcs
            # return first. An outside sheet shows below its neighbour,
            # not as a row of nearly horizontal spikes on the centreline.
            target = np.array([
                [half * (0.65 - 0.258 * t + 0.018 * cover),
                 span * (-0.07 + 0.24 * t + 0.025 * cover)],
                [half * (0.246 - 0.208 * t + 0.044 * cover),
                 span * (-0.331 + 0.20 * t - 0.023 * cover)],
            ])
            for k, aim in zip(("widest", "tip"), target):
                guide[k] = ((1 - amount) * np.array(guide[k]) + amount * aim).tolist()
            guide["kick"] -= 0.068 * amount
            if i < cut["layers"] - 1:
                # The lower overlaps sweep past the centre in alternation.
                # Do not let both banks stop short of the same vertical seam.
                guide["tip"][0] -= half * amount * ((.171 if feathered else .297) + .031 * cover) * (1-t)
                guide["tip"][1] += span * amount * (.021 + .031 * cover) * (1-t)
                guide["kick"] += .19 * amount
            p["width"] += amount * half * (0.021 + 0.014 * t)
            p["belly"] -= amount * 0.046
    for label, weight in (("near", 1), ("far", -1)):
        p = locks["weave." + label]
        rail = p["arc"]
        rail["widest"][0] += amount * half * (0.034 - 0.017 * weight)
        rail["widest"][1] += amount * span * (0.024 - 0.035 * weight)
        rail["tip"][0] -= amount * half * (.066 + .034 * weight)
        short, long = (.009, .023) if feathered else (.043, .061)
        rail["tip"][1] -= amount * span * (long if weight > 0 else short)
        rail["tuck"] = 0.31 - 0.17 * amount
        p["width"] += amount * half * 0.035
        p["belly"] -= amount * 0.067


def compose(cut, rows, layout, spec):
    """Allocate the main volume and the shorter temple returns independently.

    The parting feeds a broad parent on each side. Its children leave the
    parent *below* the crown, in order from back to front. The body below
    that parent remains continuous even with the detail layer removed.
    """
    locks = {r["id"]: r["flow"] for r in rows}
    # Each lock has a closed, seated inlet. Opposite roots share the same
    # parting but not their vertices or their first outgoing tangents.
    layout["joinRoots"] = False
    layout["mantle"]["part"].update(crest=6, bias=spec["bias"] * spec["direction"])
    for lock in locks.values():
        lock.get("arc", {}).pop("join", None)
    # Let the original inner locks reach the part underneath the lips.
    # The fringe and back bed cap it without a bridge between the banks.
    locks["weave.base"]["start"] = 28
    layout["surface"]["rootRise"] = 3.2
    locks["frame"]["rootWidth"] = 5
    for rule in layout["guard"]["visibility"]:
        if rule["panels"] == ["underlayer"]:
            rule["rect"] = [-10, 109, 10, 111]
    airy = spec["shape"] == "airy"
    neat = spec["shape"] == "sleek"
    span = cut["length"]
    half = cut["width"] / 2
    hem = layout["mantle"]["equator"] + layout["mantle"]["radii"][2] - span
    outline = layout["mantle"]["silhouette"]
    # Keep the fitted underlayer full above the ear. The leading lock is
    # allowed to take over the lower silhouette, then return to the cheek.
    outline.update(inset=7, widestAt=hem + span * 0.24)
    # Keep the coverage panels in all families. Distribute the *visible*
    # tips between parents instead of removing strips of the foundation.
    # A graduation offsets the inner and outer tiers in opposite directions.
    tiers = cut["layers"]
    for i in range(tiers):
        u = i / (tiers - 1)
        for side in ("L", "R"):
            tier = locks[f"tier.{i}.{side}"]
            rail = tier["arc"]
            direction = rail["side"] * cut["direction"]
            delta = (0.5 - u) * (8 if neat and i else -16) + 3 * direction
            rail["tip"][1] += delta
            rail["widest"][1] += delta * 0.65
            rail["tip"][0] += (1 - u) * (9 if airy else 4)
            rail["kick"] += (0.11 if airy else -0.06) * (1 - u)
            # Narrow sheets only release a secondary tip towards the end.
            # The lower tier already has two distinct curled ends beneath
            # it. Keep that crossing whole to avoid an extra fork in the
            # narrow space between the two terminal arcs.
            split = (airy and (i > 0 or spec["stagger"] <= .45)) or (not neat and i == tiers - 1)
            tier["forks"] = (
                [fork(1, 0.79 + 0.045 * u, 0.31, 4.6 + 1.4*u, 8 + 5 * u)] if split else []
            )
    if neat:
        locks["weave.near"]["forks"] = []
    elif not airy:
        # One continuous crossing at the back of a close-fitting cut.
        locks["weave.near"]["forks"] = locks["weave.near"]["forks"][:1]
    if airy:
        locks["weave.base"]["end"] += 0.08 * span
        # Keep the parting and its near/far overlap intact, split only the
        # crossing strand. The lower wisps already belong to the back tiers.
        locks["weave.near"]["forks"] = locks["weave.near"]["forks"][:1]
    interleave(rows, locks, cut, spec["weave"], airy)
    if airy and spec["stagger"] > .45:
        # Smaller returns under the rear panels fill the perimeter in
        # separate arcs. Keep the starts under the crossing tier.
        slot = next(i for i,r in enumerate(rows) if r["id"]=="hem.1")+1
        for k in range(2):
            x = half*(.304+.175*k)
            low = hem+span*(.047-.014*k)
            turn = dict(view="back", root=[x*.72, 16+9*k],
                        widest=[x,low+span*(.146+.017*k)],
                        tip=[x-half*(.14+.022*k),low], entry=.31,
                        kick=.42+.05*k, radius=136, reach=103, tuck=.15)
            rows.insert(slot+k,dict(id=f"underturn.{k}",flow=dict(
                pair=True,arc=turn,width=half*.125,thickness=3.1,rootWidth=3.2,
                belly=.63,rails=[[0,.57,.57,.64,.5],[.47,1,1,1,.46],
                                 [.78,.94,.9,.72,.61],[1,.44,.44,.34,.5]])))
        # Fan a row of narrow turns beneath the larger crossing locks.
        # Let their tips clear the upper tier by different amounts.
        idx = next(i for i, r in enumerate(rows) if r["id"].startswith("collar."))
        rows[:] = [r for r in rows if not r["id"].startswith("collar.")]
        for i in range(2):
            for h in (-1, 1):
                sign = h*spec["direction"]*(-1)**i
                width = half*(.239+.006*i)
                z = hem + span*(.058+.007*i+.007*sign)
                curve = dict(view="back", side=h, root=[half*(.075+.12*i), 76-6*i],
                             widest=[half*(.124+.15*i), hem+span*(.32+.018*sign)],
                             tip=[half*(-.076+.106*i+.022*sign), z+sign*1.4],
                             entry=.27, kick=-.075+.09*i, reach=105, radius=135, tuck=.18)
                name = ("neck" if i else "collar") + (".L" if h>0 else ".R")
                rows.insert(idx, dict(id=name,
                                      flow=dict(arc=curve, width=width, thickness=3.4,
                                                belly=.59, rootWidth=5,
                                                rails=[[0,1,1,1,.5],[.58,1,1,1,.37],
                                                       [.87,.9,.85,.8,.45],[1,.38,.38,.47,.5]])))
                idx += 1
    if "tuft" in locks:
        # A wider crown curl stays low across the part. Preserve its base.
        loop = locks["tuft"]["loop"]
        # The curl belongs to the crown, independent of posterior clearance.
        loop.update(aspect=1.43 if airy else 1.24, pitch=-73*cut["direction"],
                    yaw=37, turn=238 * cut["direction"])
        locks["tuft"]["rootWidth"] *= 1 - .64*spec["relief"]
    parent = locks["return"]
    arc = parent["arc"]
    angle = (3 if airy else 0) * spec["stagger"]
    arc.update(
        reach=half * 0.99,
        widest=[-16+angle, hem + span * 0.26],
        tip=[-46+angle, hem + span * 0.05],
        tuck=0.34,
        radius=68,
        arch=0.8,
    )
    parent["width"] = 43
    for i, child in enumerate(parent["forks"]):
        outer = i == 0
        ratio = 0.18 if outer else 0.372
        high = 0.235 if outer else 0.105
        end = hem + span * high
        peak = (19 if outer else -2) + angle
        child.update(
            at=ratio, share=0.21 if outer else 0.29, stagger=span * (high - 0.065)
        )
        child["arc"].update(
            widest=[peak, end + span * (0.175 if outer else 0.174)],
            tip=[peak - (29 if outer else 28), end],
            kick=0.17,
        )
    if airy and spec["relief"]:
        # This bank carries a continuous sweep from the part across the
        # ear. Its tip falls between the cheek return and the nape. Keep
        # its narrow inlet on the same part, behind the temple inlet.
        width = half * (.048 + .044 * spec["relief"])
        rail = dict(view="side", part=True, root=[-20, 122],
                    widest=[half*.56, hem+.34*span],
                    tip=[half*.265, hem+.115*span], kick=.32,
                    entry=.36, swing=.85, reach=half*.93,
                    arch=.816, radius=135, tuck=.36)
        index = next(i for i, r in enumerate(rows) if r["id"] == "return")

        if spec["relief"] > .35:
            # The lower rim is seen edge-on in profile. Give the turn over
            # the ear its own lateral guide under the two light sweeps.
            roll = dict(rail, root=[26,113], widest=[half*.41,hem+.218*span],
                        tip=[half*.12,hem+.012*span], reach=half*.89,
                        radius=153, swing=.76, arch=.86, kick=.24, tuck=.34)
            base = next(i for i,r in enumerate(rows) if r["id"] == "side.0")
            rows.insert(base, dict(id="sideroll", flow=dict(
                pair=True, width=half*.288, thickness=4.4, rootWidth=4,
                belly=.58, arc=roll,
                rails=[[0,1,1,1,.5],[.14,.66,.61,.84,.5],[.55,1,.97,1,.35],
                       [.80,.85,.86,.86,.46],[1,.5,.48,.48,.5]])))
            index += 1
            # The rear hook departs further up the part. Keep a separate
            # depth guide so it cannot pull the leading sweep backwards.
            rear = dict(rail, root=[10, 115], widest=[half*.748, hem+.345*span],
                        tip=[half*.50, hem+.145*span], reach=half*.83,
                        radius=145, swing=.61, arch=.69, kick=.45, tuck=.32)
            rows.insert(index, dict(id="backsweep", flow=dict(
                pair=True, width=width*.95, thickness=width*.19, rootWidth=3.6,
                belly=.61, arc=rear,
                rails=[[0,1,1,1,.5], [.16,.74,.69,.72,.45],
                       [.51,1,.93,.98,.61], [.80,1,.88,.82,.5], [1,.43,.47,.41,.5]])))
            index += 1
        rows.insert(index, dict(id="sidesweep", flow=dict(
            pair=True, width=width, thickness=width*.24, rootWidth=5,
            belly=.57, arc=rail,
            rails=[[0,1,1,1,.5], [.12,.70,.72,.70,.47],
                   [.50,1,1.17,1,.34], [.81,.87,1,.83,.48], [1,.45,.52,.4,.5]])))


def dress(rows, spec, length):
    """Shape the actual edges and depth before fitting, never the rendered image.

    Broad leaves, short underlaps and covering locks have different shoulders.
    A seed changes the cut, not a random perturbation of individual vertices.
    """
    relief, stagger = spec["relief"], spec["stagger"]
    # Hand of the ridge, position of the shoulder, breadth, depth, tip height.
    roles = {
        "fringe.inner": (-1, .53, 1.08, .87, 0),
        "fringe.over": (1, .43, 1.06, 1.06, 0),
        "fringe.L": (1, .57, 1, .92, 0),
        "fringe.R": (-1, .57, 1, .92, 0),
        "frame": (1, .61, 1, 1.04, 0),
        "jaw": (-1, .47, 1.07, .88, 0),
        "return": (1, .40, .96, .90, 0),
        "hem.0": (-1, .58, .93, .90, .059),
        "hem.1": (1, .49, .93, .84, .035),
        "tier.0": (-1, .64, .96, .96, -.038),
        "tier.1": (1, .48, 1.08, .83, -.055 if spec["shape"] == "airy" else -.084),
        "tier.2": (-1, .56, .88, .89, -.044),
        "weave.far": (-1, .46, 1.05, .9, -.036),
        "weave.near": (1, .54, .95, 1.01, -.012),
    }
    for row in rows:
        p, name = row["flow"], row["id"]
        if name in ("nape", "rim.0", "rim.1", "rim.2", "side.0", "side.1") and relief:
            # The lower bed turns under the skull. Reduce its opening angle
            # before the inward roll, especially on short wide panels.
            end = {"nape": .30, "rim.0": .22, "rim.1": .47,
                   "rim.2": .49, "side.0": .34, "side.1": .35}[name]
            narrow = name in ("side.1", "rim.2") or (name == "side.0" and spec["shape"] != "airy")
            p["rails"] = [[t, w, w, .4+.6*w, .5] for t, w in (
                (0, 1), (.69, 1), (.86, 1-(.06 if narrow else .21)*relief),
                (1, 1-(1-end)*relief))]
            if name == "side.0" and not narrow:
                p["belly"] -= .07 * relief
            if name == "rim.2" and spec["shape"] == "airy" and stagger > .45:
                p["forks"] = []
            if name == "nape":
                p["end"] += 9 * relief
                p["curl"] += 9 * relief
            if name == "rim.0":
                p["curl"] += 10 * relief
                p["end"] += 13 * relief
            if name == "rim.1":
                p["end"] += 9 * relief
            continue
        if name == "fringe.base":
            p["drop"] -= 6*stagger
        if name == "frame":
            p["arc"]["tip"][1] += 7*stagger
            p["arc"]["kick"] -= .08*stagger
        if name == "hem.0":
            p["arc"]["widest"][1] += 9*stagger
            p["arc"]["tip"][1] += 6*stagger
            p["arc"]["tip"][0] -= 16*stagger
            p["arc"]["kick"] += .18*stagger
            p["belly"] -= .12*stagger
        if name == "hem.1":
            if spec["shape"] != "airy":
                p["arc"]["tip"][1] -= 8*stagger
            else:
                if stagger > .45:
                    p["forks"] = []
                p["arc"]["tip"][1] += 5*stagger
                p["arc"]["widest"][1] += 7*stagger
                p["arc"]["tip"][0] -= 10*stagger
                p["arc"]["kick"] += .22*stagger
        if (name.startswith("collar.") or name == "hem.0") and stagger > .45:
            # Under the returning tiers, a second cut at this depth pokes
            # through the nape as an isolated tooth. Keep the underlap whole.
            p["forks"] = []
        if name.startswith("collar.") and relief:
            p["rails"] = [[t, w, w, .5+.5*w, .50] for t,w in (
                (0, 1), (.56, 1), (.8, 1-.13*relief), (.94, 1-.62*relief), (1, 1-.85*relief))]
        role = name if name in roles else name.rsplit(".", 1)[0]
        if role not in roles or ("arc" not in p and "drop" not in p):
            continue
        hand, shoulder, breadth, depth, shift = roles[role]
        arc = p.get("arc")
        if arc and "side" in arc:
            side = arc["side"] * spec["direction"]
            shoulder += .035 * side
            breadth += .04 * side
            depth -= .04 * side
            shift += .016 * side * hand
        if arc and shift:
            arc["tip"][1] += length * stagger * shift
        for i, cut in enumerate(p.get("forks", [])):
            if name == "return":
                cut["at"] += stagger * (.018 if i == 0 else .070)
                cut["follow"] = .16 * stagger
                cut["arc"]["swing"] = .86 - stagger * (.28 if i == 0 else .12)
                # The lower return passes to the front of the short outer
                # hook. Leave it room to turn before it meets the parent.
                if i == 0:
                    cut["arc"]["tip"][0] += stagger * 9
                    cut["arc"]["widest"][0] += stagger * 4
            elif name == "hem.1":
                cut["splay"] -= 2.5 * stagger
                cut["follow"] = .35 * stagger
            elif name in ("fringe.over", "weave.near") and cut["at"] < .3:
                if name == "weave.near":
                    cut["splay"] *= .76
                cut["at"] += (.18 if name == "weave.near" else .065) * stagger
                cut["follow"] = .36 * stagger
                cut["bend"] -= stagger * (cut["bend"] - 2)
        if not relief or name == "return":
            continue
        # Leave the seam with the temple intact. The adjacent underlap is
        # responsible for coverage while the exposed inlet grows gradually.
        joint = name in ("frame", "fringe.L", "fringe.R")
        root = p["rootWidth"] / p["width"]
        grow = np.sin(.05 * np.pi / p.get("belly", .61)) ** .72
        early = min(1., float(.33 / (root + (1 - root) * grow)))
        skew = 0 if joint else hand * .10
        # Seated parting caps already contract after fitting. Preserve the
        # local section until the first ring has cleared the cap.
        seated = arc and (arc.get("part") or abs(arc["root"][0]) <= 1)
        stops = [
            (0., 1 if joint or seated else .42, 0., 1 if seated else .64, .5),
            (.1, 1 if joint else max(.76 if seated else .50, early), 0.,
             .94 if seated else .73, .5 + hand * .04),
            (shoulder, breadth, skew, depth, .5 + hand * .20),
            (.80, 1 if joint else .54 if name == "hem.0" else .93, -.47 * skew, .86 * depth, .5 + hand * .12),
            (1., 1 if joint else .30 if arc and arc.get("view") == "back" else .78, 0., .48, .5),
        ]
        p["rails"] = [
            [round(t, 5), round(1 + relief * (w - offset - 1), 5),
             round(1 + relief * (w + offset - 1), 5),
             round(1 + relief * (d - 1), 5), round(.5 + relief * (peak - .5), 5)]
            for t, w, offset, d, peak in stops
        ]


def generate(doc, delta):
    spec = settings(delta, doc.get("bob"))
    # The reference is constructed from guides on the standard 218 mm
    # head every time. No previous project, mesh or hand-edited axes enter.
    cut = parameters(
        {
            "length": 230,
            "width": 286,
            "fall": 137,
            "opening": 150,
            "cheek": 68,
            "wrap": 1,
            "sideCurl": 1,
            "air": 0.4,
            "curl": 0.92,
            "weave": 0.9,
            "graduation": 0.76,
            "feather": 0.84,
            "parting": "shared",
            "flyaway": "local",
            "back": "cascade",
            "layers": 3,
            "wisps": 2,
            "direction": spec["direction"],
            "fringe": "cross" if spec["fringe"] == "curtain" else spec["fringe"],
            "tuft": 0 if not spec["tuft"] else 32 + 36 * spec["tuft"],
        }
    )
    rows, layout = Cut(cut).build()
    compose(cut, rows, layout, spec)
    if spec["fringe"] == "curtain":
        # A short underlap seats the two halves without filling the opening.
        bangs = {r["id"]: r["flow"] for r in rows}
        bangs["fringe.base"]["drop"] = 95
        for name, sign in (("inner", -1), ("over", 1)):
            side = sign * spec["direction"]
            panel = bangs["fringe." + name]
            panel.update(sweep=15 * side, curl=12 * side, drop=117, thickness=4.3)
            if sign == 1:
                panel["forks"] = [
                    {
                        "side": side,
                        "at": 0.82,
                        "share": 0.31,
                        "splay": 6,
                        "stagger": 4,
                        "bend": 1.75,
                    }
                ]
    dress(rows, spec, cut["length"])
    doc.pop("cut", None)
    doc.update(bob=spec, axes=rows, layout=layout)


def check_contacts(model, support):
    from .designer_hair_cage import ContactIndex
    from .hair.surface_constraints import check_faces

    prior = list(support)
    contacts = ContactIndex()
    for part in model.values():
        try:
            check_faces(part)
        except Problem as error:
            if "faces" in error.details:
                region = part.f[np.asarray(error.details["faces"]).ravel()]
                error.details["location"] = part.v[region].mean((0, 1)).tolist()
            raise
        for other in prior:
            pts = contacts(part, other)
            if len(pts):
                raise Problem(
                    "surface",
                    f"{part.name} 与 {other.name} 相交",
                    location=pts.mean(0).round(2).tolist(),
                )
        prior.append(part)


def parting(nets, model):
    """Compare the two physical inlets for each shared parting anchor."""
    groups = {}
    for key, (panel, mesh) in nets.items():
        if not hasattr(panel, "part_bias"):
            continue
        arc = panel.spec["arc"]
        group = arc.get("view", "front"), tuple(arc["root"])
        cap = model["hair." + key].v[mesh.root]
        groups.setdefault(group, []).append((key, cap))
    pairs = []
    for pair in groups.values():
        if len(pair) != 2:
            continue
        (first, a), (second, b) = pair
        d = np.linalg.norm(a.mean(0) - b.mean(0))
        pairs.append(
            {
                "panels": [first, second],
                "centersMm": round(float(d), 3),
                "nearestVerticesMm": round(
                    float(np.linalg.norm(a[:, None] - b, axis=2).min()), 3
                ),
            }
        )
    return pairs


def _reshape(spec, model, cages, halves, nets, report, inlets, support, layout, head):
    """Project the whole groom once, including the welded halves and their tips."""
    from . import designer_axis_guard as guard
    from .designer_hair_cage import taper

    shape = Shape(spec)
    # Contacts at opposite sides need independent tangent patches. Limit
    # their extent so the repairs never grow into a whole head reshape.
    for attempt in range(9):
        final = {k: replace(p, v=shape.points(p.v, lining=k == "hair.underlayer",
                                             panel=k.removeprefix("hair.")))
                 for k, p in model.items()}
        try:
            check_contacts(final, support)
            break
        except Problem as exc:
            if attempt == 8 or "location" not in exc.details:
                exc.details["repairs"] = [
                    p.round(2).tolist() for p, *_ in shape.patches
                ]
                raise
            shape.straighten(exc.details["location"], min(18, 9 + 3 * attempt))
    plain = {k: replace(c, vertices=shape.points(c.vertices, lining=k == "underlayer", panel=k))
             for k, c in cages.items()}
    from .designer_layers import curl_rim
    roll = shape.hem_round*shape.fan*spec["curl"]
    turns = curl_rim(final, plain, nets, support, layout, roll, shape) if roll else []
    from .designer_layers import settle_hem
    profile = next(p.mantle.silhouette for p, _ in nets.values() if hasattr(p, "mantle"))
    seating = settle_hem(final, plain, support, layout, Outline(profile, shape), check_contacts)
    logical = {
        **final,
        **{k: replace(p, v=shape.points(p.v)) for k, p in halves.items()},
    }
    rows = {r["id"]: r for r in report}
    profiles = []
    for p, net in nets.values():
        moved = replace(net, vertices=logical["hair." + p.name].v)
        profiles.append((p, guard.tails(p, moved)))
        row = rows[p.name]
        row["forks"] = [
            moved.vertices[j].mean(0).round(3).tolist() for j in moved.forks
        ]
        stats = taper(
            replace(moved, vertices=moved.vertices.copy()), layout.get("minimum", 1)
        )
        row["minWidth"] = min((s["splitWidth"] for s in stats), default=None)
        row["maxTurn"] = max((s["maxTurn"] for s in stats), default=0)
        require(row["maxTurn"] < 85, f"{p.name} 发梢急折", "shape")
        row["tipRiseMm"] = {
            key: round(
                float(
                    max(
                        0,
                        moved.vertices[pole, 2]
                        - moved.vertices[grid, 2].mean(axis=(1, 2)).min(),
                    )
                ),
                3,
            )
            for key, (grid, pole) in zip(p.ids, moved.tails)
        }
    guards = guard.inspect(
        profiles,
        logical,
        layout["guard"],
        head,
        {k: shape.points(v) for k, v in inlets.items()},
        silhouette=Outline(profile, shape),
        reference=shape,
    )
    guards["parting"] = parting(nets, final)
    guards["hemSeat"] = seating
    guards["tipRoll"] = turns
    if spec.get("air", 0):
        from .designer_layers import release_report
        guards["outer"] = release_report(final, plain, nets, layout, Outline(profile, shape),
                                         guards["silhouette"])
    return final, plain, guards, len(shape.patches)


def reshape(spec, *args):
    # Keep the selected part, handedness and forelock. If the discrete mesh
    # still fails a guard, contract the requested variation toward the rest
    # pose. Never relax a guard or return a failed candidate.
    attempts = []
    for flank, rear, gain, sweep, rounding in (
        (1, 1, 1, 1, 1),
        (1, 1, 1, 1, .85),
        (1, 1, 1, 1, .45),
        (1, 1, 1, 1, 0),
        (1, 1, 1, .55, 1),
        (.6, 1, 1, .55, 1),
        (.3, 1, 1, .25, 1),
        (0, 1, 1, 0, 1),
        (0, 0, 1, 0, 1),
        (0, 0, .6, 0, 1),
        (0, 0, 0, 0, 1),
    ):
        candidate = dict(spec)
        if rounding != 1:
            if not spec.get("sweepBack") or not spec.get("roundHem"):
                continue
            candidate["roundHem"] = round(spec["roundHem"] * rounding, 6)
        if "sweepBack" in spec:
            candidate["sweepBack"] = round(spec["sweepBack"] * sweep, 6)
        candidate["flare"] = round(spec["flare"] * flank, 6)
        candidate["nape"] = round(spec["nape"] * rear, 6)
        for key in ("volume", "curl"):
            candidate[key] = round(spec[key] * gain, 6)
        if gain < 0.48:
            candidate["length"] = round(spec["length"] * gain / 0.48, 6)
        if attempts and attempts[-1]["bob"] == candidate:
            continue
        try:
            model, cages, guards, repairs = _reshape(candidate, *args)
            if "outer" in guards:
                candidate["air"] = round(
                    candidate["air"] * guards["outer"]["fraction"], 6
                )
            return (
                model,
                cages,
                guards,
                {
                    "bob": candidate,
                    "styling": {
                        "requested": spec,
                        "localRepairs": repairs,
                        "retries": attempts,
                    },
                },
            )
        except Problem as exc:
            if exc.code not in ("surface", "shape"):
                raise
            # Sweep also changes the crown. Only a fixed crown can
            # short-circuit the lower-course retry sequence.
            if not spec.get("sweepBack") and exc.details.get("location", [0, 0, 0])[2] > 85:
                raise
            report = exc.details.get("guard", {})
            brow = report.get("forehead") or {}
            if (brow.get("maxDistanceMm") or 0) > brow.get("limitMm", np.inf):
                raise
            if any(
                not rule["passed"] and rule["rect"][1] > 85
                for rule in report.get("visibility", [])
            ) or any(
                not join["passed"] and (join["heightMm"] or 0) > 85
                for join in report.get("joins", [])
            ):
                raise
            attempts.append({"bob": candidate, "issue": str(exc)})
            last = exc
    last.details["retries"] = attempts
    raise last
