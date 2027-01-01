"""Check seam continuity and support drift on the actual embedded glTF tracks."""
import math

import numpy as np
from scipy.spatial.transform import Rotation

from ..glb_space import millimeters, world
from ..validation import fields, positive, require, vec
from .interpolation import sample, transforms_at


def _interval(row,end,required=False):
    if required:
        require("start" in row and "end" in row,"支撑时段需要 start 和 end")
    a,b=row.get("start",0.),row.get("end",end)
    require(type(a) in (int,float) and type(b) in (int,float) and 0<=a<end and a<b<=end+1e-6,
            "测量时段需要在动作时间范围内",duration=end)
    return a,min(end,b)


def _bend(row,index,end):
    fields(row,"chain axis limits_deg start end")
    chain=row.get("chain")
    require(isinstance(chain,list) and len(chain)==3,"chain 需要按顺序给出三个节点")
    ids=[index(name) for name in chain]
    require(len(set(ids))==3,"关节测量需要三个不同节点")
    start,stop=_interval(row,end)
    axis=None
    if "axis" in row:
        axis=vec(row["axis"])
        require(np.linalg.norm(axis)>1e-9,"关节轴不能为零")
        axis=axis.tolist()
    low,high=vec(row.get("limits_deg"),2).tolist()
    require((-180 if axis else 0)<=low<=high<=180,"检查关节角度范围，负角需要指定 axis")
    return dict(chain=chain,nodes=ids,axis=axis,limits_deg=[low,high],start=start,end=stop,
                samples=0,minimum_deg=None,maximum_deg=None,first=None,excess_deg=0.)


def _sample_bend(b,matrix,t):
    # Both segments point down the hierarchy. A straight chain measures zero.
    a,m,c=(matrix(k) for k in b["nodes"])
    u=m[:3,3]-a[:3,3]
    v=c[:3,3]-m[:3,3]
    if b["axis"]:
        normal=m[:3,:3]@world(b["axis"])
        length=np.linalg.norm(normal)
        require(length>1e-12,"关节轴退化",chain=b["chain"],seconds=t)
        normal/=length
        u-=normal*(normal@u)
        v-=normal*(normal@v)
        sine=normal@np.cross(u,v)
    else:
        sine=np.linalg.norm(np.cross(u,v))
    require(min(np.linalg.norm(u),np.linalg.norm(v))>1e-9,"关节方向无法测量，请检查节点和转轴",
            chain=b["chain"],seconds=t)
    angle=math.degrees(math.atan2(sine,u@v))
    require(math.isfinite(angle),"关节角度异常",chain=b["chain"],seconds=t)
    b["samples"]+=1
    if b["minimum_deg"] is None or angle<b["minimum_deg"]:
        b.update(minimum_deg=angle,minimum_at=t)
    if b["maximum_deg"] is None or angle>b["maximum_deg"]:
        b.update(maximum_deg=angle,maximum_at=t)
    low,high=b["limits_deg"]
    excess=max(low-angle,angle-high)
    if excess>1e-6:
        if b["first"] is None:
            b["first"]=t
        if excess>b["excess_deg"]:
            b.update(excess_deg=excess,worst=t,worst_deg=angle)


