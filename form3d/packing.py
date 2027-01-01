"""Convex loft-cell contact planes and their derivatives in local section coordinates."""
import os
import numpy as np
from numba import njit

CACHE = bool(os.environ.get("NUMBA_CACHE_DIR"))

@njit(cache=CACHE)
def _dot(a,b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]


@njit(cache=CACHE)
def _normal(a,b):
    x = a[1]*b[2]-a[2]*b[1]
    y = a[2]*b[0]-a[0]*b[2]
    z = a[0]*b[1]-a[1]*b[0]
    l = max(1.e-15, np.sqrt(x*x+y*y+z*z))
    return np.array([x/l,y/l,z/l])


@njit(cache=CACHE)
def _support(rings, i, d, sign):
    best = -1.e30
    u, v = i, 0
    for p in range(i,i+2):
        for j in range(rings.shape[1]):
            score = sign*_dot(d, rings[p,j])
            if score > best:
                best, u, v = score, p, j
    return best,u,v


@njit(cache=CACHE)
def _coef(frame, cs, i, j, d, sign, row):
    row[0] = sign*_dot(frame[i,0], d)
    row[1] = sign*_dot(frame[i,1], d)
    row[2] = row[0]*min(0.,cs[j,0])
    row[3] = row[0]*max(0.,cs[j,0])
    row[4] = row[1]*cs[j,1]*.5


@njit(cache=CACHE)
def _directions(rings, frame):
    count, sides, _ = rings.shape
    dirs = np.zeros((count,sides+2,3))
    for i in range(count-1):
        for j in range(sides):
            k = (j+1)%sides
            a = rings[i,k]-rings[i,j]+rings[i+1,k]-rings[i+1,j]
            b = rings[i+1,k]-rings[i,k]+rings[i+1,j]-rings[i,j]
            dirs[i,j] = _normal(a,b)
        dirs[i,sides] = -_normal(frame[i,0],frame[i,1])
        dirs[i,sides+1] = _normal(frame[i+1,0],frame[i+1,1])
    return dirs


@njit(cache=CACHE)
def planes(pairs, gaps, rings, frame, cs, bias):
    """Select a separating plane for each cell pair. Max over the polygon, including end caps."""
    dirs = _directions(rings,frame)
    out = np.zeros((len(pairs),13))
    indices = np.zeros((len(pairs),2), np.int64)
    for idx in range(len(pairs)):
        a,b = pairs[idx]
        best, score = -1.e30,-1.e30
        plane = np.zeros(3)
        for h in range(2*len(dirs[0])):
            d = dirs[a,h] if h < dirs.shape[1] else -dirs[b,h-dirs.shape[1]]
            if _dot(d,d)<.9:
                continue
            gap = -_support(rings,a,d,1)[0]-_support(rings,b,d,-1)[0]
            best = max(best,gap)
            if gap >= gaps[idx]+.45:
                break
            # Pure tangent planes afford almost no displacement of either section.
            strength = (_dot(frame[a,0],d)**2+_dot(frame[a,1],d)**2+
                        _dot(frame[b,0],d)**2+_dot(frame[b,1],d)**2)/2.
            candidate = (gap-gaps[idx])/np.sqrt(.015+strength) + _dot(bias[idx],d)*strength
            if candidate > score:
                score = candidate
                plane = d
        if best >= gaps[idx]+.45:
            continue
        left,i,u = _support(rings,a,plane,1)
        right,j,v = _support(rings,b,plane,-1)
        _coef(frame,cs,i,u,plane,1,out[idx,:5])
        _coef(frame,cs,j,v,plane,-1,out[idx,5:10])
        indices[idx,0],indices[idx,1] = i,j
        out[idx,10] = left+right+gaps[idx]
        out[idx,11] = best
        out[idx,12] = 1.
    return indices,out


@njit(cache=CACHE)
def penalty(fit, ij, vectors, bound, weights):
    total = 0.
    grad = np.zeros_like(fit)
    for k in range(len(ij)):
        i,j = ij[k]
        loss = bound[k]
        for d in range(5):
            loss += vectors[k,d]*fit[i,d]+vectors[k,d+5]*fit[j,d]
        if loss > 0.:
            force = weights[k]*loss
            total += loss*force
            for d in range(5):
                grad[i,d] += force*vectors[k,d]
                grad[j,d] += force*vectors[k,d+5]
    return total,grad
