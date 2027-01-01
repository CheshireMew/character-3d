"""Editable character primitives. Profiles, articulated rings and shared palm boundaries."""
from dataclasses import replace

import igl
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.interpolate import PchipInterpolator

from .geometry import Part, loft
from .validation import fields, positive, require, vec
from .surfaces import profile, count, strip_faces


def shell(p, f):
    v=np.asarray(p,dtype=float)
    faces,components=igl.bfs_orient(np.asarray(f,dtype=np.int64))
    require(components.max()==0 and igl.is_edge_manifold(faces),"构件未连接成单一表面")
    a,b,c=v[faces].transpose(1,0,2)
    require((np.linalg.norm(np.cross(b-a,c-a),axis=1)>1.e-10).all(),"部件存在退化面")
    if (np.cross(a,b)*c).sum()<0:
        faces=faces[:,::-1]
    return v,faces


def hand(spec):
    """A palm lattice with five apertures. Every interdigital edge belongs to two tubes."""
    fields(spec,"kind id wrist_mm side rotate width_mm depth_mm palm_mm lengths_mm spread_deg opposition_deg web_mm color locked articulate socket")
    width=positive(spec.get("width_mm",72),"width_mm")
    palm=positive(spec.get("palm_mm",89),"palm_mm")
    depth=positive(spec.get("depth_mm",25),"depth_mm")
    lengths=vec(spec.get("lengths_mm",[55,68,75,70,54]),5)
    require(min(lengths)>0 and spec["side"] in (-1,1),"五指长度或左右侧无效")
    spread=vec(spec.get("spread_deg",[-43,-6,0,5,12]),5)
    web=float(spec.get("web_mm",5))
    require(0<=web<min(lengths)*.35,"指蹼超出范围")
    v=[]; f=[]; corners={}
    def add(point):
        v.append(np.asarray(point,float))
        return len(v)-1
    def point(i,j,k):
        key=(i,j,k)
        if key not in corners:
            t=k/8
            w=width*(.68+.32*np.sin(t*1.9))
            x=(i/16-.5)*w
            y=depth*(j/2-.5)*(.92+.12*np.sin(t*np.pi)-.15*t)*(.99-.27*(i/8-1)**4)
            y+=.06*depth*t*(i/8-1)**2
            z=-palm*t+(max(0,t-.75)*4)**2*(web*(i%4==0)+.08*palm*(i/16)**3)
            corners[key]=add([x,y,z])
        return corners[key]
    def quad(a,b,c,d):
        f.extend([[a,b,c],[c,d,a]])
    def tile(fn,n,m,omit=lambda i,j:False):
        for i in range(n):
            for j in range(m):
                if not omit(i,j):
                    quad(fn(i,j),fn(i+1,j),fn(i+1,j+1),fn(i,j+1))
    def border(fn,n,m):
        return ([fn(i,0) for i in range(n)]+[fn(n,j) for j in range(m)]+
                [fn(i,m) for i in reversed(range(1,n+1))]+[fn(0,j) for j in reversed(range(1,m+1))])
    for y in (0,2):
        tile(lambda i,k:point(i,y,k),16,8)
    for x in (0,16):
        tile(lambda k,j:point(x,j,k),8,2,lambda k,j:x==0 and 2<=k<6)
    if not spec.get("socket"):
        tile(lambda i,j:point(i,j,0),16,2)
    rings={"wrist":border(lambda i,j:point(i,j,0),16,2)}
    joints={}
    for finger,name in enumerate(("thumb","index","middle","ring","little")):
        edge=border(lambda i,j:point(0,j,i+2) if finger==0 else point(4*(finger-1)+i,j,8),4,2)
        base=np.mean([v[k] for k in edge],axis=0)
        angle=np.deg2rad(spread[finger])
        tilt=np.deg2rad(spec.get("opposition_deg",24) if not finger else 0)
        axis=np.array([np.sin(angle)*np.cos(tilt),-np.sin(tilt),-np.cos(angle)*np.cos(tilt)])
        side=np.array([np.cos(angle),0,np.sin(angle)])
        normal=np.cross(side,axis)
        r=width*[.139,.112,.116,.107,.092][finger]
        phase=np.linspace(-np.pi*5/6,np.pi*7/6,len(edge),endpoint=False)
        # The thumb web clears the side wall before the phalanges turn across the palm.
        start=base+([-r*.92,0,0] if finger==0 else np.zeros(3))
        hinges=[0.,.43,.73,1.]
        joint_centers=[]
        for t in hinges:
            joint_centers.append(start+lengths[finger]*t*axis)
        joints[name]=joint_centers
        rings[name]=[edge]
        for t,factor in ((.12,.98),(.36,.86),(.43,.92),(.50,.84),(.67,.77),(.73,.81),(.79,.75),(.91,.68),(.97,.48)):
            mid=start+lengths[finger]*t*axis
            section=mid+r*factor*(np.cos(phase)[:,None]*side+.91*np.sin(phase)[:,None]*normal)
            next_ring=[add(p) for p in section]
            for i in range(len(edge)):
                quad(edge[i-1],edge[i],next_ring[i],next_ring[i-1])
            rings[name].append(next_ring)
            edge=next_ring
        tip=add(joint_centers[-1])
        for i in range(len(edge)):
            f.append([edge[i-1],edge[i],tip])
    xyz,faces=shell(v,f)
    rotation=Rotation.from_euler("xyz",vec(spec.get("rotate",[0]*3)),degrees=True)
    def transform(p):
        return rotation.apply(np.asarray(p)*[spec["side"],1,1])+vec(spec["wrist_mm"])
    origin=dict(spec,rings=rings,joints_mm={n:transform(c).tolist() for n,c in joints.items()})
    return transform(xyz),faces if spec["side"]==1 else faces[:,::-1],origin


