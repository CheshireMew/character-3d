"""Assemble fitted hair panels, weld matching inlets and check the entire cut."""

from dataclasses import replace

import numpy as np

from . import designer_axis_guard as guard
from . import designer_layers as layers
from .designer_axis_flow import FlowPanel
from .designer_groom import ArcPanel, DrapedPanel, Lining
from .designer_hair_cage import (
    ContactIndex,
    faces,
    part_of,
    smooth_folds,
    subdivide,
    taper,
    weld_roots,
)
from .designer_panel_fit import PanelFit
from .designer_panel_layout import layout_panels, seam_gap
from .geometry import Part
from .hair.geometry import length
from .validation import Problem, require


class PanelAssembly:
    def __init__(self, curves, layout, sections, head, tracking, bob):
        self.layout = layout
        self.bob = bob
        self.head = head
        self.tracking = tracking
        self.contact_points = ContactIndex()
        self.panels, self.mantle, self.index = layout_panels(curves, layout, sections, bob)
        self.report = []
        self.profiles = []
        self.nets = {}
        self.check_shape = "guard" in self.layout or "surface" in self.layout
        self.cages = {}
        self.model = {}
        self.halves = {}
        self.inlets = {}
        self.welds = []
        self.clearance = self.layout.get("clearance", 0.65)
        self.minimum = self.layout.get("minimum", 1)
        self.support = [p for k, p in (self.head or {}).items() if k in ("head", "face", "scalp")]
        self.collective = None

    def add(self, p):
        prior = list(self.model.values())
        if self.collective is None and isinstance(p, DrapedPanel):
            self.collective = layers.balance(self.panels, self.layout, self.support + prior, self.clearance)
        original = None
        if self.collective and p.name in self.collective:
            net, original = self.collective[p.name]
        else:
            net = p.net(self.layout)
        placement = PanelFit(p, net, self)
        placement.seat()
        part, smooth, stats = placement.resolve_contacts(self.contact_points)
        curl, dome = placement.curl, placement.dome
        self.cages[p.name] = net
        if isinstance(p, FlowPanel):
            p.material_uv = smooth.uv
            if self.tracking is not None and not curl:
                self.tracking[p.name] = (p, smooth)
        self.model[part.name] = p.finish(part) if isinstance(p, FlowPanel) else part
        if self.check_shape and not isinstance(p, Lining):
            if self.bob:
                self.nets[p.name] = p, smooth
            else:
                self.profiles.append((p, guard.tails(p, smooth)))
            if isinstance(p, FlowPanel) and not curl and not dome:
                self.inlets[p.name] = smooth.vertices[smooth.root]
        self.report.append(placement.measurements(part, smooth, stats, original))
        self._join_root(p, net, part, dome, placement.along_part)

    def _join_root(self, p, net, part, dome, along_part):
        source = getattr(p, "mate", getattr(p, "source", None))
        force_weld = along_part or "join" in getattr(p, "spec", {}).get("arc", {})
        if source and force_weld:
            require(source in self.cages, f"{p.name} 的共根发面 {source} 必须先生成")
        parted = isinstance(p, DrapedPanel) and p.anchor is not None and p.anchor <= 0 and not dome.seam
        if (
            self.layout.get("joinRoots")
            and (isinstance(p, ArcPanel) or parted)
            and source in self.cages
            and len(net.root)
        ):
            a = self.cages[source]
            if max(np.max(abs(k.vertices[k.root, 0])) for k in (a, net)) > 3:
                require(not force_weld, f"{p.name} 的发根已离开分缝")
                return
            level = self.layout.get("level", 1)
            joined, left = weld_roots(a, net, level)
            keys = ("hair." + source, part.name)
            nearby = self.support + [o for key, o in self.model.items() if key not in keys]
            for attempt in range(12):
                complete = subdivide(joined, joined=True) if level else joined
                taper(complete, self.minimum)
                smooth_folds(complete, self.minimum)
                combined = part_of(complete, source)
                hits = [o.name for o in nearby if len(self.contact_points(combined, o))]
                if not hits:
                    break
                # Move the shared inlet as a unit, preserving both skins.
                distance = length(joined.vertices - joined.vertices[joined.root].mean(0))
                normal = self.mantle.radial(joined.vertices) if dome or along_part else p.z
                joined.vertices += 0.25 * np.exp(-0.5 * (distance[:, None] / 10) ** 2) * normal
            require(not hits, f"{source} 拼合发根与 {hits} 相交")
            if level:
                part_of(joined, source)
            original_panel = self.index[source]
            original_panel.material_uv = complete.uv
            original_panel.joined = True
            self.model[keys[0]] = original_panel.finish(combined)
            self.model.pop(keys[1])
            self.cages[source] = joined
            self.cages.pop(p.name)
            for k, mask, slice_a in zip(keys, (left, ~left), (True, False)):
                self.halves[k] = Part(k, combined.v, combined.f[mask])
                section = slice(None, len(a.tails)) if slice_a else slice(len(a.tails), None)
                forks = slice(None, len(a.forks)) if slice_a else slice(len(a.forks), None)
                splits = slice(None, len(a.splits)) if slice_a else slice(len(a.splits), None)
                side = replace(
                    complete,
                    tails=complete.tails[section],
                    forks=complete.forks[forks],
                    splits=complete.splits[splits],
                )
                owner = self.index[k[5:]]
                if self.bob:
                    self.nets[owner.name] = owner, side
                for row in self.report:
                    if row["id"] == owner.name:
                        row["triangles"] = len(self.halves[k].f)
                        row["forks"] = [side.vertices[j].mean(0).round(3).tolist() for j in side.forks]
                for i, (panel, _) in enumerate(self.profiles):
                    if panel is owner:
                        self.profiles[i] = (owner, guard.tails(owner, side))
                self.inlets.pop(owner.name, None)
                if self.tracking is not None:
                    self.tracking[owner.name] = (owner, side)
            self.welds.append({"pair": source, "sharedVertices": len(joined.root)})

    def _shape_bob(self):
        from .designer_bob import reshape
        from .designer_bob_shape import Shape
        from .designer_groom import tuck_nape

        reach = None
        if "relief" in self.bob and self.head and "scalp" in self.head:
            # Seat and separate the locks first. Changing the hidden lip
            # must not change how much volume the crown is allocated.
            # The ear and neck can protrude past a spherical estimate.
            # Retract the new rim before changing the style of the whole cut.
            shape = Shape(self.bob)
            for reach in (1.0, 0.86, 0.7, 0.5):
                bed = tuck_nape(self.cages[Lining.name], self.mantle, self.head, reach)
                try:
                    part_of(bed, Lining.name)
                    skin = subdivide(bed) if self.layout.get("level", 1) else bed
                    fitted = part_of(skin, Lining.name)
                except Problem as exc:
                    if exc.code != "surface":
                        raise
                    continue
                seated = replace(fitted, v=shape.points(fitted.v, lining=True))
                if any(len(self.contact_points(seated, p)) for p in self.support):
                    continue
                self.cages[Lining.name] = bed
                self.model[fitted.name] = fitted
                next(r for r in self.report if r["id"] == Lining.name)["triangles"] = len(fitted.f)
                break
            else:
                reach = 0.0

        self.model, self.cages, checks, style_info = reshape(
            self.bob,
            self.model,
            self.cages,
            self.halves,
            self.nets,
            self.report,
            self.inlets,
            self.support,
            self.layout,
            self.head,
        )
        from . import designer_hair_review as review

        checks["emergence"] = review.emergence(self.model, self.cages, self.head)
        # Coverage from the scalp does not tell us whether a visible lock
        # or the underlying support is actually facing the camera.
        if "hair.underlayer" in self.model:
            x, y, z = self.model["hair.underlayer"].v.T
            mid = 0.5 * (x.min() + x.max())
            span = (x.max() - x.min()) * 0.15
            lo, hi = np.quantile(z, [0.015, 0.24])
            rect = [float(mid - span), float(lo), float(mid + span), float(hi)]
            sample = guard.visibility(self.model, [dict(view="back", rect=rect, panels=["underlayer"])], [])[
                0
            ]
            checks["nape"] = dict(rect=rect, supportFraction=sample["fraction"], visible=sample["visible"])
        if self.head and "scalp" in self.head:
            hair, _ = review.scene(self.model)
            checks["scalp"] = review.coverage(hair, self.head)
            checks["scalp"]["rimReach"] = reach
        else:
            checks["scalp"] = {"status": "unavailable", "reason": "noScalp"}
        return checks, style_info

    def finish(self, measurement):
        if self.bob:
            checks, style_info = self._shape_bob()
        logical = {**self.model, **self.halves}
        if measurement is not None:
            measurement.update(logical)
        count = sum(len(o.f) for o in self.model.values())
        basecount = sum(len(faces(c)) for c in self.cages.values())
        require(
            count <= self.layout.get("maxTriangles", 20000),
            f"共 {count} 个三角面，超出预算，请增大 step 或减少 columns",
        )
        gaps = {
            a + "/" + b: seam_gap(self.index[a], self.index[b], self.model, t)
            for a, b, t, *_ in self.layout.get("seams", [])
        }
        if "seamTolerance" in self.layout:
            require(
                max(gaps.values(), default=0) <= self.layout["seamTolerance"],
                "发根接缝超差，请增加覆盖或重叠量",
                gaps=gaps,
            )
        return (
            self.model,
            self.cages,
            {
                "panels": self.report,
                **(style_info if self.bob else {}),
                "rootWelds": self.welds,
                **(
                    {
                        "guard": checks
                        if self.bob
                        else guard.inspect(
                            self.profiles, logical, self.layout.get("guard", {}), self.head, self.inlets
                        )
                    }
                    if self.check_shape
                    else {}
                ),
                "seamGapsMm": gaps,
                "baseTriangles": basecount,
                "triangles": count,
                "level": self.layout.get("level", 1),
                "tips": sum(len(p.ids) for p in self.panels),
                "closed": True,
                "selfIntersections": 0,
                "panelIntersections": 0,
                "headChecked": bool(self.support),
            },
        )


def make(curves, layout, sections, head=None, *, tracking=None, measurement=None, bob=None):
    assembly = PanelAssembly(curves, layout, sections, head, tracking, bob)
    for p in assembly.panels:
        try:
            assembly.add(p)
        except Problem as exc:
            raise Problem(exc.code, f"{p.name}: {exc}", panel=p.name, order=p.ids, **exc.details) from exc
        except ValueError as exc:
            raise ValueError(f"{p.name}: {exc}") from exc
    return assembly.finish(measurement)
