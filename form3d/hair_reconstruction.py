"""Fit one 3-D haircut to frozen Form3D guide observations. Local units are mm."""

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .geometry import basis, require
from .hair_boundaries import chain
from .strand_cards import ease, resample, unit

SCALE = np.array([1.0, 1.17, 1.225])
EZ = np.array([0.0, 0.0, 1.0])
N = 61
T = np.linspace(0, 1, N)
CONF = {"strong": 1.0, "likely": 0.63, "tentative": 0.27, "single": 0.0}


def smooth(p, sigma=2.0):
    return gaussian_filter1d(p, sigma, axis=0, mode="nearest")


def soften(x, floor=0.0, r=4.0):
    return floor + np.logaddexp((x - floor) / r, 0.0) * r


def chart(p):
    """Hemisphere above the temples, continuous cylindrical coordinates below."""
    x = p / SCALE
    lower = np.minimum(x[..., 2:], 0.0)
    h = x - lower * EZ
    return unit(h) * 100 + lower * EZ, np.linalg.norm(h, axis=-1)


def frame(q):
    lower = np.minimum(q[..., 2:], 0.0) * EZ
    return unit(q - lower), lower


def surface(q, d):
    n, low = frame(q)
    return (low + n * np.asarray(d)[..., None]) * SCALE


def canonical(q):
    n, low = frame(q)
    return 100 * n + low


@dataclass
class Lock:
    key: str
    region: str
    target: np.ndarray
    widths: np.ndarray
    score: float
    parent: str = None
    join: float = 0.0
    evidence: list = field(default_factory=list)
    mirror: bool = False


