"""Solve guides from corresponding borders, then pass each stage to HairDeck unchanged."""

import numpy as np
from threadpoolctl import threadpool_limits

from ..validation import fields, positive, require
from ..line_groom import line_check, settle
from ..rods import Bundle
from ..strand_cards import constrain
from .edges import surface
from .geometry import Lock, ease, length, unit
from .native_cards import LOCK, STAGES, backend, make, mesh_card, scalp_spec


def solve(locks, head, row, protect):
    gravity = positive(row.get("gravity", 1.2e-5), "gravity")
    gap = positive(row.get("spacing_mm", 2.6), "spacing_mm")
    bun = Bundle(locks, row.get("material", {}), gravity)
    goal = np.stack([lock.points for lock in locks])
    # Rest shape has no traced bends. Keep each physical link length and the
    # launch direction. The seed follows the ellipsoid until gravity is feasible.
    launch = unit(goal[:, 1] - goal[:, 0])
    dist = np.c_[np.zeros(len(locks)), np.cumsum(bun.ds, axis=1)]
    straight = goal[:, :1] + launch[:, None] * dist[..., None]
    seed = straight.copy()
    for i in range(2, seed.shape[1]):
        seed[:, i] = head["center"] + constrain(
            seed[:, i - 1] - head["center"],
            np.array([0.0, 0.0, -1.0]),
            bun.ds[:, i - 1 : i],
            head["radii"],
        )
    s = bun.s
    natural, n = settle(bun, seed, straight, straight, np.zeros_like(s), head, gap)
    # Brush the body into place while leaving the distal part loose.
    end = ease((s - 0.60) / 0.33)
    brush = (1 - 0.98 * end) / 14**4
    combed, c = settle(bun, natural, straight, goal, brush, head, gap)
    fixed = np.array(
        [max(1, int(np.searchsorted(t, x, side="right"))) for t, x in zip(s, protect)]
    )
    # HairDeck tangents use a five-point stencil. Pin its support too, otherwise
    # a fixed guide can still allow the last two protected rings to rotate.
    pins = np.minimum(s.shape[1], np.maximum(5, fixed + 2))
    bun.hold_crown(combed, pins)
    fade = ease((s - np.asarray(protect)[:, None]) / 0.22)[..., None]
    target = combed + (goal - combed) * fade
    curled, u = settle(
        bun, combed, target, target, np.full_like(s, 1 / 8**4), head, gap, True, 200
    )
    poses = np.stack([natural, combed, curled])
    checks = line_check(head, poses[:, :, None])
    checks.update(solved=True, spacing_mm=gap, contacts=dict(zip(STAGES, (n, c, u))))
    return poses, fixed, pins, checks


def projections(recipe, v, t):
    """Measure the actual two width rails after transport, including unused views."""
    from .edge_fit import _ink, _view

    result = {}
    for name, ref in recipe.get("edge_fit", {}).get("views", {}).items():
        view = _view(name, ref)
        pixels = (v.reshape(-1, 4, 3)[:, (0, 2)] @ view["axes"].T) / view[
            "pitch"
        ] + view["offset"]

        def at(edge, fraction, pixels=pixels):
            return np.column_stack(
                [np.interp(fraction, t, values) for values in pixels[:, edge].T]
            )

        metrics = {"usage": view["usage"]}
        if view["marks"]:
            distances = np.concatenate(
                [length(at(i, s) - xy) for i, s, xy in view["marks"]]
            )
            metrics.update(
                marks=len(distances),
                rms_px=float(np.sqrt(np.mean(distances**2))),
                max_px=float(distances.max()),
            )
        if view["spans"]:
            hits = np.concatenate([_ink(view, at(i, s))[2] for i, s in view["spans"]])
            metrics.update(
                matches=len(hits),
                ink_mae_px=float(abs(hits).mean()) if len(hits) else None,
            )
        result[name] = metrics
    return result


def root_axis(p, target):
    """Best common root rotation for both drawn edges. No per-ring twist."""
    hd = backend()
    tangents = hd.tangents(p)
    a = hd.bishop(unit(target[0]), tangents)
    b = np.cross(tangents, a)
    weights = length(target)
    phase = np.array(
        [np.sum(weights * np.sum(target * frame, axis=1)) for frame in (a, b)]
    )
    require(length(phase) > 1e-8, "两条线稿边无法确定根部宽轴")
    return unit(phase[0] * a[0] + phase[1] * b[0])


