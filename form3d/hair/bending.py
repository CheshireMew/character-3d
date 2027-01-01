"""Bending energies shared by rod and material-section solvers."""
import numpy as np
from scipy.interpolate import BSpline
from scipy.linalg import solve_triangular

from .geometry import length


def basis(p, smooth):
    """Bending energy for a displacement spline in original millimetres, whitened for L-BFGS."""
    ds = length(np.diff(p,axis=0))
    distance = np.r_[0.,ds.cumsum()]
    intervals = max(3, int(np.ceil(distance[-1]/7.)))
    knots = np.r_[np.zeros(3),np.linspace(0.,distance[-1],intervals+1),np.full(3,distance[-1])]
    B = BSpline.design_matrix(distance, knots, 3).toarray()
    G = np.diff(B,axis=0)/ds[:,None]
    H = np.diff(G,axis=0)/(.5*(ds[:-1]+ds[1:]))[:,None]
    stiff = B.T@B + (smooth*.65)**2*(G.T@G) + smooth**4*(H.T@H)
    return solve_triangular(np.linalg.cholesky(stiff),B.T,lower=True).T


def turn_barrier(points, target):
    """Existing turn limit for both fitted sections and bare guide lines.

    Set the bound above two at the junction between disconnected paths.
    """
    v = np.diff(points,axis=0)
    h = np.maximum(length(v),1.e-9)
    t = v/h[:,None]
    delta = np.diff(t,axis=0)
    bend = length(delta)
    i = np.flatnonzero(bend>target)
    diff = bend[i]-target[i]
    impulse = delta[i]*(diff/bend[i])[:,None]
    grad = np.zeros_like(points)
    for j,sign in ((i,-1.),(i+1,1.)):
        u = t[j]
        force = sign*(impulse-u*(impulse*u).sum(1)[:,None])/h[j,None]
        grad[j+1] += force
        grad[j] -= force
    return diff@diff,grad