def segment(spec):
    fields(spec,"kind id joints_mm radii_mm sides support color locked")
    path=np.array([vec(v) for v in spec["joints_mm"]])
    radii=np.array([vec(v,2) for v in spec["radii_mm"]])
    require(len(path)>=2 and len(path)==len(radii) and radii.min()>0,"关节和横截面数不一致")
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(path,axis=0),axis=1))]
    require((np.diff(s)>0).all(),"关节重合")
    support=spec.get("support",.13)
    require(0<support<.45,"支撑环间距比例无效")
    steps=[s[0]]
    for i,t in enumerate(s[1:-1],1):
        span=min(t-s[i-1],s[i+1]-t)*support
        steps.extend([t-span,t,t+span])
    steps.append(s[-1])
    centers=PchipInterpolator(s,path)(steps)
    radius=PchipInterpolator(s,radii)(steps)
    axis=np.gradient(centers,axis=0)
    axis/=np.linalg.norm(axis,axis=1,keepdims=True)
    n=count(spec.get("sides",24),8,256)
    angle=2*np.pi*np.arange(n)[:,None]/n
    lateral=np.eye(3)[abs(axis[0]).argmin()]
    rings=[]
    for c,(w,h),a in zip(centers,radius,axis):
        lateral=lateral-a*(lateral@a)
        require(np.linalg.norm(lateral)>1.e-6,"关节转角过大")
        lateral/=np.linalg.norm(lateral)
        rings.append(c+w*np.cos(angle)*lateral+h*np.sin(angle)*np.cross(a,lateral))
    v,f=loft(rings)
    return v,f,dict(spec,rings=np.arange(len(steps)*n).reshape(-1,n).tolist(),joint_rows=[steps.index(t) for t in s])