class Reconstruction:
    def __init__(self, job):
        self.job = job
        root = Path(job["source"])

        def read(file, version):
            data = json.loads((root / file).read_text(encoding="utf-8-sig"))
            require(data["format"] == version and data["size"] == [1254, 1254], f"输入不匹配 {file}")
            return data

        spec = read("boundaries/Nyxie-Widths.json", "form3d.ribbon-input.1")
        bound = read("boundaries/drawings/Nyxie-Boundaries.json", "form3d.hair-boundaries.1")
        tree = read("branches/Nyxie-Tree.json", "form3d.hair-tree.1")
        links = read("links/Nyxie-Links.json", "form3d.hair-correspondence.1")
        self.owners = {k: x for v in tree["views"] for k, x in v["owner"].items()}
        self.info = {k: s for v in spec["views"] for k, s in v["locks"].items()}
        self.views = {v["id"]: v["name"] for v in bound["views"]}
        self.cameras = job["cameras"]
        self.uv = {}
        self.radii = {}
        self.contacts = []
        self.rank = {}
        for v in bound["views"]:
            _, cx, cy, scale = self.cameras[v["id"]]
            for i, k in enumerate(v["order"]):
                data = v["locks"][k]
                s = self.info[k]
                self.rank[k] = i / len(v["order"])
                p = resample(chain(data["guide"]), N)
                self.uv[k] = (p - [cx, cy]) * [1 / scale, -1 / scale]
                # Measure both fitted sides as well as their editable priors.
                edges = [resample(chain(data[b]), N) for b in ("left", "right")]
                distances = np.stack([np.linalg.norm(e - p, axis=1) for e in edges], 1)
                prior = np.array(s["widths"]) * s["width_scale"]
                w = PchipInterpolator(np.linspace(0, 1, len(prior)), prior)(T)
                self.radii[k] = (0.68 * w + 0.32 * np.minimum(distances, 1.4 * w)) / scale
            self.contacts.extend(v["crossings"])
        require(
            self.info.keys() == self.uv.keys() and set(self.owners.values()) == self.uv.keys(),
            "走向与边界不是同一版",
        )
        self.tracks = links["tracks"]
        self.locks = {}
        self.owner = {}
        self.fit = {}
        self.deferred = []
        self.order = []
        self.create()

    def projection(self, vid):
        return basis(self.cameras[vid][0])[:2]

    def seed(self, k):
        u, z = self.uv[k].T
        s = self.info[k]
        zone = s["zone"]
        view = k[0]
        # Infer a rear/front depth prior from the scalp, with a widening bell
        # below the temples. Only the measured components are hard data.
        drop = ease((12 - z) / 115)
        radius = 105 + 4 * self.rank[k] + 4 * drop
        if zone == "back":
            radius = 109 + 7 * self.rank[k] + 9 * drop
        if zone == "cheek":
            radius = 109 + 4 * drop
        if zone == "fan":
            radius = 113 + 0 * T
        if zone == "nape":
            radius = 103 + 13 * drop
        if zone == "outer":
            radius = 110 + 10 * drop
        if view == "S":
            radius = 112 + 15 * drop
        if zone == "curl":
            x = 0.65 * u - 0.35 * self.uv["B01"][:, 0]
            y = self.uv["S01"][:, 0] * 0.68
            z = np.mean([self.uv[f + "01"][:, 1] for f in self.views], 0)
            return np.c_[x, y, z]
        horizontal = 1.17 if view == "S" else 1.0
        rms = radius**2 - (u / horizontal) ** 2 - (np.maximum(z, 0) / SCALE[2]) ** 2
        depth = np.sqrt(soften(rms, 17.0**2, 730.0)) * (1.0 if view == "S" else 1.17)
        if zone == "nape" and view == "F":
            # Front-view nape locks pass *behind* the jaw on the near flanks.
            r = np.clip((abs(u[-1]) - 30) / 134, 0.0, 1.0)
            depth = (
                70 * (r - 0.60)
                - 88 * (1 - r) ** 1.15 * ease((T - 0.1) / 0.90)
                - 23.0 * ease((T - 0.62) / 0.38)
            )
            u = np.sign(u) * (0.54 * np.abs(u) + 0.46 * (93.0 + 26 * r)) * (
                1 - ease((T - 0.66) / 0.34)
            ) + u * ease((T - 0.66) / 0.34)
            z -= 12 * (1 - ease(T))
        if zone == "nape" and view == "B":
            depth = np.maximum(depth, 45 + 24 * (1 - T))
        if zone == "outer" and view == "S" and k in ("S27", "S28", "S30"):
            # The sweeping side ribbons stay on the near flank even where
            # they project across the centre of the rear plate.
            depth = soften(depth, 68 + 12 * np.sin(T * np.pi), 9.0)
            u *= 1 - 0.12 * ease((u - 48) / 65)
        if zone == "back" and view == "S":
            depth = np.maximum(depth, 35 + 25 * np.sin(T * np.pi))
            u *= 0.94
        if zone == "outer" and view in "FB":
            lateral = np.clip(abs(u[-1]) / 155, 0, 1.0)
            tip = 20 + 24 * (0.5 + 0.5 * np.sin(int(k[1:]) * 4.0))
            depth = depth * (1 - 0.89 * lateral * ease((T - 0.14) / 0.54)) + tip * 0.84 * lateral * ease(
                (T - 0.14) / 0.54
            )
            if k in ("F40", "F47", "F43", "F50", "F44", "F51"):
                drift = {"F40": -51, "F47": -51, "F43": -4, "F50": -4, "F44": 35, "F51": 35}[k]
                depth = 82 + (drift - 82) * ease(T / 0.73) - 15 * ease((T - 0.76) / 0.24)
                if k in ("F44", "F51"):
                    depth += 11.0 * ease((T - 0.79) / 0.21)
                curl = 21 if k in ("F44", "F51") else 13.0
                u -= np.sign(u) * curl * ease((T - 0.84) / 0.16)
            if k in ("F39", "F45", "F52", "F49", "F42"):
                depth -= 23.0 * ease((T - 0.09) / 0.4)
            if k in ("F46", "F53"):
                depth = -43 * ease(T / 0.8) + 46 * (1 - ease(T / 0.8))
                u -= np.sign(u) * 18.0 * ease((T - 0.74) / 0.26)
            if k in ("F06", "F07"):
                depth += 28 * np.sin(T * np.pi)
        if view == "F" and zone == "cheek":
            u += np.sign(u) * (9.0 * np.sin(np.pi * T) + 8.0 * ease(T / 0.55))
            depth -= 15.0 * ease((-z - 30.0) / 52.0)
        axes = basis(self.cameras[view][0])
        return np.column_stack([u, z, depth]) @ axes

    def priority(self, k):
        s = self.info[k]
        if s["zone"] == "curl":
            return 200.0
        if k in ("S42", "S47", "S48"):
            return 92.0 + self.rank[k]
        if k in ("F40", "F47", "F43", "F50", "F44", "F51"):
            return 95.0 + self.rank[k]
        return (
            {"nape": 0, "outer": 42, "fringe": 36, "cheek": 29, "back": 31, "fan": 30}[s["zone"]]
            + 18 * self.rank[k]
            + (max(0, np.max(abs(self.uv[k][:, 0])) - 118) * 0.9 if s["zone"] == "outer" else 0)
        )

    def create(self):
        # Opposed elevations define the dense front and rear sets. Use oblique
        # or side anchors only for the gaps, not one mesh per view fragment.
        for k in self.info:
            if k[0] == "F" or k[0] == "B" and int(k[1:]) not in (1, 27, 28, 31, 32, 37, 38, 39, 40):
                self.owner[k] = k
        # B29/30 carry the actual rear forks. Preserve them independently.
        for k in (
            "Q28",
            "Q87",
            "S61",
            "S02",
            "S03",
            "S04",
            "S05",
            "S27",
            "S28",
            "S29",
            "S30",
            "S32",
            "S34",
            "S37",
            "S39",
            "S42",
            "S47",
            "S48",
            "H10",
            "H11",
        ):
            self.owner[k] = k
        # Merge only observations that belong to the same 2-D tree node.
        for tr in self.tracks:
            group = list(dict.fromkeys(self.owners[k] for k in tr["members"]))
            chosen = [k for k in group if k in self.owner]
            if not chosen:
                continue
            for k in group:
                if k not in self.owner:
                    self.owner[k] = self.owner[chosen[0]]
        tracksets = defaultdict(list)
        for tr in self.tracks:
            for key in tr["members"]:
                k = self.owners[key]
                if k in self.owner and k != self.owner[k]:
                    tracksets[self.owner[k]].append((k, CONF[tr["grade"]]))
        for k, owner in self.owner.items():
            if k != owner:
                continue
            info = self.info[k]
            parent = self.owner.get(info["parent"])
            target = self.seed(k)
            lock = Lock(
                k,
                info["zone"],
                target,
                self.radii[k].copy(),
                self.priority(k),
                parent,
                info.get("join", 0.0),
                [(k, 1.0)],
            )
            self.locks[k] = lock
            for obs, weight in sorted(set(tracksets[k])):
                if obs[0] != k[0]:
                    self.attach(lock, obs, weight)
        # Resolve corroborating branch reports before adding symmetry priors.
        for k, s in self.info.items():
            if not s["parent"]:
                continue
            child = self.locks.get(self.owner.get(k))
            par = self.owner.get(s["parent"])
            if child and par and not child.parent and child.key != par:
                child.parent = par
                child.join = s["join"]
        # Missing side elevations are inferred by reflection, never by cloning
        # an entire front/back haircut. The two halves are optimized together.
        for k in list(self.locks):
            if not k.startswith("S"):
                continue
            a = self.locks[k]
            if a.key == "S61":
                continue
            if a.region == "fan":
                x0 = {"S02": 34, "S03": 29, "S04": 51, "S05": 77}[k]
                a.target[:, 0] = x0 * (0.11 + 0.89 * ease(T * 1.2))
                a.widths *= 1.38
            b = Lock(
                "M" + k[1:],
                a.region,
                a.target * [-1.0, 1.0, 1.0],
                a.widths[:, ::-1].copy(),
                a.score,
                "M" + a.parent[1:] if a.parent else None,
                a.join,
                list(a.evidence),
                True,
            )
            self.locks[b.key] = b
        # Assign isolated labels only as weak extra constraints on an existing
        # guide. Uncertain witnesses cannot independently create duplicates.
        for k, s in self.info.items():
            if k in self.owner:
                continue
            axis = self.projection(k[0])
            candidates = []
            for a in self.locks.values():
                if a.region != s["zone"] or any(
                    other[0] == k[0] and not a.mirror for other, _ in a.evidence
                ):
                    continue
                error = np.linalg.norm(a.target @ axis.T - self.uv[k], axis=1)
                cost = 0.55 * np.median(error) + 0.45 * np.mean(error[-10:])
                candidates.append((cost, a.key))
            if not candidates:
                continue
            err, best = min(candidates)
            if err < 39:
                self.owner[k] = best
                self.attach(self.locks[best], k, 0.16)
        self.layer_order()

    def attach(self, a, k, confidence):
        if a.region == "curl":
            a.evidence.append((k, confidence))
            return
        primary = a.key if not a.mirror else "S" + a.key[1:]
        plane = self.projection(k[0])
        offset = self.uv[k] - a.target @ plane.T
        # Robust, regularized orthographic triangulation. The anchor has a
        # much tighter tolerance than another drawing of the same hairstyle.
        delta = np.linalg.norm(offset, axis=1)
        weight = confidence * 1.95 / (1 + (delta / 39.0) ** 2)
        normal = basis(self.cameras[primary[0]][0])[2]
        corr = offset @ plane
        along = (corr @ normal)[:, None] * normal
        w = weight[:, None]
        update = along * w / (0.78 + w) + (corr - along) * w / (6.0 + w)
        a.target += smooth(update, 3.0) * (0.29 if a.region == "nape" else 0.87)
        apparent = self.radii[k].mean(1) / np.maximum(0.8, a.widths.mean(1))
        a.widths *= 1 + np.clip(apparent[:, None] - 1, -0.43, 0.55) * w / (3.0 + w)
        a.evidence.append((k, confidence))

    def layer_order(self):
        # Directed partial order. Stronger observations win conflicting views.
        graph = {k: set() for k in self.locks}

        def paths(u, v):
            seen = set()
            todo = [u]
            while todo:
                x = todo.pop()
                if x == v:
                    return True
                if x not in seen:
                    todo += list(graph[x])
                    seen.add(x)
            return False

        for k, a in self.locks.items():
            if a.parent:
                graph[k].add(a.parent)
        self.honored = []
        for c in sorted(
            self.contacts, key=lambda x: -(int(x["over"] in self.locks) + int(x["under"] in self.locks))
        ):
            u, v = [self.owner.get(c[t]) for t in ("under", "over")]
            if (
                not u
                or not v
                or u == v
                or paths(v, u)
                or self.locks[v].region == "nape"
                and self.locks[u].region != "nape"
            ):
                self.deferred.append(c)
                continue
            graph[u].add(v)
            self.honored.append(c)
        # Keep a parent's hidden fork and its daughter as adjacent as
        # allowed by the explicit overpasses.
        for _ in range(3):
            for a in self.locks.values():
                if a.parent:
                    a.score = self.locks[a.parent].score - 0.08
        while graph:
            busy = set().union(*graph.values())
            available = graph.keys() - busy
            require(available, "分叉依赖出现闭环")
            k = min(available, key=lambda k: (self.locks[k].score, k))
            self.order.append(k)
            del graph[k]
