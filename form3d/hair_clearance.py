"""Joint constrained fit of smooth, finite-width ribbons over the scalp.

All strands are unknowns of one convex problem. Each strand has a cubic
displacement field and a thickness factor. There is no per-vertex push-out.
"""

import clarabel
import numpy as np
from scipy import sparse
from scipy.interpolate import BSpline
from scipy.spatial import cKDTree

from .validation import require
from .hair_reconstruction import SCALE, N, T, frame, surface

DEGREE = 3
KNOTS = np.r_[np.zeros(3), np.linspace(0, 1, 5), np.ones(3)]
B = BSpline.design_matrix(T, KNOTS, DEGREE).toarray()
W = B.shape[1] + 1
D1 = np.diff(B, axis=0) * (N - 1)
D2 = np.diff(D1, axis=0) * (N - 1)
REGULAR = B.T @ B + 0.037 * (D1.T @ D1) + 0.0038 * (D2.T @ D2)


def contacts(locks, model):
    """Opposing samples in the *same* head chart, independent of depth."""
    m = len(locks)
    k = locks[0].samples.shape[1] // 2 + 1
    uv = np.stack([a.samples[:, :k] for a in locks])
    ij = cKDTree(uv.reshape(-1, 3)).query_pairs(2.28, output_type="ndarray")
    ij = ij[ij[:, 0] // (N * k) != ij[:, 1] // (N * k)]
    i, j = ij.T
    d = np.linalg.norm(uv.reshape(-1, 3)[i] - uv.reshape(-1, 3)[j], axis=1)
    lo = i // k
    hi = j // k
    # The near side and far side have the same surface parameterisation.
    up = np.stack([a.bulge[:, :k] for a in locks]).reshape(-1)[i]
    down = np.stack([a.bulge[:, :k] for a in locks]).reshape(-1)[j]
    tilt = np.stack([a.tilt[:, :k] for a in locks]).reshape(-1)
    gap = 0.38 + tilt[i] - tilt[j] - 0.07 * d
    # Reduce co-located samples with the same two spline rows.
    row = lo * (N * m) + hi
    _, index, inv = np.unique(row, return_index=True, return_inverse=True)
    inv = inv.ravel()

    def high(val):
        a = np.full(index.size, -np.inf)
        np.maximum.at(a, inv, val)
        return a

    top, bottom, margin = high(up), high(down), high(gap)
    if model.overlap == "internal":
        # Keep ordered mid-surfaces. Share at most part of the local thickness,
        # capped even for very thick locks. Visibility is tested on the solids.
        share = np.minimum(0.63, 2.0 / np.maximum(1e-6, top + bottom))
        # Leave room to seat each fork on its parent without pushing either
        # tip away from the design. A pre-existing intersection at the root
        # would prevent the final attachment adjustment.
        fork = np.array([bool(a.parent) for a in locks])[:, None] & (T < 0.25)
        joint = fork.ravel()[lo[index]] | fork.ravel()[hi[index]]
        # An explicit ink crossing describes a visible strand on top, even
        # when a third sheet currently obscures the intersection itself.
        protected = joint | model.ordered[lo[index] // N, hi[index] // N]
        share[protected] = 0.
        top *= 1 - share
        bottom *= 1 - share
        margin[~protected] -= 0.24
    return lo[index], hi[index], top, bottom, margin


def program(locks):
    # Penalise a rigid depth shift less than a change of slope or bending.
    # Projection terms protect silhouette regions where radial motion has
    # a large image-space footprint.
    blocks = []
    linear = []
    for a in locks:
        M = np.zeros((W, W))
        M[-1, -1] = N * 11.0
        mat = frame(a.q)[0] * SCALE @ a.camera.T
        weight = 0.5 + np.sum(mat**2, axis=1)
        ideal = surface(a.q, a.rest) @ a.camera.T
        loss = ideal - a.plan @ a.camera.T
        M[:-1, :-1] = REGULAR + (B.T * weight) @ B
        v = np.zeros(W)
        v[:-1] = B.T @ np.sum(loss * mat, axis=1)
        if a.internal:
            # Penalise actual projection errors in all observed views. A
            # secondary drawing may show only part of the lock: match each
            # observed point to its nearest projected section, not by index.
            base = surface(a.q, a.rest)
            direction = frame(a.q)[0] * SCALE
            for camera, curve, confidence in a.targets:
                projected = base @ camera.T
                distance, j = cKDTree(projected).query(curve)
                weight = confidence / (1 + (distance / 23.0) ** 2)
                gradient = direction[j] @ camera.T
                residual = projected[j] - curve
                M[:-1, :-1] += (B[j].T * (weight * (gradient**2).sum(1))) @ B[j]
                v[:-1] += B[j].T @ (weight * (residual * gradient).sum(1))
        # Penalize changes in tangent and bending in the original drawing,
        # not just oscillations of the radius in the head chart. The signed
        # finite differences distinguish a drawn curl from a new kink.
        A = mat[:, :, None] * B[:, None, :]
        diff = ideal - a.reference @ a.camera.T
        for d, weight in ((1, 2.2), (2, 20.0)):
            h = 4
            J = A
            e = diff
            for _ in range(d):
                J = J[h:] - J[:-h]
                e = e[h:] - e[:-h]
            J = J.reshape(-1, B.shape[1])
            M[:-1, :-1] += weight * J.T @ J
            v[:-1] += weight * J.T @ e.ravel()
        # A supported root and a freely tapered tip. The support is a
        # one-sided inequality. The attraction can yield to overpasses.
        if not a.parent:
            pull = 1.8 * np.exp(-((T / 0.2) ** 2))
            M[:-1, :-1] += (B.T * pull) @ B
            v[:-1] += B.T @ (pull * (a.rest - a.floor - 1.0))
        v[-1] = -M[-1, -1]
        blocks.append(M)
        linear.append(v)
    P = sparse.block_diag(blocks, format="csc")
    b = np.concatenate(linear)
    # Couple the child root to the underside of its parent. This term
    # acts on both curves, including their relative roll at the fork.
    parents = {a.key: a for a in locks}
    family = [a for a in locks if a.parent]
    if family:
        i = np.array([a.location * N for a in family])
        j = np.array([parents[a.parent].location * N + a.origin for a in family])
        y = np.array([parents[a.parent].depth[a.origin] for a in family])
        rest = np.stack([a.rest for a in locks]).ravel()
        G = matrix(i, j, y * 0, y, len(locks))
        P = P + G.T @ (G * 1600)
        b += 1600 * G.T @ (rest[i] - rest[j] + 0.42)
    return sparse.triu(P, format="csc"), b


def matrix(i, j, x, y, n):
    # Lower top <= higher underside. Last control is the thickness scale.
    mat1 = np.c_[B[i % N], x]
    mat2 = np.c_[-B[j % N], y]
    cols = np.arange(W)
    idx = np.c_[(i // N)[:, None] * W + cols, (j // N)[:, None] * W + cols]
    values = np.c_[mat1, mat2]
    A = sparse.csr_matrix(
        (values.ravel(), idx.ravel(), np.arange(0, values.size + 1, W * 2)),
        shape=(len(i), n * W),
    )
    A.eliminate_zeros()
    return A


def solve(locks, contacts, extra=()):
    m = len(locks)
    rest = np.stack([a.rest for a in locks]).ravel()
    floor = np.stack([a.floor for a in locks]).ravel()
    depth = np.stack([a.depth for a in locks]).ravel()
    i, j, x, y, g = contacts
    if extra:
        u, v, dx, dy, delta = np.array(extra).T
        i, j = np.r_[i, u.astype(int)], np.r_[j, v.astype(int)]
        x, y, g = np.r_[x, dx], np.r_[y, dy], np.r_[g, delta]
    h = rest[j] - rest[i] - g
    band = 9
    n = (N + band - 1) // band
    key = ((i // N) * n + i % N // band) * (m * n) + ((j // N) * n + j % N // band)
    _, group = np.unique(key, return_inverse=True)
    group = group.ravel()
    P, b = program(locks)
    opts = clarabel.DefaultSettings()
    opts.verbose = False
    opts.tol_gap_rel = 2e-6
    opts.tol_feas = 1e-7
    opts.max_threads = 1
    opts.max_iter = 85
    # Set of currently binding inequalities. Test *all* samples after
    # every solve. Keep previously violated constraints until feasible.
    I = sparse.eye(m, format="csr")
    H = sparse.kron(I, np.eye(W)[-1:], format="csr")
    D = (
        sparse.kron(I, np.c_[-B, np.zeros(N)], format="csr")
        + sparse.diags(depth) @ H[np.arange(m * N) // N]
    )
    limits = sparse.vstack([H, -H], format="csr")
    locked = np.full(m * N, False)
    active = np.zeros(len(i), bool)
    z = np.zeros(m * W)
    z[W - 1 :: W] = 1.0
    for step in range(19):
        r = z.reshape(m, W)
        shift = (r[:, :-1] @ B.T).ravel()
        L = r[:, -1]
        err = shift[i] - shift[j] + x * L[i // N] + y * L[j // N] - h
        low = floor - rest + D @ z
        if step and max(err.max(initial=0), low.max()) < 0.018:
            break
        # For a fixed group, the largest deficit defines a cutting plane.
        top = np.full(group.max(initial=-1) + 1, -np.inf)
        np.maximum.at(top, group, err)
        active |= (err >= top[group] - 1e-7) & (err > 0.008)
        padded = np.pad(
            low.reshape(m, N), ((0, 0), (0, n * band - N)), constant_values=-np.inf
        )
        peaks = (
            padded.reshape(-1, band).max(1).repeat(band).reshape(m, -1)[:, :N].ravel()
        )
        locked |= (low >= peaks - 1e-7) & (low > 0.008)
        pair = matrix(i[active], j[active], x[active], y[active], m)
        A = sparse.vstack([limits, D[locked], pair], format="csc")
        rhs = np.r_[np.ones(m), np.full(m, -0.45), (rest - floor)[locked], h[active]]
        problem = clarabel.DefaultSolver(
            P, b, A, rhs, [clarabel.NonnegativeConeT(len(rhs))], opts
        )
        result = problem.solve()
        require(
            str(result.status) in ("Solved", "AlmostSolved"),
            f"不能在保持曲线的条件下分配空间 {result.status}",
        )
        z = np.array(result.x)
    else:
        raise ValueError("曲线约束未收敛")
    for a, c in zip(locks, z.reshape(m, W)):
        a.scale = c[-1]
        a.r = a.rest + B @ c[:-1]
        a.points = surface(a.samples, a.r[:, None] + a.tilt + a.bulge * a.scale)
    return {
        "steps": step,
        "pairs": len(i),
        "active": int(active.sum()),
        "residual_mm": round(float(max(0.0, low.max(), err.max(initial=0))), 4),
    }