def head(row,legacy=False,*,details=None,eyes_only=False):
    from .eye_layers import disc, profile as detail_profile
    details = details or {}
    fields(row,"kind id center_mm height_mm width_mm depth_mm jaw chin_mm nose_mm lip_mm sockets_mm neck_mm eyes mouth color locked")
    w,h,d=(positive(row.get(k,v),k) for k,v in (("width_mm",164),("height_mm",218),("depth_mm",178)))
    center=vec(row["center_mm"])
    jaw=positive(row.get("jaw",.70),"jaw")
    require(.35<jaw<1,"下颌宽度比例无效")
    neck=positive(row.get("neck_mm",68),"neck_mm")
    # Ring zero is the neck attachment. The chin projects in front of it.
    sections=[[z*h,w*r*.5,d*front*.5,d*back*.5,d*offset,2.25]
        for z,r,front,back,offset in [(-.54,neck/w,.32,.36,.075),(-.495,.37,.55,.44,.024),
            (-.45,.46,.87,.61,.005),(-.365,jaw,.96,.77,0),(-.23,.89,1,.95,0),
            (-.06,.98,.99,1.07,0),(.12,1,.94,1.09,0),(.31,.89,.78,.97,0),
            (.435,.61,.50,.69,.015),(.49,.29,.245,.31,.025),(.5,.075,.06,.07,.03)]]
    ridge=[[z*h,lift,r*w] for z,lift,r in [(-.495,0,.13),(-.45,row.get("chin_mm",1.5),.17),
           (-.35,row.get("lip_mm",2),.135),(-.29,0,.11),(-.22,row.get("nose_mm",6),.076),(-.05,0,.09)]]
    sides=96
    v,f=profile(dict(kind="profile",id=row["id"],sections=sections,ridge=ridge,sides=sides,steps=5))
    # Raise the jaw at the sides and underneath the ears without moving the neck ring.
    blend=np.exp(-((v[:,2]/h+.445)/.165)**2)*np.clip((v[:,2]/h+.54)/.08,0,1)
    v[:,2]+=h*.077*blend*(abs(v[:,0])/(w*.36))**1.6
    spec=row.get("eyes",{})
    if spec is False:
        spec={}
    fields(spec,"distance_mm height_mm width_mm tilt_deg iris iris_mm pupil gaze eyelash_mm brow")
    spacing=positive(spec.get("distance_mm",w*.41),"distance_mm")
    eye_w=positive(spec.get("width_mm",w*.255),"width_mm")
    eye_h=positive(spec.get("height_mm",h*.102),"height_mm")
    z0=-.097*h
    depression=np.exp(-((abs(v[:,0])-spacing/2)/(.6*eye_w))**2-((v[:,2]-z0)/eye_h)**2)
    v[:,1]+=depression*row.get("sockets_mm",3)*(v[:,1]<0)
    origin=dict(kind="head",_anatomy=row,sections=sections,ridge=ridge,sides=sides,steps=5,
                rings=dict(neck=list(range(sides)),jaw=list(range(15*sides,16*sides))))
    from scipy.interpolate import LinearNDInterpolator
    front=v[v[:,1]<0]
    depth=LinearNDInterpolator(front[:,[0,2]],front[:,1])
    if eyes_only:
        pass
    elif row.get("mouth") is not False and not legacy:
        from .oral import construct
        yield from construct(row,v,f,origin,depth,center,w,h)
    else:
        yield Part(row["id"],v+center,f,row.get("color","#ffe1d5"),row.get("locked",False),origin)
        if legacy and row.get("mouth") is not False:
            from .oral import original_strips
            yield from original_strips(row,depth,center,w,h)
    if row.get("eyes") is False:
        return
    tilt=np.tan(np.deg2rad(spec.get("tilt_deg",5)))
    def part_id(side,label):
        return row["id"]+"."+label+(".L" if side>0 else ".R")
    def mesh(side,label,x,z,bump,color):
        xx=side*spacing*.5+x
        # Lift only the exposed outer wedge, leaving the iris and bridge fixed.
        lift=0
        if label in ("sclera","lashes") and outer:
            t=np.clip((side*x-start)/(eye_w*.5-start),0,1)
            lift=outer*t*t*(3-2*t)
        zz=z0+z+side*x*tilt+lift
        yy=depth(xx,zz)-bump-.9*np.clip(1-(2*x/eye_w)**2,0,1)
        arr=np.stack([xx,yy,zz],axis=2)
        points=arr.reshape(-1,3)
        tris=strip_faces(np.arange(len(points)).reshape(x.shape),False)
        key=part_id(side,label)
        line=z0+side*x*tilt-eye_h*(.12+.14*(1-(2*x/eye_w)**2))+lift
        close=line+.025*z
        if label=="lashes":
            close=line+(z-z[0:1])*.72
        dest=np.stack([xx,depth(xx,close)+(.75 if label!="lashes" else -1.2),close],axis=2)
        origin=dict(kind="eye",parent=row["id"],region=label,side="left" if side>0 else "right",
                    rows=x.shape[0],columns=x.shape[1])
        if key in details:
            origin["_eye_detail"]=details[key]
        if label!="brow":
            origin["_shape"]=(dest-arr).reshape(-1,3).tolist()
        if label in ("iris","pupil","glint","brow"):
            shapes=origin["_shapes"]={}
            offsets={"surprise":(0,eye_h*.22)} if label=="brow" else {
                "lookLeft":(.105*eye_w,0),"lookRight":(-.105*eye_w,0),
                "lookUp":(0,.08*eye_h),"lookDown":(0,-.08*eye_h)}
            for control,(dx,dz) in offsets.items():
                xx2=xx+dx
                zz2=zz+dz+side*dx*tilt
                if label!="brow":
                    arc=np.sqrt(np.maximum(0,1-(2*(x+dx)/eye_w)**2))
                    zz2=z0+side*(x+dx)*tilt+np.clip(z+dz,-.43*eye_h*arc,.57*eye_h*arc)
                shift=np.stack([xx2-xx,depth(xx2,zz2)-depth(xx,zz),zz2-zz],axis=2)
                shapes[control]=shift.reshape(-1,3).tolist()
        return Part(key,points+center,tris,color,row.get("locked",False),origin)
    for side in (-1,1):
        def settings(label):
            return details.get(part_id(side,label),{})
        gaze=vec(spec.get("gaze",[0,0]),2)*[eye_w*.5,eye_h*.5]
        radius=positive(spec.get("iris_mm",eye_h*.84),"iris_mm")*.5
        outer=vec([settings("sclera").get("outer_lift_mm",0)],1)[0]
        start=max(0.,side*gaze[0]+radius)
        require(start<eye_w*.5,"虹膜超出眼裂，请减小视线偏移")
        u=np.linspace(-.999,.999,33)
        x=np.tile(u*eye_w/2,(11,1))
        arch=np.sqrt(1-u*u)
        z=np.linspace(-.43,.57,11)[:,None]*arch*eye_h
        yield mesh(side,"sclera",x,z,.36,"#fff7f6")
        for key,r,offset,color in (("iris",radius,.65,spec.get("iris","#88253e")),
                                   ("pupil",radius*.46,.85,spec.get("pupil","#271728")),
                                   ("glint",radius*.17,1.05,"#fff6f2")):
            xs,gz,arc=disc(key,settings(key),side,u,arch,radius,r,gaze)
            require(np.max(abs(xs))<eye_w*.5,"虹膜或瞳孔超出眼裂")
            x=np.tile(xs,(11,1))
            y=np.linspace(-1,1,11)[:,None]
            edge=np.sqrt(np.maximum(0,1-(2*x/eye_w)**2))
            lo=np.maximum(gz-arc,-.43*eye_h*edge)
            hi=np.minimum(gz+arc,.57*eye_h*edge)
            require((hi>lo).all(),"虹膜超出眼裂，请减小视线偏移")
            yield mesh(side,key,x,(hi+lo+y*(hi-lo))*.5,offset,color)
        lash=positive(spec.get("eyelash_mm",2.3),"eyelash_mm")
        x=np.tile(u*eye_w/2,(3,1))
        z=.57*arch*eye_h+np.linspace(-.2,.8,3)[:,None]*lash*(1+.58*side*u)
        if "profile" in settings("lashes"):
            z=z[:1]+(z-z[:1])*detail_profile(settings("lashes"),side*u)
        yield mesh(side,"lashes",x,z,1.1,"#31182b")
        brow=eye_h*(1.04+.13*arch-.09*side*u)+np.linspace(0,1,3)[:,None]*lash*.82*arch
        yield mesh(side,"brow",x,brow,.34,spec.get("brow","#51303e"))