def groom(row):
    specs = row["locks"]
    require(isinstance(specs, list) and specs, "locks 需要命名发束数组")
    head = scalp_spec(row["scalp"])
    stage = row.get("stage", "curled")
    require(stage in STAGES, "stage 需要 natural、combed 或 curled")
    samples = row.get("samples", 49)
    require(type(samples) is int and 12 <= samples <= 256, "每束采样点数需要 12 至 256")
    t = np.linspace(0, 1, samples)
    locks, sections, protect = [], [], []
    for spec in specs:
        fields(spec, LOCK)
        require(isinstance(spec["id"], str) and spec["id"], "发束需要名称")
        if "max_error_px" in spec:
            positive(spec["max_error_px"], "max_error_px")
            require(
                any(
                    {"a_px", "b_px", "tip_px"} & v.keys()
                    for v in spec.get("edge_fit", {}).get("views", {}).values()
                ),
                "max_error_px 需要线稿对应点",
            )
        require(
            "edges_mm" in spec or "edge_fit" in spec, "逐束提供对应双边或多视角线稿标记"
        )
        keep = spec["protect_through"]
        require(
            type(keep) in (float, int) and 0 <= keep < 1,
            "protect_through 为梳后保护的弧长比例，范围 [0,1)",
        )
        protect.append(keep)
        require(spec["shape"] in ("square", "triangle"), "需要 HairDeck 原生截面")
        require(isinstance(spec["group"], str) and spec["group"], "每束需要所属分区")
        rails, _, depth, report = surface(spec, t, np.array([0.0, 1.0]))
        axis = rails[:, 0] - rails[:, 1]
        name = f"{row['id']}.{spec['id']}"
        locks.append(
            Lock(
                name,
                spec["group"],
                rails.mean(1),
                np.zeros((samples, 4)),
                unit(axis[0]),
            )
        )
        width = length(axis)
        if "tip_mm" in spec:
            tip = spec["tip_mm"]
            require(
                isinstance(tip, list) and len(tip) == 2, "tip_mm 需要末站宽度和厚度"
            )
            width[-1], depth[-1] = [positive(x, "tip_mm") for x in tip]
        sections.append((width, depth, report, axis))
    require(len({x.key for x in locks}) == len(locks), "发束 ID 重复")
    with threadpool_limits(limits=1):
        poses, fixed, pins, checks = solve(locks, head, row, protect)
    for i, (spec, lock, section) in enumerate(zip(specs, locks, sections)):
        width, depth, report, axis = section
        root = root_axis(poses[2, i], axis)
        saved, cards = {}, {}
        selected_geometry = None
        for label, p in zip(STAGES, poses[:, i]):
            seq = np.c_[
                p * 0.001, width * 0.001, depth * 0.001, np.broadcast_to(root, p.shape)
            ]
            card = {"shape": spec["shape"], "seq": seq.tolist()}
            cards[label] = card
            geometry = mesh_card(card, "z-up-m", np.zeros(3))
            if label == stage:
                selected_geometry = geometry
            saved[label] = geometry[0].reshape(-1, 4, 3)
        drift = float(length((saved["curled"] - saved["combed"])[: fixed[i]]).max())
        require(
            drift < 1e-5,
            f"{lock.key} 卷曲时保护区发片发生偏移",
            "constraint",
            drift_mm=drift,
        )
        constraints = dict(
            checks,
            protected_rings=int(fixed[i]),
            pinned_centers=int(pins[i]),
            crown_surface_shift_mm=drift,
        )
        # Only cache the other states' width rails. The active stage is always
        # read from the requested revision, never from the original controls.
        other = {k: v[:, [0, 2]].tolist() for k, v in saved.items() if k != stage}
        yield make(
            lock.key,
            cards[stage],
            "z-up-m",
            np.zeros(3),
            row.get("color"),
            geometry=selected_geometry,
            locked=row.get("locked", False),
            deck=row["id"],
            group=lock.group,
            stage=stage,
            scalp=row["scalp"],
            constraints=constraints,
            _recipe=spec,
            _stages=other,
            **report,
        )
