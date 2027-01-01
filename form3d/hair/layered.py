"""Head-relative guides for a parted short cut. No imported curves or mesh indices."""

from math import pi, sin

import numpy as np

from .flow import finish_path
from .geometry import arc, basis, ease
from .layered_back import layers, nape, outer_loops, rear_veil
from .layered_front import forelock, fringe, temples
from .parameters import finite, keys, vector

PARAMS = dict(
    cross_mm=17.0,
    opening_mm=26.0,
    sweep_mm=3.0,
    cheek_tiers=3,
    cheek_reach_mm=55.0,
    cheek_step_mm=17.0,
    cheek_turn_deg=104.0,
    root_lift_mm=10.0,
    crown_divide_mm=3.0,
    temple_depth_mm=4.0,
    undercut_mm=32.0,
    tail_splay_mm=18.0,
    back_sweep_mm=30.0,
    loop_reach_mm=37.0,
    loop_turn_deg=150.0,
    tuft_span_mm=78.0,
    tuft_height_mm=65.0,
    tuft_direction=1,
    tuft_width_mm=20.0,
    tendrils=2,
    wisps_width_mm=5.0,
    fringe_depth_mm=12.0,
    cut_variation_mm=8.0,
    bow_mm=8.0,
    back_cross_mm=44.0,
    back_pairs=3,
    lining_mm=19.0,
    tier_sweep_mm=30.0,
    tip_thin=0.25,
    nape_fill=0.83,
    curl_sweep_mm=30.0,
    veil_taper=0.39,
    profile_clearance_mm=20.0,
    nape_raise_mm=12.0,
    tip_fan_mm=9.0,
    jaw_depth_mm=12.0,
    center_raise_mm=8.0,
    curl_drop_mm=8.0,
    loop_lift_mm=22.0,
    cheek_fork_mm=6.0,
    part_arc_mm=4.0,
)
FINISH = dict(
    tip=[0.045, 0.079, 0.34],
    fringe=[0.113, 0.06, 0.10],
    portrait=False,
    tip_start=0.02,
    tip_end=-0.72,
    glint_height=0.62,
    glint_width=0.079,
    glint_arc=0.21,
    glint_breakup=0.063,
    glint_follow=0.0,
    gloss=0.12,
    grain=0.32,
    highlight_gain=0.9,
    background=[0.95, 0.96, 1.0],
    silk=0.28,
    sun=0.0,
    rim=0.0,
    translucence=0.0,
)


def parameters(data):
    keys(data, PARAMS, "layered")
    out = {**PARAMS, **data}
    for field, v in out.items():
        if field in ("cheek_tiers", "tendrils", "back_pairs"):
            finite(v, field, 0, 7, True)
        elif field in ("tuft_span_mm", "tuft_width_mm", "tuft_height_mm", "cheek_turn_deg"):
            finite(v, field, 1, 180)
        elif field in ("tip_thin", "nape_fill", "veil_taper"):
            finite(v, field, 0, 1)
        elif field == "tuft_direction":
            if v not in (-1, 1):
                raise ValueError("tuft_direction 取 1 或 -1")
        elif field.endswith("_deg"):
            finite(v, field, 0, 220)
        elif field in ("sweep_mm", "temple_depth_mm", "back_sweep_mm", "bow_mm", "fringe_depth_mm"):
            finite(v, field, -90, 90)
        else:
            finite(v, field, 0, 180)
    return out


def finish_parameters(data):
    keys(data, FINISH, "finish")
    out = {**FINISH, **data}
    for field, v in out.items():
        if field == "portrait":
            if type(v) != bool:
                raise ValueError("portrait 需要布尔值")
        elif isinstance(FINISH[field], list):
            rgb = vector(v, field)
            if min(rgb) < 0 or max(rgb) > 1:
                raise ValueError(f"{field} 需 0..1 的线性 RGB")
        else:
            finite(
                v,
                field,
                -2 if field in ("glint_height", "tip_start", "tip_end", "glint_arc") else 0,
                3 if field in ("highlight_gain", "glint_height") else 1,
            )
    if out["tip_end"] >= out["tip_start"] or out["glint_width"] <= 0:
        raise ValueError("染色起点须高于末端，高光带宽度须为正")
    return out


