"""Sample continuous guide curves for layered and atlas hairstyles."""
from math import radians
import numpy as np
from .geometry import arc, ease, resample, unit


def spline(nodes, count=181):
    """C1 arc-weighted cardinal interpolant, preserving curved hooks at extrema."""
    x=np.asarray(nodes,float)
    h=arc(x)
    if np.diff(h).min()<1e-8:
        raise ValueError("造型的相邻关键点重合")
    slopes=np.diff(x,axis=0)/np.diff(h)[:,None]
    center=.5*(slopes[:-1]+slopes[1:])
    slope=np.vstack([slopes[0],center,slopes[-1]])
    t=np.linspace(0,1,count)
    i=np.clip(np.searchsorted(h,t,side="right")-1,0,len(h)-2)
    width=(h[i+1]-h[i])[:,None]
    a=(t-h[i])[:,None]/width
    y=x[i]+ease(a)*(x[i+1]-x[i])+width*a*(1-a)*((1-a)*slope[i]-a*slope[i+1])
    return resample(y,count)


def loop(points, radius, angle, toward, samples=45):
    """Circular continuation in the plane of the last tangent and requested swing."""
    if abs(angle)<.1 or radius<.01:
        return points
    t=unit(points[-1]-points[-2])
    side=unit(toward-t*np.dot(t,toward))
    a=np.linspace(0,radians(abs(angle)),samples+1)[1:,None]
    q=points[-1]+radius*(np.sin(a)*t+np.sign(angle)*(1-np.cos(a))*side)
    return resample(np.vstack((points,q)),len(points))