def generate(row):
    if row["kind"]=="head":
        yield from head(row)
    else:
        v,f,origin=(hand if row["kind"]=="hand" else segment)(row)
        yield Part(row["id"],v,f,row.get("color","#ffe1d5"),row.get("locked",False),dict(origin,_anatomy=row))


def articulate(part,rig):
    """Bind each phalanx between adjacent support rings. Keep the web on the palm."""
    from .rig import skeleton
    o=part.origin
    name=part.name
    parent=o["articulate"]
    require(parent is True or isinstance(parent,str),"articulate 使用 true 或父骨名")
    wrist=name+"_wrist"
    rig.append(dict(name=wrist,head_mm=o["wrist_mm"],parent=None if parent is True else parent))
    sets={}
    for finger,joints in o["joints_mm"].items():
        lead=wrist
        sets[finger]=[wrist]
        for i,(head,tail) in enumerate(zip(joints,joints[1:])):
            key=f"{name}_{finger}_{i}"
            rig.append(dict(name=key,parent=lead,head_mm=head,tail_mm=tail))
            sets[finger].append(key)
            lead=key
    ids=skeleton(rig)
    skin=np.zeros((len(part.v),8))
    skin[:,0]=ids[wrist]
    skin[:,4]=1
    for finger,names in sets.items():
        for ring,t in zip(o["rings"][finger],[0.,.45,1.,1.5,2.,2.,2.5,3.,3.,3.]):
            i=int(t)
            skin[ring,0]=ids[names[i]]
            skin[ring,1]=ids[names[min(i+1,3)]]
            skin[ring,4]=1-(t-i)
            skin[ring,5]=t-i
        skin[max(o["rings"][finger][-1])+1,0]=ids[names[3]]
    return replace(part,skin=skin,origin=dict(o,_finger_bones=sets))


