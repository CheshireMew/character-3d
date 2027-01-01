"""One fixed, non-reflecting registration and exclusion mask for a reference view."""
import math

import cv2
import numpy as np
from PIL import Image

from .validation import fields, require, vec

GUIDE_SCHEMA = dict(
    anchors="{id: [[art_x,art_y],[camera_x,camera_y]]}, shared by all stages",
    exclude="{reason: [left,top,right,bottom] or polygon [[x,y],...]}, art pixels after crop",
    max_error_px="optional maximum residual at the fixed anchors",
)


def box(coords, size, minimum=1):
    require(isinstance(coords,(list,tuple)) and len(coords)==4 and all(type(x) is int for x in coords),
            "区域需四个整数坐标")
    x,y,u,v=coords
    require(0<=x<u<=size[0] and 0<=y<v<=size[1] and min(u-x,v-y)>=minimum,
            f"区域超出画幅或宽高小于 {minimum} 像素")
    return x,y,u,v


def inside(p, size):
    return np.all((p>=0)&(p<size),axis=-1)


def allowed(mask, pixels):
    """Sample a binary mask at the nearest pixel, rejecting off-screen observations."""
    ok=inside(pixels,mask.shape[::-1])
    ix,iy=np.clip(np.rint(pixels).astype(int),0,np.array(mask.shape[::-1])-1).T
    return ok & mask[iy,ix]


def _mask(size, regions):
    require(isinstance(regions,dict),"exclude 需要按原因命名的区域")
    keep=np.ones(size[::-1],np.uint8)
    for reason,coords in regions.items():
        require(isinstance(reason,str) and reason.strip() and isinstance(coords,list) and coords,
                "需说明排除原因和范围")
        if isinstance(coords[0],list):
            poly=np.array([vec(p,2) for p in coords],np.float64)
            require(len(poly)>=3 and inside(poly,size).all(),"排除多边形越界或缺少顶点")
            pts=np.rint(poly).astype(np.int32)
            require(cv2.contourArea(pts)>0,"排除多边形面积为零")
            cv2.fillPoly(keep,[pts],0)
        else:
            x,y,u,v=box(coords,size)
            keep[y:v,x:u]=0
    require(keep.any(),"原画有效范围为空")
    return keep


class Artwork:
    """Source pixels are in the cropped art. Study boxes and mesh projections use the camera."""
    def __init__(self, image, size, guide):
        fields(guide," ".join(GUIDE_SCHEMA))
        ignored=guide.get("exclude",{})
        keep=_mask(image.size,ignored)
        anchors=guide.get("anchors")
        self.matrix=np.eye(2,3)
        self.info=dict(excluded=list(ignored),art_size=list(image.size),camera_size=list(size))
        if anchors is None:
            require("max_error_px" not in guide,"请先提供对齐点")
            require(tuple(size)==tuple(image.size),"请先用同样的画幅和对齐方式渲染，或指定 guide.anchors")
            self.image,self.valid=image,keep.astype(bool)
        else:
            require(isinstance(anchors,dict) and len(anchors)>=2,"至少需要两对固定对齐点")
            pairs=np.asarray(list(anchors.values()),float)
            require(pairs.shape==(len(anchors),2,2) and np.isfinite(pairs).all(),
                    "anchors 每项需 [原画点,固定机位点]")
            p,q=pairs[:,0],pairs[:,1]
            require(allowed(keep,p).all() and inside(q,size).all(),"对齐点越界或落在排除区内")
            a,b=p-p.mean(0),q-q.mean(0)
            denom=(a*a).sum()
            require(denom>1e-8,"原画对齐点重合")
            x=(a*b).sum()/denom
            y=(a[:,0]*b[:,1]-a[:,1]*b[:,0]).sum()/denom
            require(math.hypot(x,y)>1.e-8,"模型对齐点重合或配对错误")
            self.matrix[:,:2]=[[x,-y],[y,x]]
            self.matrix[:,2]=q.mean(0)-self.matrix[:,:2]@p.mean(0)
            err=np.linalg.norm(self.project(p)-q,axis=1)
            self.info.update(scale=math.hypot(x,y),degrees_clockwise=math.degrees(math.atan2(y,x)),
                             translation_px=self.matrix[:,2].tolist(),two_points_only=len(anchors)==2,
                             residual_px=dict(zip(anchors,err.round(4).tolist())))
            if "max_error_px" in guide:
                limit=guide["max_error_px"]
                require(type(limit) in (int,float) and math.isfinite(limit) and limit>=0,
                        "max_error_px 需为非负有限数")
                require(err.max()<=limit+1.e-7,"固定点无法等比对齐","registration",**self.info)
            self.image=Image.fromarray(cv2.warpAffine(np.asarray(image),self.matrix,tuple(size),
                                                      borderValue=(255,255,255)))
            # Reject partial interpolation across an excluded area or outside the art.
            self.valid=cv2.warpAffine(keep.astype(np.float32),self.matrix,tuple(size))>=1.
        require(self.valid.any(),"对齐后原画与机位没有有效重叠")
        self.info["valid_pixels"]=int(self.valid.sum())

    def project(self, points):
        return np.asarray(points)@self.matrix[:,:2].T+self.matrix[:,2]

    def interior(self, radius):
        if self.valid.all():
            return self.valid
        k=2*radius+1
        return cv2.erode(self.valid.astype(np.uint8),np.ones((k,k),np.uint8)).astype(bool)
