"""Quasistatic editing of sampled rods in mm. Preserve rest bends, twist and edge lengths."""
from dataclasses import replace
import warnings

import numpy as np
from scipy.sparse import bmat, csc_matrix, diags, eye, kron
from scipy.sparse.linalg import MatrixRankWarning, spsolve

from .hair.geometry import arc, ease, length, unit
from .validation import Problem, fields, positive, require


def difference(n):
    return diags([-1., 1.], [0, 1], shape=(n-1, n), format="csr")


def energy(lock, material):
    """On displacements, so a zero load preserves every pre-existing curl."""
    fields(material, "root body tip curl bend_mm twist")
    weight = {k: positive(material.get(k, v), k) for k, v in
              dict(root=4., body=1., tip=.65, curl=1.7, bend_mm=15., twist=1.).items()}
    p = lock.points
    s = arc(p)
    edge = np.diff(p, axis=0)
    ds = length(edge)
    require(ds.min() > 1e-6, f"{lock.key} 相邻导向点重合", "degenerate")
    n = len(s)
    # Three zones, with local reinforcement where the original rod curls.
    k = (weight["root"] + (weight["body"]-weight["root"])*ease(s/.30)
         + (weight["tip"]-weight["body"])*ease((s-.72)/.28))
    mid = .5*(ds[1:]+ds[:-1])
    curvature = length(np.diff(unit(edge), axis=0))/mid
    k[1:-1] *= 1+(weight["curl"]-1)*ease(curvature*30.)
    D = difference(n)
    gradient = diags(1/ds) @ D
    K = diags(1/mid) @ difference(n-1) @ gradient
    h = .5*(mid[1:]+mid[:-1])
    J = diags(1/h) @ difference(n-2) @ K
    bend = K.T @ diags(k[1:-1]*mid) @ K
    bend += weight["bend_mm"]**2 * (J.T @ diags(h) @ J)
    # HairLab roll is measured about a parallel-transport frame.
    twist = D.T @ diags(.5*(k[1:]+k[:-1])*weight["twist"]/ds) @ D
    twist += 6.**2 * (K.T @ diags(mid) @ K)
    masses = np.r_[ds[0]/2, mid, ds[-1]/2]
    return ds, D, bend, twist, masses


def equilibrium(p, ds, D, H, force, anchors):
    """Successive equality-constrained solves. Do not stretch to satisfy unreachable pins."""
    n = len(p)
    fixed = np.zeros(n, bool)
    load = np.zeros_like(p)
    for j, shift in anchors.items():
        fixed[j], load[j] = True, shift
    pins = np.flatnonzero(fixed)
    for i, j in zip(pins, pins[1:]):
        require(length(p[j]+load[j]-p[i]-load[i]) <= ds[i:j].sum()+1e-8,
                f"固定点 {i} 到 {j} 之间发长不足，减小位移或释放发梢", "unreachable")
    active = ~(fixed[1:] & fixed[:-1])
    free = ~fixed
    xyz = free.repeat(3)
    linear = kron(H[free][:, free], eye(3), format="csc")
    G = kron(D[active][:, free], eye(3), format="csr")
    nr = int(active.sum())
    rows = np.arange(nr).repeat(3)
    cols = np.arange(3*nr)
    u = np.zeros_like(p)
    steps = max(1, int(np.ceil(length(load).max()/5.)))
    # A small proximal term stabilizes nearly straight configurations. Its
    # contribution disappears at equilibrium. Reduce the step if it oscillates.
    for scale in np.linspace(1/steps, 1., steps):
        u[fixed] = load[fixed]*scale
        damp = 1e-8
        last = np.inf
        for _ in range(80):
            edges = np.diff(p+u, axis=0)[active]
            err = ds[active]-length(edges)
            A = csc_matrix((unit(edges).ravel(), (rows, cols)), shape=(nr, 3*nr)) @ G
            M = bmat([[linear+damp*eye(linear.shape[0]), A.T], [A, None]], format="csc")
            rhs = np.r_[(scale*force-H@u)[free].ravel(), err]
            with warnings.catch_warnings():
                warnings.simplefilter("error", MatrixRankWarning)
                try:
                    step = spsolve(M, rhs)[:xyz.sum()].reshape(-1, 3)
                except MatrixRankWarning as error:
                    raise Problem("constraint", "发束约束奇异，请调整控制点或释放发梢") from error
            size = float(length(step).max())
            require(np.isfinite(size), "发束约束无解", "constraint")
            if size > last*1.05:
                damp = min(.5, max(1e-5, damp*4))
            u[free] += step*min(1., 4./max(size, 1e-12))
            last = size
            if size < 2e-5 and abs(err).max() < 1e-8:
                break
    residual = abs(length(np.diff(p+u, axis=0))-ds).max()
    require(residual < 1e-7 and last < .03, "弯曲约束未收敛，请调整控制点、位移或固定范围",
            "constraint", length_error_mm=float(residual), step_mm=last)
    return p+u