# Each envelope describes width along the *whole* strand. A separate depth profile
# avoids the knife-thin silhouette of a bent ribbon when seen from the side.
ENVELOPES = {
    "fringe": [
        (0, 0.14),
        (0.22, 0.82),
        (0.48, 1.0),
        (0.68, 0.91),
        (0.82, 0.57),
        (0.93, 0.24),
        (0.983, 0.055),
        (1, 0),
    ],
    "temple": [
        (0, 0.125),
        (0.23, 0.96),
        (0.49, 1.0),
        (0.73, 0.76),
        (0.86, 0.49),
        (0.94, 0.21),
        (0.983, 0.045),
        (1, 0),
    ],
    "cheek": [
        (0, 0.12),
        (0.29, 0.96),
        (0.53, 1.0),
        (0.71, 0.81),
        (0.82, 0.55),
        (0.92, 0.24),
        (0.975, 0.062),
        (1, 0),
    ],
    "veil": [
        (0, 0.15),
        (0.19, 0.93),
        (0.43, 1.0),
        (0.63, 0.97),
        (0.77, 0.73),
        (0.91, 0.31),
        (0.976, 0.063),
        (1, 0),
    ],
    "under": [
        (0, 0.19),
        (0.22, 0.82),
        (0.53, 1.0),
        (0.70, 0.98),
        (0.81, 0.87),
        (0.90, 0.58),
        (0.95, 0.27),
        (0.987, 0.066),
        (1, 0),
    ],
    "nape": [(0, 0.25), (0.21, 0.91), (0.49, 1.0), (0.76, 0.88), (0.89, 0.66), (0.97, 0.27), (1, 0)],
    "lace": [(0, 0.15), (0.21, 0.60), (0.43, 0.94), (0.56, 1.0), (0.77, 0.63), (0.89, 0.36), (0.96, 0.11), (1, 0)],
    "lining": [(0, 0.19), (0.22, 0.87), (0.47, 1.0), (0.70, 0.88), (0.90, 0.5), (1, 0)],
    "loop": [(0, 0.12), (0.17, 0.64), (0.43, 1.0), (0.73, 0.71), (0.89, 0.36), (0.972, 0.098), (1, 0)],
    "tuft": [(0, 0.08), (0.15, 0.31), (0.37, 1.0), (0.54, 0.71), (0.77, 0.29), (0.91, 0.12), (1, 0)],
    "thread": [(0, 0.035), (0.26, 0.72), (0.52, 1.0), (0.78, 0.63), (0.91, 0.25), (1, 0)],
}


def envelope(p, axis, kind, width, thickness, turn, aim=None):
    table = np.asarray(ENVELOPES[kind])
    u = table[:, 0]
    # Align the broad face of the lock with the outside of its local curtain.
    target_angle = 0.0
    if aim is not None:
        i = int((len(p) - 1) * 0.58)
        w, n = basis(p, axis, np.zeros(len(p)))
        target_angle = np.degrees(np.arctan2(n[i] @ aim, w[i] @ aim))
        target_angle = (target_angle + 90) % 180 - 90
    roll = target_angle * ease(u / 0.52) + turn * ease((u - 0.45) / 0.55)
    return [
        [
            float(t),
            0.5 * width * v * (1.0 + 0.09 * sin(t * pi * 2)),
            0.5 * width * v * (1.0 - 0.09 * sin(t * pi * 2)),
            thickness * (v**0.86),
            float(r),
        ]
        for (t, v), r in zip(table, roll)
    ]


