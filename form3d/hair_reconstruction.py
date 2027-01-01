"""Fit one 3-D haircut to frozen Form3D guide observations. Local units are mm."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .geometry import basis
from .validation import require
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
        self.overlap = job.get("overlap", "internal")
        require(self.overlap in ("internal", "strict"), "overlap 需要 internal 或 strict")
        root = Path(job["source"])

        def read(file, version):
            data = json.loads((root / file).read_text(encoding="utf-8-sig"))
            require(
                data["format"] == version and data["size"] == [1254, 1254],
                f"输入不匹配 {file}",
            )
            return data

        spec = read("boundaries/Nyxie-Widths.json", "form3d.ribbon-input.1")
        bound = read(
            "boundaries/drawings/Nyxie-Boundaries.json", "form3d.hair-boundaries.1"
        )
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
                self.uv[k].setflags(write=False)
                # Measure both fitted sides as well as their editable priors.
                edges = [resample(chain(data[b]), N) for b in ("left", "right")]
                distances = np.stack([np.linalg.norm(e - p, axis=1) for e in edges], 1)
                prior = np.array(s["widths"]) * s["width_scale"]
                w = PchipInterpolator(np.linspace(0, 1, len(prior)), prior)(T)
                self.radii[k] = (
                    0.68 * w + 0.32 * np.minimum(distances, 1.4 * w)
                ) / scale
            self.contacts.extend(v["crossings"])
        require(
            self.info.keys() == self.uv.keys()
            and set(self.owners.values()) == self.uv.keys(),
            "走向与边界不是同一版",
        )
        self.tracks = links["tracks"]
        self.locks = {}
        self.owner = {}
        self.deferred = []
        self.order = []
        self.create()
        # Solids are assembled in layer order, followed by crown accents.
        self.solid_keys = sorted(self.order, key=lambda key: self.locks[key].region == "curl")
        positions = {k: i for i, k in enumerate(self.solid_keys)}
        self.ordered = np.zeros((len(positions), len(positions)), dtype=bool)
        for mark in self.honored:
            i, j = (positions[self.owner[mark[tag]]] for tag in ("under", "over"))
            self.ordered[i, j] = self.ordered[j, i] = True

    def projection(self, vid):
        return basis(self.cameras[vid][0])[:2]

    def seed(self, k):
        """Leave the two drawn coordinates alone. Estimate only the missing depth."""
        u, z = self.uv[k].T
        zone = self.info[k]["zone"]
        view = k[0]
        axes = basis(self.cameras[view][0])
        if zone == "curl":
            others = [self.uv[b] for b in self.uv if self.info[b]["zone"] == zone]
            side = next(
                (
                    self.uv[b]
                    for b in self.uv
                    if b[0] == "S" and self.info[b]["zone"] == zone
                ),
                None,
            )
            return np.c_[
                u,
                side[:, 0] * 0.66 if side is not None else np.zeros(N),
                np.mean(others, axis=0)[:, 1],
            ]
        drop = ease((22 - z) / 130)
        radial = {
            "fringe": 110,
            "cheek": 109,
            "fan": 115,
            "outer": 116,
            "back": 112,
            "nape": 106,
        }[zone]
        radial += ({"outer": 15, "nape": 13, "back": 12}.get(zone, 3)) * drop
        spread = np.linalg.norm(axes[0] * SCALE)
        inside = radial**2 - (u / spread) ** 2 - (np.maximum(z, 0) / SCALE[2]) ** 2
        d = np.sqrt(soften(inside, 22**2, 850)) * np.linalg.norm(axes[2] * SCALE)
        if zone == "nape":
            # The lower row wraps behind the jaw in the frontal drawing.
            if view == "F":
                d = -np.sqrt(soften((109 - 9 * drop) ** 2 - u**2, 22**2, 1200)) * 1.17
                d += 70 * ease((abs(u) - 84) / 72)
            elif view == "B":
                d = np.sqrt(soften((118 + 5 * drop) ** 2 - u**2, 52**2, 1450)) * 1.17
        if view == "S":
            if zone == "fan":
                d = (7 + 60 * ease((z[0] - 96) / 38) + 17 * abs(u[0]) / 95) * ease(
                    T * 1.35
                ) + 7
            elif zone in ("back", "outer"):
                d = soften(d, (43 if zone == "back" else 71) + 9 * np.sin(np.pi * T), 9)
                if zone == "back":
                    d *= 0.15 + 0.85 * ease(T / 0.49)
        if zone == "cheek" and view == "F":
            d = smooth(d, 6.8)
            d -= 17 * ease((-z - 22) / 82)
            d = soften(d, 46 - 20 * ease((abs(u) - 90) / 27), 5.5)
        if zone == "back" and view == "B":
            d -= 8 * ease((63 - z) / 80)
        if zone == "outer" and view in "FB":
            d = (1 - ease((abs(u) - 80) / 72) * 0.74) * d + 16 * ease(
                (abs(u) - 90) / 56
            )
        return np.column_stack([u, z, smooth(d, 3.8)]) @ axes

    def priority(self, k):
        zone = self.info[k]["zone"]
        base = {
            "nape": 0,
            "cheek": 22,
            "fringe": 39,
            "back": 32,
            "fan": 39,
            "outer": 29,
            "curl": 200,
        }[zone]
        if zone == "nape" and k[0] == "B":
            base += 8
        if zone == "nape":
            base += 37 * ease((np.max(abs(self.uv[k][:, 0])) - 93) / 66)
        if zone == "back" and k[0] == "S":
            base = 37.0
        if zone == "outer":
            base += 24 * ease((np.max(abs(self.uv[k][:, 0])) - 112) / 55)
        return base + 16 * self.rank[k]

    def identities(self):
        # Paired experiments freeze the discrete matching only. No 3-D coordinates,
        # per-lock shape overrides or ordering from the prior solver are read here.
        if self.job.get("previous"):
            path = Path(self.job["previous"]) / "Nyxie-3D.json"
            old = json.loads(path.read_text(encoding="utf-8"))
            require(
                old["cameras"] == self.cameras
                and set(old["observations"]) | set(old["unassigned"]) == self.uv.keys(),
                "两次实验的相机或二维发束集合不同",
            )
            self.owner.update(old["observations"])
            self.parents = {k: s["parent"] for k, s in old["locks"].items()}
            for k, s in old["locks"].items():
                observations = {}
                for v in s["views"]:
                    obs = v["id"]
                    observations[obs] = max(observations.get(obs, 0), v["weight"])
                yield k, list(observations.items()), s["reflected"]
            return
        # Without an earlier study, use the owners and confidence of the frozen tracks.
        groups = {k: {k: 1.0} for k in self.info}
        for tr in self.tracks:
            group = list(dict.fromkeys(self.owners[x] for x in tr["members"]))
            ranked = sorted(group, key=lambda k: "FBSQH".index(k[0]))
            for k in ranked[1:]:
                if k[0] != ranked[0][0] and k not in self.owner and k in groups:
                    if k[0] == "B" and self.info[k]["zone"] in ("back", "nape"):
                        continue
                    anchor = self.owner.get(ranked[0], ranked[0])
                    if any(a[0] == k[0] for a in groups[anchor]):
                        continue
                    self.owner[k] = anchor
                    groups[anchor][k] = CONF[tr["grade"]]
                    del groups[k]
        self.owner.update({k: k for k in groups})
        self.parents = {k: self.owner.get(self.info[k]["parent"]) for k in groups}
        for k, v in groups.items():
            yield k, list(v.items()), False

    def create(self):
        for k, evidence, reflected in self.identities():
            source = evidence[0][0]
            data = self.info[source]
            target = self.seed(source)
            widths = self.radii[source].copy()
            if reflected:
                target[:, 0] *= -1
                widths = widths[:, ::-1].copy()
            lock = Lock(
                k,
                data["zone"],
                target,
                widths,
                self.priority(source),
                self.parents[k],
                data.get("join", 0.0),
                evidence,
                reflected,
            )
            lock.source = source
            self.locks[k] = lock
            if lock.region == "curl":
                continue
            # Fit all useful secondary observations at once, along the primary
            # camera ray. A mirror has a reflected camera, not a different curve.
            normal = basis(self.cameras[source[0]][0])[2].copy()
            if reflected:
                normal[0] *= -1
            loss, weight = np.zeros(N), np.full(N, 0.41)
            for obs, confidence in evidence[1:]:
                plane = self.projection(obs[0])
                if reflected and obs[0] == "S":
                    continue
                diff = self.uv[obs] - target @ plane.T
                ray = plane @ normal
                robust = confidence / (1 + np.sum(diff**2, axis=1) / 45**2)
                weight += robust * (ray @ ray)
                loss += (diff @ ray) * robust
            lock.target += (
                smooth(loss / weight, 5.5)[:, None]
                * normal
                * (0.91 if lock.region in ("outer", "nape") else 1.05)
            )
        # Set the depth of the broad zones in the same camera space as
        # the fitted guides, before layers and widths are solved together.
        for a in self.locks.values():
            view = a.source[0]
            if a.region == "outer" and view in "FB":
                u, z = self.uv[a.source].T
                rise = ease((z - 74) / 35) * ease((abs(u) - 4) / 25)
                a.target[:, 1] -= np.sign(a.target[:, 1]) * (20 * rise)
            if a.region == "fan" and view == "S":
                a.target[:, 0] *= 0.8
            if a.region == "nape" and view == "B":
                a.target[:, 1] -= 15 * ease((-a.target[:, 2] - 22) / 80)
        self.layer_order()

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
            self.contacts,
            key=lambda x: (
                -(int(x["over"] in self.locks) + int(x["under"] in self.locks))
            ),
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