def torsion(H, moments, prescribed):
    roll = np.zeros(len(moments))
    fixed = np.zeros(len(roll), bool)
    for i, angle in prescribed.items():
        fixed[i], roll[i] = True, angle
    free = ~fixed
    roll[free] = spsolve(H[free][:, free].tocsc(), (moments-H@roll)[free])
    return roll


def drag(lock, station, delta, angle, pin_tip, material):
    ds, D, B, T, mass = energy(lock, material)
    n = len(mass)
    # Hold a short collar and optionally the tip including its tangent.
    root = min(max(1, round(.035*(n-1))), n//4)
    fixed = list(range(root+1))
    if pin_tip:
        fixed += list(range(n-1-max(1, round(.018*(n-1))), n))
    require(0 <= station < n and station not in fixed, f"{lock.key} 控制站在固定区或超出范围")
    p = lock.points
    if np.any(delta):
        anchors = dict.fromkeys(fixed, np.zeros(3))
        anchors[station] = delta
        # A free tail would otherwise have an almost unrestrained swing mode.
        # Give it a soft translation goal while keeping the handle exact.
        k = mass/(115. if pin_tip else 18.)**4
        goal = np.zeros_like(p) if pin_tip else ease(arc(p)/arc(p)[station])[:, None]*delta
        p = equilibrium(p, ds, D, B+diags(k), k[:, None]*goal, anchors)
    profile = lock.profile.copy()
    if angle:
        pins = dict.fromkeys(fixed, 0.)
        pins[station] = angle
        profile[:, 3] += torsion(T+diags(mass/70.**2), np.zeros(n), pins)
    return replace(lock, points=p, profile=profile)


def sample(p, q, a):
    return np.column_stack([np.interp(p, q, component) for component in a.T])


def field(lock, at, delta, angle, radius, pin_tip, material):
    """Soft, arclength-centred load for simultaneous edits across different cuts."""
    ds, D, B, T, mass = energy(lock, material)
    s = arc(lock.points)
    u = np.exp(-.5*((s-at)/radius)**2)*ease(s/.22)
    if pin_tip:
        u *= ease((1-s)/.22)
    pins = [0, 1] + ([-2, -1] if pin_tip else [])
    p = lock.points
    if np.any(delta):
        k = mass/17.**4
        p = equilibrium(p, ds, D, B+diags(k), (u*k)[:, None]*delta, dict.fromkeys(pins, np.zeros(3)))
    profile = lock.profile.copy()
    if angle:
        k = mass/14.**2
        profile[:, 3] += torsion(T+diags(k), k*u*angle, dict.fromkeys(pins, 0.))
    return replace(lock, points=p, profile=profile)


def frame_at(lock, s):
    w, normal = lock.frames()
    t = arc(lock.points)
    x = unit(sample(s, t, w))
    z = unit(np.cross(x, sample(s, t, normal)))
    return np.stack((x, np.cross(z, x), z), axis=-1)


def follow(lock, old, new, weight, at, material):
    """Transport an attached detail in the parent's rotating frame, then relax its rod.
    Neighbours receive a weaker translation field, not the rotation of a distant offset.
    """
    ds, D, B, T, mass = energy(lock, material)
    p = lock.points
    t = arc(p)
    attached = at is not None
    s = at+(1-at)*t if attached else t
    a, b = arc(old.points), arc(new.points)
    base = sample(s, a, old.points)
    dest = sample(s, b, new.points)
    if attached:
        R = frame_at(new, s) @ frame_at(old, s).transpose(0, 2, 1)
        goal = dest + np.einsum("ijk,ik->ij", R, p-base) - p
    else:
        goal = weight*(dest-base)
        goal *= ease(t/.23)[:, None]
    # Local target forces are soft. A split root is an exact material attachment.
    spring = mass/(9. if attached else 16.)**4
    pins = {0: goal[0]} if attached else {0: np.zeros(3), 1: np.zeros(3)}
    q = equilibrium(p, ds, D, B+diags(spring), spring[:, None]*goal, pins)
    out = replace(lock, points=q, profile=lock.profile.copy())
    if attached:
        ref = np.einsum("ijk,ik->ij", R, lock.frames()[0])
        w, normal = out.frames()
        phi = np.degrees(np.unwrap(np.arctan2((ref*normal).sum(1), (ref*w).sum(1))))
    else:
        phi = weight*np.interp(s, a, new.profile[:, 3]-old.profile[:, 3])
    stiffness = mass/8.**2
    out.profile[:, 3] += torsion(T+diags(stiffness), phi*stiffness, {0: phi[0]})
    return out


class Bundle:
    """Coupled, gravity-loaded equilibrium for equal-resolution guide lines.

    Use the same bending, roll and lumped mass matrices as drag and follow.
    Parameterise by link directions to enforce inextensibility even while
    contacts change. The first two vertices pin the follicle and its tangent.
    """
    def __init__(self, locks, material, gravity):
        self.locks = locks
        self.gravity = gravity
        tables = [energy(lock, material) for lock in locks]
        self.ds = np.stack([a[0] for a in tables])
        self.B = np.stack([a[2].toarray() for a in tables])
        self.T = [a[3] for a in tables]
        self.mass = np.stack([a[4] for a in tables])
        self.size = self.mass.shape
        self.pins = np.stack([x.points[:2] for x in locks])
        self.s = np.cumsum(np.c_[np.zeros(len(locks)),self.ds], axis=1)
        self.s /= self.s[:, -1:]
        self.roll = np.zeros_like(self.mass)
        self.fixed_count = None

    def hold_crown(self, combed, count):
        """Keep a material prefix of each combed guide invariant under curl."""
        n = self.size[1]
        count = np.asarray(count, dtype=int)
        require(count.shape==(self.size[0],) and np.all((2<=count)&(count<=n)),
                '发根锁定范围无效')
        require(combed.shape==self.pins.shape[:1]+(n,3) and
                np.max(np.abs(length(np.diff(combed,axis=1))-self.ds))<1e-7 and
                np.max(np.abs(combed[:,:2]-self.pins))<1e-7,'梳理参照的发根或长度不匹配')
        self.fixed_count = count
        self.crown = combed.copy()

    def twist(self, target, span_mm):
        """Solve roll in degrees in the transported frame, clamped at the root."""
        for i, T in enumerate(self.T):
            k = self.mass[i]/span_mm**2
            self.roll[i] = torsion(T+diags(k), k*target[i], {0: 0.})
        return self.roll.copy()

    def relax_contacts(self, start, rest, target, spring, head, pad, turn_limit, gap, *,
                       stiffnesses, margin, inclusive, initial_steps, steps,
                       polish_passes, polish_margin, polish_stiffness, polish_span):
        """Increase contact pressure in stages, then remove residual conflicts locally."""
        from .contacts import line_contacts

        points = self.solve(start, rest, target, spring, head, pad, turn_limit, iterations=initial_steps)
        for stiffness in stiffnesses:
            contact, info = line_contacts(self.locks, points, gap + margin, stiffness)
            shortfall = info["shortfall_mm"]
            if shortfall < margin or (inclusive and shortfall == margin):
                break
            points = self.solve(points, rest, target, spring, head, pad, turn_limit, contact, iterations=steps)

        info = line_contacts(self.locks, points, gap)[1]
        for _ in range(polish_passes):
            if not info["active"]:
                break
            contact, _ = line_contacts(self.locks, points, gap + polish_margin, polish_stiffness)
            points = self.solve(points, points, points, np.full_like(spring, 1.0 / polish_span**4),
                                head, pad, turn_limit, contact, iterations=steps)
            info = line_contacts(self.locks, points, gap)[1]
        return points, info

    def solve(self, start, rest, guide, spring, head, pad, turn_limit,
              contact=None, iterations=110):
        from scipy.optimize import minimize
        from .hair.geometry import clearance
        from .hair.bending import turn_barrier
        # Precondition rotations by elastic work, comb springs and gravity
        # tension. This does not contribute any energy to the final solution.
        count, n = self.size
        arms = np.tril(np.ones((n-2,n-2)))*self.ds[:, None, 1:]
        k = spring*self.mass
        H = self.B[:, 2:, 2:].copy()
        diag = np.arange(n-2)
        H[:, diag, diag] += k[:, 2:]
        H = arms.transpose(0,2,1) @ H @ arms
        H[:, diag, diag] += self.gravity*np.cumsum(self.mass[:, :1:-1],axis=1)[:,::-1]*self.ds[:,1:] + .0008
        base = unit(np.diff(start,axis=1)[:,1:])
        if self.fixed_count is not None:
            fixed = np.arange(2,n)[None,:] < self.fixed_count[:,None]
            base[fixed] = unit(np.diff(self.crown,axis=1)[:,1:])[fixed]
            H[fixed] = 0.
            H.transpose(0,2,1)[fixed] = 0.
            H[:,diag,diag] += fixed
        P = np.linalg.inv(np.linalg.cholesky(H)).transpose(0,2,1)
        if self.fixed_count is not None:
            P[fixed] = 0.
        r = np.asarray(head['radii'])
        zforce = self.gravity*self.mass
        # The turn bound is per millimetre, not per tessellation step.
        bound = np.full((count,n),3.)
        bound[:, 1:-1] = 2.*np.sin(np.minimum(1., self.ds[:,:-1]*.5*turn_limit[:,1:-1]))
        bound = bound.ravel()[1:-1]

        def decode(x):
            v = base + P @ x.reshape(count, n-2, 3)
            mag = np.maximum(length(v)[...,None],1.e-10)
            t = v/mag
            p = np.empty_like(start)
            p[:,:2] = self.pins
            p[:,2:] = self.pins[:,1:2]+np.cumsum(t*self.ds[:,1:,None],axis=1)
            return p, t, mag

        def evaluate(x):
            p, t, mag = decode(x)
            delta = p-rest
            g = self.B@delta
            value = .5*np.sum(delta*g) + np.sum(zforce*p[:,:,2])
            g[:,:,2] += zforce
            pull = p-guide
            value += .5*np.sum(k[...,None]*pull*pull)
            g += k[...,None]*pull
            # Same radial clearance as HairLab. Differentiate the physical
            # radial gap (not the ellipsoid's unscaled algebraic distance).
            gap = clearance(head,p)[0]
            hit = gap<pad
            if hit.any():
                q = p[hit]-head['center']
                rho = length(q/r)[:,None]
                normal = unit(q)*(1-1/rho)+q*length(q)[:,None]/(r*r*rho**3)
                d = gap[hit]-pad[hit]
                value += .5*.009*(d@d)
                g[hit] += .009*d[:,None]*normal
            cost, slope = turn_barrier(p.reshape(-1,3),bound)
            value += .5*.11*cost
            g += .11*slope.reshape(p.shape)
            if contact is not None:
                cost, slope = contact(p)
                value += cost
                g += slope
            # Reverse accumulation of forces along the chain, then the
            # tangent-space derivative of the normalized link direction.
            f = np.cumsum(g[:,:1:-1],axis=1)[:,::-1]*self.ds[:,1:,None]
            f = (f-t*np.sum(f*t,axis=2,keepdims=True))/mag
            return value, (P.transpose(0,2,1)@f).ravel()

        solution = minimize(evaluate, np.zeros(base.size), jac=True, method='L-BFGS-B',
                            options=dict(maxiter=iterations, ftol=2.e-10, gtol=2.e-5, maxcor=8))
        require(solution.status in (0,1) and np.isfinite(solution.fun),
                '发线受力求解失败', 'constraint', reason=str(solution.message))
        p, _, _ = decode(solution.x)
        if self.fixed_count is not None:
            require(np.max(np.abs(p[:,2:][fixed]-self.crown[:,2:][fixed]),initial=0.)<1e-7,
                    '卷曲使锁定的头顶位置发生了变化')
        require(np.max(np.abs(length(np.diff(p,axis=1))-self.ds))<1e-7, '发长发生变化')
        return p

