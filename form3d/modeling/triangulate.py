"""Reconstruct root-to-tip 3-D flow directly from orthographic curve measurements."""

import numpy as np
from scipy.spatial.distance import cdist
from ..validation import require, fields, positive, vec
from ..geometry import basis
from ..strand_cards import resample


def align(line, drawing):
    # Monotone sequence alignment. Tangential foreshortening is allowed,
    # reversing the direction at a curl or swapping the endpoints is not.
    dist = cdist(line, drawing)
    n, m = dist.shape
    i, j = np.indices(dist.shape)
    arc = i / (n - 1) - j / (m - 1)
    cost = (
        dist**2
        + (arc * np.linalg.norm(np.diff(drawing, axis=0), axis=1).sum() * 0.10) ** 2
    )
    dp = np.full((n + 1, m + 1), np.inf)
    dp[0, 0] = 0.0
    for a in range(1, n + 1):
        for b in range(1, m + 1):
            dp[a, b] = cost[a - 1, b - 1] + min(
                dp[a - 1, b - 1], dp[a - 1, b], dp[a, b - 1]
            )
    seq = [[] for _ in range(n)]
    a, b = n, m
    while a and b:
        seq[a - 1].append(b - 1)
        _, a, b = min(
            (dp[u, v], u, v) for u, v in ((a - 1, b - 1), (a - 1, b), (a, b - 1))
        )
    seq[0] = [0]
    seq[-1] = [m - 1]
    return np.array([drawing[ids].mean(0) for ids in seq])


class Reconstruction:
    def __init__(self, ctx, spec):
        fields(spec, "fit part cameras center_mm curves smoothing")
        if "fit" in spec:
            require(
                not {"curves", "cameras", "center_mm"} & spec.keys(),
                "请选择已保存的配对或直接输入",
            )
            source = ctx.state["recipes"]["hair_fit." + spec["fit"]]["data"]
            curves = {
                k: source["curves"][k]
                for k, v in source["mapping"].items()
                if v == spec["part"]
            }
        else:
            source = spec
            curves = spec["curves"]
        self.smooth = positive(spec.get("smoothing", 5.0), "smoothing")
        self.center = vec(source["center_mm"])
        self.inputs = {}
        self.n = 41
        for key, stroke in curves.items():
            fields(stroke, "points_px view zone weight")
            angle, cx, cy, scale = source["cameras"][stroke["view"]]
            points = np.asarray(stroke["points_px"], float)
            require(
                points.ndim == 2
                and points.shape[1] == 2
                and len(points) > 1
                and np.isfinite(points).all(),
                "重建需要从根到梢的二维描线",
            )
            uv = (points - [cx, cy]) * [1, -1] / positive(scale, "pixels_per_mm")
            self.inputs[key] = (
                basis(angle)[:2],
                resample(uv, 2 * self.n - 1),
                positive(stroke.get("weight", 1.0), "weight"),
                scale,
            )
        require(len(self.inputs) >= 2, "一条发束至少需要两个不同方向的投影", "mapping")
        info = sum(w * ax.T @ ax for ax, _, w, _ in self.inputs.values())
        require(
            np.linalg.cond(info) < 1.0e3,
            "机位方向过于接近平行或相反，无法确定纵深",
            "mapping",
        )

    def path(self):
        n = self.n
        bend = np.diff(np.eye(n), n=2, axis=0)
        prior = np.kron(bend.T @ bend * self.smooth, np.eye(3))
        q = None
        for _ in range(6):
            matrix = prior.copy()
            rhs = np.zeros((n, 3))
            for axes, curve, importance, _ in self.inputs.values():
                target = curve[::2] if q is None else align(q @ axes.T, curve)
                weight = np.full(n, float(importance))
                if q is not None:
                    residual = np.linalg.norm(q @ axes.T - target, axis=1)
                    weight /= np.maximum(
                        1.0, residual / max(1.0, np.median(residual) * 2.5)
                    )
                weight[[0, -1]] *= 4.0
                matrix += np.kron(np.diag(weight), axes.T @ axes)
                rhs += (target @ axes) * weight[:, None]
            q = np.linalg.solve(matrix, rhs.ravel()).reshape(n, 3)
        return self.center + q

    def measure(self, line):
        result = {}
        for k, (axes, draw, _, scale) in self.inputs.items():
            uv = (line - self.center) @ axes.T
            x = cdist(resample(uv, 201), resample(draw, 201))
            result[k] = float((x.min(0).mean() + x.min(1).mean()) * 0.5 * scale)
        return result