def gestures(part):
    o=part.origin
    sets=o["_finger_bones"]
    rotation=Rotation.from_euler("xyz",vec(o.get("rotate",[0]*3)),degrees=True)
    return finger_poses(part.name,sets,rotation,o["side"],o["joints_mm"]["thumb"])


def finger_poses(name,sets,rotation,side,thumb):
    result={}
    for gesture in ("open","fist","point","pinch"):
        pose={}
        for finger,names in sets.items():
            angles=[0,0,0]
            if gesture=="fist" or gesture=="point" and finger not in ("index","thumb"):
                angles=[18,22,15] if finger=="thumb" else [50,60,36]
            elif gesture=="pinch":
                angles=([56,67,41] if finger=="index" else [13,14,11])
            if finger=="thumb" and gesture!="open":
                direction={"pinch":[14,-53,-39],"point":[6,-41,-38],"fist":[21,-39,-33]}[gesture]
                goal=rotation.apply(np.asarray(direction)*[side,1,1])
                a,b=thumb[:2]
                axis=np.subtract(b,a)
                twist=Rotation.align_vectors(goal/np.linalg.norm(goal),axis/np.linalg.norm(axis))[0].as_rotvec()
                for joint,fraction in zip(names[1:],[.57,.52,.32]):
                    pose[joint]=Rotation.from_rotvec(fraction*twist).as_euler("xyz",degrees=True).tolist()
                continue
            for joint,bend in zip(names[1:],angles):
                local=Rotation.from_rotvec(rotation.apply([-np.deg2rad(bend),0.,0.]))
                pose[joint]=local.as_euler("xyz",degrees=True).tolist()
        result[name+"."+gesture]=dict(rotate=pose)
    return result


def adjust(scene,edit,check):
    fields(edit,"op part set limit_mm")
    p=scene[edit["part"]]
    require("_anatomy" in p.origin,"请从成套身体或头部的根部件调整参数")
    original=p.origin["_anatomy"]
    require(not {"kind","id","locked","color"}.intersection(edit["set"]),"不能用参数编辑替换部件")
    revised=dict(original,**edit["set"])
    require("articulate" not in edit["set"],"不能通过造型修改替换骨架")
    if isinstance(edit["set"].get("eyes"),dict):
        revised["eyes"]=dict(original.get("eyes") or {},**edit["set"]["eyes"])
    if isinstance(edit["set"].get("mouth"),dict):
        revised["mouth"]=dict(original.get("mouth") or {},**edit["set"]["mouth"])
    legacy=p.origin.get("kind")=="head" and "mouthLower" not in p.origin["rings"] and original.get("mouth") is not False
    build=generate
    if p.origin.get("kind")=="head":
        from .eye_layers import recipes
        details=recipes(scene,p.name)
        def build(row):
            return head(row,legacy=legacy,details=details)
    before,after=list(build(original)),list(build(revised))
    require(len(before)==len(after),"参数编辑不能增删部件")
    changes=[]
    for a,b in zip(before,after):
        now=scene[a.name]
        require(not now.locked and np.array_equal(now.f,b.f),"部件已锁定或拓扑改变",part=a.name)
        updated=replace(now,v=b.v+(now.v-a.v),origin=dict(now.origin,**b.origin))
        if "_finger_bones" in now.origin:
            from .performance import skeleton
            from copy import deepcopy
            rig=deepcopy(skeleton(scene))
            anchors={j["name"]:j for j in rig}
            for finger,names in now.origin["_finger_bones"].items():
                chain=b.origin["joints_mm"][finger]
                anchors[names[0]]["head_mm"]=b.origin["wrist_mm"]
                for n,x,y in zip(names[1:],chain,chain[1:]):
                    anchors[n].update(head_mm=x,tail_mm=y)
            owner=next(n for n,item in scene.items() if "_rig" in item.origin)
            if owner==a.name:
                updated=replace(updated,origin=dict(updated.origin,_rig=rig))
            else:
                scene[owner]=replace(scene[owner],origin=dict(scene[owner].origin,_rig=rig))
        changes.append(check(now,updated,positive(edit["limit_mm"],"limit_mm")))
        scene[a.name]=updated
    return dict(op="anatomy",part=p.name,linked=changes)