def measure(gl,channels,q):
    fields(q,"root loop fps tolerance_mm tolerance_deg tolerance_value supports bends")
    nodes=gl.d["nodes"]
    parents={kid:i for i,n in enumerate(nodes) for kid in n.get("children",[])}
    def index(name):
        found=[i for i,n in enumerate(nodes) if n.get("name")==name]
        require(isinstance(name,str) and name and len(found)==1,"动作节点缺失或重名","mapping",node=name)
        return found[0]
    loop=q.get("loop")
    require(loop in (None,"stationary","travel"),"loop 应为 stationary 或 travel")
    root=index(q["root"]) if "root" in q else None
    require(loop!="travel" or root is not None,"平移循环需要指定 root")
    fps=positive(q.get("fps",30),"fps")
    tol=positive(q.get("tolerance_mm",.5),"tolerance_mm")
    deg=positive(q.get("tolerance_deg",.5),"tolerance_deg")
    scalar=positive(q.get("tolerance_value",.01),"tolerance_value")
    end=max(float(ts[-1]) for ts,_,_ in channels.values())
    require(end>0 and math.isfinite(end),"需要有实际时长的动作")
    supports=q.get("supports",[])
    bends=q.get("bends",[])
    require(isinstance(supports,list) and isinstance(bends,list),"supports 和 bends 应为列表")
    require(supports or bends or root is not None or loop,"请指定根节点、循环、关节或支撑区间")
    joints=[_bend(row,index,end) for row in bends]
    points=[]
    for row in supports:
        fields(row,"bone start end offset_mm tolerance_mm height_mm")
        a,b=_interval(row,end,True)
        points.append(dict(bone=row["bone"],node=index(row["bone"]),start=a,end=b,
                           offset_mm=vec(row.get("offset_mm",[0,0,0])).tolist(),
                           tolerance_mm=positive(row.get("tolerance_mm",tol),"tolerance_mm"),
                           samples=0,peak_mm=0.,worst=a,first=None))
        if "height_mm" in row:
            h=row["height_mm"]
            require(type(h) in (int,float) and math.isfinite(h),"height_mm 应为有限数值")
            points[-1].update(height_mm=h,gap_mm=0.,below_mm=0.,first_height=None)
    failures=[]
    result=dict(duration=end,fps=fps,failures=failures,supports=points)
    if joints:
        result["bends"]=joints
    if root is not None or points or joints:
        require(end*fps<=1_000_000,"采样量过大，请缩短动作或降低 fps")
        # Include original keys so a brief excursion between two uniform samples isn't lost.
        times=set(np.arange(0,end,1/fps).tolist())|{end}
        for ts,_,_ in channels.values():
            times.update(ts.tolist())
        for p in points+joints:
            times.update([p["start"],p["end"]])
        result["samples"]=len(times)
        anchors={}
        previous=None
        distance=0.
        for t in sorted(times):
            matrix,_=transforms_at(nodes,channels,t,parents)
            if root is not None:
                pos=millimeters(matrix(root)[:3, 3])
                if previous is None:
                    initial=pos
                else:
                    distance+=float(np.linalg.norm(pos-previous))
                previous=pos
            for joint in joints:
                if joint["start"]<=t<=joint["end"]:
                    _sample_bend(joint,matrix,t)
            for i,p in enumerate(points):
                if not p["start"]<=t<=p["end"]:
                    continue
                m=matrix(p["node"])
                position=m[:3,:3]@world(p["offset_mm"])+m[:3,3]*1000
                require(np.isfinite(position).all(),"接触点位置异常",node=p["bone"],seconds=t)
                if "height_mm" in p:
                    delta=float(position[1]-p["height_mm"])
                    if delta>p["gap_mm"]:
                        p.update(gap_mm=delta,gap_at=t)
                    if -delta>p["below_mm"]:
                        p.update(below_mm=-delta,below_at=t)
                    if abs(delta)>p["tolerance_mm"] and p["first_height"] is None:
                        p["first_height"]=t
                drift=float(np.linalg.norm(position-anchors.setdefault(i,position)))
                p["samples"]+=1
                if drift>p["peak_mm"]:
                    p.update(peak_mm=drift,worst=t)
                if drift>p["tolerance_mm"] and p["first"] is None:
                    p["first"]=t
        if root is not None:
            result["root"]=dict(name=q["root"],delta_mm=(previous-initial).tolist(),distance_mm=distance)
        for p in points:
            if p["first"] is not None:
                failures.append(dict(kind="slip",node=p["bone"],seconds=p["first"],peak_mm=p["peak_mm"]))
            if p.get("first_height") is not None:
                failures.append(dict(kind="height",node=p["bone"],seconds=p["first_height"],
                                     gap_mm=p["gap_mm"],below_mm=p["below_mm"]))
        for joint in joints:
            if joint["first"] is not None:
                failures.append(dict(kind="bend",node=joint["chain"][1],seconds=joint["first"],
                                     worst=joint["worst"],angle_deg=joint["worst_deg"],
                                     limits_deg=joint["limits_deg"]))
    if loop:
        dt=min(1/fps,end/3)
        peaks={}
        def record(key,i,error,limit):
            require(math.isfinite(error),"动作含无效数据")
            if key not in peaks or error>peaks[key]["error"]:
                peaks[key]=dict(node=nodes[i].get("name",str(i)),error=float(error),limit=limit)
        for (i,prop),track in channels.items():
            a,b,c,d=(sample(track,t,prop=="rotation") for t in (0.,dt,end-dt,end))
            if prop=="rotation":
                a,b,c,d=Rotation.from_quat([a,b,c,d])
                record("rotation_deg",i,np.degrees((a.inv()*d).magnitude()),deg)
                left,right=a.inv()*b,c.inv()*d
                record("rotation_step_deg",i,np.degrees((left.inv()*right).magnitude()),deg)
            else:
                unit,limit=(1000,tol) if prop=="translation" else (1,scalar)
                key="translation_mm" if prop=="translation" else prop
                def norm(x):
                    return np.linalg.norm(x)*unit if prop=="translation" else np.max(np.abs(x))
                if not (loop=="travel" and i==root and prop=="translation"):
                    record(key,i,norm(d-a),limit)
                record(key+"_step",i,norm((b-a)-(d-c)),limit)
        if loop=="travel":
            require((root,"translation") in channels,"请指定带平移轨道的实际根节点")
        for key,p in peaks.items():
            if p["error"]>p["limit"]:
                failures.append(dict(kind="loop",channel=key,**p))
        result["loop"]=dict(mode=loop,step_seconds=dt,peaks=peaks)
    result["state"]="fail" if failures else "pass" if points or joints or loop else "measured"
    return result
