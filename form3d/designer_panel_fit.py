"""Fit one hair panel to the head and previously constructed surfaces."""

import numpy as np

from . import designer_layers as layers
from .designer_axis_flow import FlowPanel
from .designer_groom import ArcPanel, CurlPanel, DrapedPanel, clear_radial, fit
from .designer_hair_cage import (
    clear_contacts,
    layer,
    part_of,
    root_gap,
    seat_root,
    smooth_folds,
    subdivide,
    taper,
)
from .hair.geometry import length, smoother
from .validation import Problem, require


class PanelFit:
    """Keep the cage, placement constraints and measured corrections for one panel."""

    def __init__(self, panel, net, assembly):
        self.p = panel
        self.net = net
        self.layout = assembly.layout
        self.bob = assembly.bob
        self.mantle = assembly.mantle
        self.support = assembly.support
        self.prior = list(assembly.model.values())
        self.minimum = assembly.minimum
        self.clearance = assembly.clearance
        self.dome = getattr(self.p, "mantle", None)
        self.curl = isinstance(self.p, CurlPanel)
        self.attached = isinstance(self.p, DrapedPanel) and self.dome.part is not None
        self.returning = isinstance(self.p, ArcPanel) and self.p.sweep_back and self.mantle
        self.along_part = getattr(self.p, "parted", False)

    def seat(self):
        taper(self.net, self.minimum, not self.curl and not self.dome)
        reference = (
            self.net.vertices.copy()
            if self.bob and isinstance(self.p, ArcPanel) and self.p.view == "back"
            else None
        )
        cohesion = self.layout.get("cohesion", 0)
        if self.along_part:
            require(
                self.mantle and self.mantle.part and not self.mantle.seam,
                "arc.part 需要居中的 mantle.part",
            )
        if self.dome:
            if self.attached and cohesion and not self.p.course.spine:
                layers.settle(self.net, self.support + self.prior, self.dome, self.clearance, cohesion)
            self.lift = fit(self.net, self.support + self.prior, self.dome, self.clearance)
            if self.attached:
                layers.attach(
                    self.net, self.support + self.prior, self.dome, self.layout.get("seat", self.clearance)
                )
        elif self.along_part:
            self.lift = fit(self.net, self.support + self.prior, self.mantle, self.clearance)
            layers.attach(
                self.net, self.support + self.prior, self.mantle, self.layout.get("seat", self.clearance)
            )
        elif self.curl:
            self.lift = 0
            if self.bob and self.prior and "relief" in self.bob:
                up = np.array([0.0, 0.0, 1.0])
                seat_root(self.net, self.support + self.prior, up, 0.18, local=True)
        else:
            if self.returning:
                natural = self.net.vertices.copy()
            self.lift = layer(
                self.net,
                self.support + self.prior,
                self.p.view,
                self.clearance,
                spread=8
                if self.returning or (self.bob and self.bob.get("weave") and self.p.view == "back")
                else 13,
            )
            if self.returning:
                # A lock can leave the frontal silhouette and pass behind
                # it. At the temple the support direction turns outwards.
                frontal = self.net.vertices.copy()
                self.net.vertices[:] = natural
                fit(self.net, self.support + self.prior, self.mantle, self.clearance)
                weight = smoother((self.net.uv[:, 1] - 0.31) / 0.28)
                self.net.vertices[:] = frontal + weight[:, None] * (self.net.vertices - frontal)
                self.lift = float(length(self.net.vertices - natural).max())
        self.seated = (
            bool(self.support)
            and "seat" in self.layout
            and not self.dome
            and not self.curl
            and not self.along_part
        )
        if self.seated:
            seat_root(
                self.net,
                self.support + self.prior,
                self.p.z,
                self.layout["seat"],
                local=isinstance(self.p, FlowPanel),
            )
        self.fair = 0.0
        if isinstance(self.p, ArcPanel) and self.layout.get("fairDepth"):
            self.fair = layers.fair_depth(self.p, self.net, self.layout["fairDepth"])
        self.seating = 0.0
        # A covering rear arc can clear the centre of its support but
        # float off the shoulders, leaving a slot in the side profile.
        rear_arc = (
            self.bob and self.bob.get("weave") and isinstance(self.p, ArcPanel) and self.p.view == "back"
        )
        if (self.returning or rear_arc) and cohesion:
            self.seating = layers.seat_shoulder(
                self.net, self.support + self.prior, self.p.z, self.clearance, cohesion
            )
        if hasattr(self.p, "part_bias") and not self.p.parted:
            # Seat at full width before tapering each inlet. Scale
            # in its own tilted plane to preserve cap winding.
            cap = self.net.vertices[self.net.root]
            strength = 0.5 if self.p.bank else 0.33
            self.net.vertices[self.net.root] = cap + strength * (cap.mean(0) - cap)
        self.bundled = 0
        if cohesion and isinstance(self.p, FlowPanel) and self.net.splits:
            self.bundled = layers.bundle(self.p, self.net, cohesion)
        self.root_arc = layers.fair_root(self.net, self.p.z) if self.along_part else 0.0
        if getattr(self.p, "bows", None):
            self.net.vertices += self.p.bow_offsets(self.net)
        taper(self.net, self.minimum)
        self.relaxed = smooth_folds(self.net, self.minimum)
        self.coupled = 0.0
        if self.layout.get("level", 1):
            try:
                part_of(self.net, self.p.name)
            except Problem as exc:
                if reference is None or exc.code != "surface" or "location" not in exc.details:
                    raise
                self.coupled = layers.carry_sections(self.net, reference, self.p.z)
                part_of(self.net, self.p.name)

    def resolve_contacts(self, contact_points):
        # Apply collision corrections to the cage, then subdivide again
        # so an exported control mesh describes the actual preview.
        for attempt in range(12):
            if attempt and self.along_part:
                # Contact clearance may have raised a single row. Solve
                # the whole inlet again before constructing the surface.
                self.root_arc = max(self.root_arc, layers.fair_root(self.net, self.p.z, clearance_only=True))
            smooth = subdivide(self.net) if self.layout.get("level", 1) else self.net
            stats = taper(smooth, self.minimum)
            if smooth is not self.net:
                self.relaxed = max(self.relaxed, smooth_folds(smooth, self.minimum))
                stats = taper(smooth, self.minimum)
            part = part_of(smooth, self.p.name)
            contacts = {o.name: pts for o in self.prior + self.support if len(pts := contact_points(part, o))}
            hits = list(contacts)
            if not hits:
                break
            if self.dome or self.returning or self.along_part:
                self.lift += clear_radial(
                    self.net, np.vstack(list(contacts.values())), self.dome or self.mantle
                )
                continue
            if self.curl:
                if self.bob and "relief" in self.bob:
                    # Release a low shoulder without lifting the inlet
                    # along with it. Allow a small correction if the
                    # contact itself is on the base ring.
                    base = self.net.vertices[self.net.root].mean(0)
                    radius = length(self.net.vertices - base)
                    weight = smoother(radius / 10)
                    if np.min(length(np.vstack(list(contacts.values())) - base)) < 2:
                        weight = np.maximum(weight, 0.2)
                    self.net.vertices[:, 2] += 0.7 * weight
                else:
                    self.net.vertices[:, 2] += 0.7
                self.lift += 0.7
                continue
            self.lift += clear_contacts(
                self.net,
                np.vstack(list(contacts.values())),
                self.p.z,
                self.seated,
                local=isinstance(self.p, FlowPanel),
            )
        require(not hits, f"{self.p.name} 与 {hits} 相交，请调整发面次序或 depth")
        require(
            max((s["maxTurn"] for s in stats), default=0) < 85,
            f"{self.p.name} 发梢急折，请延长过渡段",
        )
        return part, smooth, stats

    def measurements(self, part, smooth, stats, original):
        forks = [smooth.vertices[j].mean(0).round(3).tolist() for j in smooth.forks]
        gap = (
            root_gap(smooth, self.support + self.prior, self.p.z, local=isinstance(self.p, FlowPanel))
            if self.support and not self.dome and not self.curl
            else None
        )
        if self.attached or self.along_part:
            gap = layers.root_distance(smooth, self.support + self.prior, self.dome or self.mantle)
        if self.curl and self.bob and self.prior:
            gap = root_gap(smooth, self.support + self.prior, np.array([0.0, 0.0, 1.0]))
        shift = None
        if original is not None:
            shift = float(length(self.net.vertices - original).max())
            limit = self.dome.balance.get("maxShift", 25)
            require(
                shift <= limit,
                f"{self.p.name} 联合避让后偏移 {shift:.2f} mm，超过 {limit} mm，请调整层深或厚度",
            )
        return {
            "id": self.p.name,
            "tips": self.p.ids,
            "forks": forks,
            "liftMm": round(self.lift, 2),
            "rootGapMm": round(gap, 3) if gap is not None else None,
            "shiftMm": round(shift, 3) if shift is not None else None,
            "bundleMm": round(self.bundled, 3),
            "fairDepthMm": round(self.fair, 3),
            "rootArcLiftMm": round(self.root_arc, 3),
            "shoulderSeatMm": round(self.seating, 3),
            "foldAdjustMm": round(self.relaxed, 3),
            "sectionRepairMm": round(self.coupled, 3),
            "minWidth": min((s["splitWidth"] for s in stats), default=None),
            "maxTurn": max((s["maxTurn"] for s in stats), default=None),
            "tipRiseMm": {
                key: round(
                    float(
                        smooth.vertices[pole, 2]
                        - min(
                            smooth.vertices[pole, 2],
                            smooth.vertices[grid, 2].mean(axis=(1, 2)).min(),
                        )
                    ),
                    3,
                )
                for key, (grid, pole) in zip(self.p.ids, smooth.tails)
            },
            "triangles": len(part.f),
        }
