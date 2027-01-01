"""Check the combined surface stack, including mirrors, against a fixed approved projection."""
import math

import numpy as np

from ..art_reference import box
from ..hair.drawing import camera, project
from ..topology import same_topology
from ..validation import fields, require


def limits(db, specs, parts, preview=False):
    require(isinstance(specs,dict),"view_limits 需按名称给出保护机位")
    result={}
    for label,rule in specs.items():
        fields(rule,"camera rev max_px box_px")
        rev,maximum=rule["rev"],rule["max_px"]
        require(type(rev) is int and rev>=0 and type(maximum) in (int,float)
                and math.isfinite(maximum) and maximum>=0,"保护机位需固定版本和非负像素上限")
        source=db.scene(rev)
        cam=camera(rule["camera"],source)
        bounds=box(rule.get("box_px",[0,0,*cam.size]),cam.size)
        count=0
        peak=None
        for name,new in parts.items():
            require(name in source and same_topology(source[name],new),
                    "保护版本与当前部件点序不兼容","mapping",part=name,rev=rev)
            before=project(cam,source[name].v)
            after=project(cam,new.v)
            def in_box(p):
                return np.all((p>=bounds[:2]) & (p<bounds[2:]),axis=1)
            # Check both endpoints so entering or leaving the protected area is visible.
            ids=np.flatnonzero(in_box(before) | in_box(after))
            if not len(ids):
                continue
            count+=len(ids)
            travel=np.linalg.norm(after[ids]-before[ids],axis=1)
            j=int(travel.argmax())
            i=int(ids[j])
            if peak is None or travel[j]>peak["peak_px"]:
                peak=dict(peak_px=float(travel[j]),part=name,vertex=i,
                          from_px=before[i].tolist(),to_px=after[i].tolist())
        require(count>0,"保护框没有覆盖当前部件的顶点","constraint",view=label)
        result[label]=dict(rev=rev,vertices=count,max_px=maximum,
                           passed=peak["peak_px"]<=maximum+1.e-7,**peak)
    if not preview:
        require(all(row["passed"] for row in result.values()),
                "合成后超出保护机位的投影上限","constraint",views=result)
    return result