class _Guides:
    """Head-relative measurements and the guides built for one cut."""

    def __init__(self, head, cfg, overrides):
        self.head = head
        self.cfg = cfg
        self.overrides = overrides
        self.center = np.array(self.head["center"])
        self.rx, self.ry, self.rz = np.array(self.head["radii"])
        self.bottom = self.head.get("landmarks", {}).get("chin", self.center - [0, 0, self.rz])[2] - self.center[2]
        eye_points = [np.array(e["center"]) - self.center for e in self.head.get("eyes", {}).values()]
        self.eyes = np.mean(eye_points, 0) if eye_points else np.array([0.0, -self.ry * 0.7, -self.rz * 0.27])
        self.spacing = np.mean([abs(p[0]) for p in eye_points]) if eye_points else self.rx * 0.46
        self.eye = self.eyes[2] + self.cfg["bang_offset_mm"]
        self.top = self.rz + self.cfg["crown_volume_mm"]
        self.side = self.rx + self.cfg["side_volume_mm"]
        self.fore = self.ry + self.cfg["layered"]["fringe_depth_mm"]
        self.part = self.cfg["part"] * self.rx
        self.options = self.cfg["layered"]
        self.dress = self.cfg.get("dress")
        self.groups = self.dress and self.dress["flow"]
        self.atlas = self.dress and self.dress["flow"].get("atlas")
        self.root_z = self.top - 0.31 * self.rz
        self.root_y = -self.ry * 0.54
        self.result = {}
        self.eye_front = self.eyes[1]
        self.temple_plane = self.eye_front + self.options["profile_clearance_mm"]

    def clear_profile(self, p, width):
        # Front view fixes x and z. Push only in depth, with a smooth upper
        # envelope instead of individually clamping points at the eye boundary.
        if not self.options["profile_clearance_mm"]:
            return p
        z = p[:, 2] - self.eyes[2]
        local = np.abs(z) < self.rz * 0.19
        if not local.any():
            return p
        y = self.temple_plane + min(width * 0.28, 12) - p[:, 1] - 0.018 * z * z
        anchor = int(np.argmax(np.where(local, y, -np.inf)))
        if y[anchor] <= 0:
            return p
        out = p.copy()
        distance = (arc(p) - arc(p)[anchor]) * np.linalg.norm(np.diff(p, axis=0), axis=1).sum()
        out[:, 1] += y[anchor] * np.exp(-0.5 * (distance / (0.33 * self.rz)) ** 2)
        return out

    def jitter(self, family, idx, sign=1):
        def draw(k):
            return np.random.default_rng([self.cfg["seed"], family, idx, k]).uniform(-1, 1, 6)

        mix = self.cfg["symmetry"]
        return (mix * draw(0) + (1 - mix) * draw(1 if sign == 1 else 2)).tolist()

    def add(self, k, kind, path, axis, width, height, roll=0.0, aim=None, fit=True):
        if min(width, height) <= 0:
            return
        if self.dress:
            path = finish_path(self.cfg, kind, path)
            if kind in ("fringe", "cheek", "temple"):
                width *= self.dress["face_width"]
            if kind == "lace":
                width *= 0.44
                height *= 0.83
            if kind == "nape":
                height *= 0.72
            if kind == "cheek":
                width *= 0.96
            height *= 0.72 if kind in ("veil", "under", "lace", "nape") else 0.93
        axis = np.asarray(axis, float)
        profile = envelope(path, axis, kind, width, height, roll, aim)
        if kind in ("under", "veil"):
            for row in profile:
                gain = 1 - self.options["tip_thin" if kind == "under" else "veil_taper"] * ease(
                    (row[0] - 0.67) / 0.31
                )
                if self.dress:
                    gain *= 1 - self.dress["taper"] * ease((row[0] - 0.51) / 0.43)
                row[1:4] = [p * float(gain) for p in row[1:4]]
        self.result[k] = dict(
            group=kind, points=self.center + path, axis=axis, fit=fit, profile=profile, keep_front=kind == "fringe"
        )

    def attach(self, k, parent, t, across, offset, width=0.45, depth=0.42, roll=0.0, kind="thread"):
        if parent in self.result:
            self.result[k] = dict(
                group=kind,
                parent=parent,
                at=t,
                root_across=across,
                root_inset=0.26,
                width_scale=width,
                thickness_scale=depth,
                roll_deg=roll,
                tip_offset_mm=np.asarray(offset),
            )


def generate(head, cfg, overrides):
    guides = _Guides(head, cfg, overrides)
    fringe(guides)
    temples(guides)
    layers(guides)
    nape(guides)
    rear_veil(guides)
    outer_loops(guides)
    forelock(guides)
    return guides.result
