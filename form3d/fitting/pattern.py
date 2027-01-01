"""A gathered, graded cut with continuous warp lines from waist to hem."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from ..validation import require, fields
from ..surface_grid import solid_sheet


def cut(spec,rows,cols):
    profile=spec["cut"]
    fields(profile,"center_y_mm stations")
    layers=np.array(profile["stations"],float)
    rails=np.array(spec["rails"],float)
    closed=spec.get("closed",False)
    require(spec.get("mirror") and spec.get("sag_mm",0)==0,"裁片请使用半版镜像，垂量由裁片长度控制")
    require(rails.ndim==layers.ndim==2 and rails.shape[1]==3 and layers.shape[1]==4 and
            len(rails)>=3 and len(layers)>=2 and np.isfinite(rails).all() and np.isfinite(layers).all(),
            "每条褶线需要方位角、下摆高度、褶深，每个截面需要高度、半径、褶深倍率、后倾角")
    require(np.all(np.diff(layers[:,0])>0) and np.all(np.diff(rails[:,0])>0) and
            (rails[0,0]==0 if closed else rails[0,0]>0) and rails[-1,0]==180 and
            rails[:,1].min()>=layers[0,0] and rails[:,1].max()<layers[-1,0] and
            np.max(abs(layers[:,3]))<53,"请检查裁片方位、腰线和下摆范围")
    # Sample in the order of the cloth, not at constant screen-space X.
    n=len(rails)-1
    u=np.linspace(0,n,n*spec.get("samples",[6,24])[0]+1)
    theta,hem,ridge=PchipInterpolator(np.arange(n+1),rails,axis=0)(u).T
    t=np.linspace(1,0,rows)[:,None]
    z=layers[-1,0]+t*(hem-layers[-1,0])
    envelope=PchipInterpolator(layers[:,0],layers[:,1:],axis=0)(z)
    radius=envelope[:,:,0]+envelope[:,:,1]*ridge
    require(radius.min()>spec["thick_mm"],"褶深超出裁片半径")
    # The sine factor holds the centre front/back. Bounded rotations give
    # a strictly ordered angle at every height, even on a longer side gore.
    a=np.deg2rad(theta)
    angle=a+np.sin(a)*np.deg2rad(envelope[:,:,2])
    side=np.stack((radius*np.sin(angle),profile.get("center_y_mm",0.)-radius*np.cos(angle),z),axis=-1)
    side[:,-1,0]=0
    if closed:
        side[:,0,0]=0
    opposite=side[:,-2::-1]*[-1,1,1]
    xyz=np.concatenate((side,opposite[:,:-1] if closed else opposite),axis=1)
    require(xyz.shape==(rows,cols,3),"裁片采样宽度错误")
    across=np.roll(xyz,-1,1)-np.roll(xyz,1,1) if closed else np.gradient(xyz,axis=1)
    normal=np.cross(across,np.gradient(xyz,axis=0))
    mag=np.linalg.norm(normal,axis=2,keepdims=True)
    require(np.min(mag)>1e-8,"褶线退化")
    thick=spec["thick_mm"]
    return solid_sheet(xyz,normal/mag,closed,-thick/2,thick)
