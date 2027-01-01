"""One manifold torso with continuous shoulder sockets, crotch and annular limb sections."""
from dataclasses import replace
import numpy as np
from scipy.interpolate import PchipInterpolator
from .anatomy import hand, articulate, shell
from .validation import fields, positive, require, vec
from .geometry import Part
from .surfaces import strip_faces


def bone_prefix(name):
    return name.replace(".","_").replace(":","_")+"_"


def generate(spec,rig):
    fields(spec,"kind id origin_mm scale shoulders_mm hips_mm waist_mm arm_mm hands locked color")
    name=spec["id"]
    center=vec(spec.get("origin_mm",[0,0,0]))
    s=positive(spec.get("scale",1),"scale")
    shoulder=positive(spec.get("shoulders_mm",314),"shoulders_mm")/2
    hip=positive(spec.get("hips_mm",296),"hips_mm")/2
    waist=positive(spec.get("waist_mm",202),"waist_mm")/2
    arm=positive(spec.get("arm_mm",472),"arm_mm")
    require(126<shoulder<235 and 118<hip<220 and 72<waist<185 and 340<arm<680,"肩、髋、腰或臂长超出了模板范围")
    tone=spec.get("color","#ffe1d5")
    locked=spec.get("locked",False)
    prefix=bone_prefix(name)
    bones={}
    indices={}
    def bone(key,pt,parent=None):
        n=prefix+key
        indices[key]=len(rig)
        rig.append(dict(name=n,head_mm=(center+s*np.asarray(pt)).tolist(),parent=bones.get(parent)))
        bones[key]=n
    bone("hips",[0,0,789])
    bone("spine",[0,0,893],"hips")
    bone("chest",[0,0,1070],"spine")
    bone("neck",[0,9,1296],"chest")
    bone("head",[0,12,1352],"neck")
    verts=[]; skin=[]; faces=[]; rings={}; joints={}; shared=[]
    def ring(key,pts,a,b=None,t=0):
        start=len(verts)
        verts.extend(pts)
        skin.extend([[indices[a],indices[b or a],0,0,1-t,t,0,0]]*len(pts))
        ids=list(range(start,len(verts)))
        rings[key]=ids
        return ids
    def bridge(x,y):
        faces.extend(strip_faces(np.array([x,y]),True).tolist())
    def phase(count):
        return np.arange(count)*2*np.pi/count
    def circle(count,x0,r,z,y=0,d=None):
        t=phase(count)
        return np.c_[x0+r*np.sin(t),y-(d or r)*np.cos(t),z+0*t]
    sizes=np.array([[756,.92*hip,78],[810,hip,92],[884,hip*.89,85],[988,waist,66],
                   [1090,shoulder*.76,82],[1185,shoulder*.88,87],[1230,shoulder*.92,78],
                   [1285,shoulder*.86,59],[1300,shoulder*.63,48],[1320,42,36]])
    curve=PchipInterpolator(sizes[:,0],sizes[:,1:])
    levels=[756,778,810,844,884,938,970,994,1030,1070,1112,1150,*np.linspace(1176,1285,7),1300,1320]
    trunk=[]
    for i,z in enumerate(levels):
        r,d=curve(z)
        a,b,t=(("hips","spine",np.clip((z-833)/121,0,1)) if z<980 else
               ("spine","chest",np.clip((z-1000)/150,0,1)) if z<1260 else
               ("chest","neck",np.clip((z-1280)/43,0,1)))
        pts=circle(48,0,r,z,8 if z>=1300 else 0,d)
        if not i:
            pts[:,2]+=np.abs(pts[:,0]/r)**2*28
        ids=ring("trunk."+str(i),pts,a,b,float(t))
        if i:
            for j in range(48):
                if 12<i<=18 and (6<=j<18 or 30<=j<42):
                    continue
                k=(j+1)%48
                faces.extend([[prev[j],prev[k],ids[k]],[ids[k],ids[j],prev[j]]])
        prev=ids
        trunk.append(ids)
    # 2:1 transition preserves all points of the default neck ring.
    t=phase(96)
    from .surfaces import profile
    collar=[1352.28,34,28.48,32.04,13.35,2.25]
    vertices,_=profile(dict(kind="profile",id=name,sections=[collar,[1353,*collar[1:]]],sides=96,steps=1))
    neck=ring("neck",vertices[:96],"head")
    for j in range(48):
        a,b=prev[j-1],prev[j]
        x,y,z=neck[j*2-2:j*2+1] if j else (neck[-2],neck[-1],neck[0])
        faces.extend([[a,b,y],[b,z,y],[a,y,x]])
    u=np.linspace(0,1,13)[1:-1]
    bridge_ids=ring("crotch",np.c_[0*u,78*np.cos(u*np.pi),756-35*np.sin(u*np.pi)],"hips")
    def align(x,y):
        candidate=np.asarray(y)
        points=np.asarray(verts)[x]
        return min((np.roll(a,k) for a in (candidate,candidate[::-1]) for k in range(len(x))),
                   key=lambda z:np.linalg.norm(points-z))
    hands=[]
    for side,suffix in ((1,"Left"),(-1,"Right")):
        upper,lower,wrist=[suffix+k for k in ("UpperArm","LowerArm","Hand")]
        thigh,calf,foot=[suffix+k for k in ("UpperLeg","LowerLeg","Foot")]
        elbow=shoulder+.526*arm
        end=shoulder+arm
        bone(upper,[side*shoulder,0,1232],"chest")
        bone(lower,[side*elbow,0,1232],upper)
        x0=side*hip*.506
        bone(thigh,[x0,-32,748],"hips")
        bone(calf,[x0,-5,425],thigh)
        bone(foot,[x0,0,85],calf)
        if spec.get("hands",True):
            rule=dict(kind="hand",id=name+"_"+suffix,side=side,wrist_mm=(center+s*np.array([side*end,0,1232])).tolist(),
                      rotate=[0,-90*side,0],articulate=bones[lower],socket=True,
                      width_mm=72*s,depth_mm=25*s,palm_mm=89*s,web_mm=5*s,lengths_mm=(np.array([55,68,75,70,54])*s).tolist())
            hv,hf,ho=hand(rule)
            palm=articulate(Part(rule["id"],hv,hf,tone,locked,ho),rig)
            hands.append(palm)
            bones[wrist]=rule["id"]+"_wrist"
            indices[wrist]=int(palm.skin[ho["rings"]["wrist"][0],0])
        else:
            bone(wrist,[side*end,0,1232],lower)
        # The two rectangular shoulder apertures have 36 samples, as does each wrist.
        j=6 if side==1 else 30
        prev=(trunk[12][j:j+12]+[trunk[r][j+12] for r in range(12,18)]+
              trunk[18][j+1:j+13][::-1]+[trunk[r][j] for r in range(18,12,-1)])
        rings[upper+".socket"]=prev
        t=phase(36)
        for i,(x,r) in enumerate(((shoulder+4,51),(shoulder+20,53),(shoulder+44,49),
            (shoulder+arm*.25,39),(elbow-52,34),(elbow-28,31),(elbow-12,30),
            (elbow,31),(elbow+12,30),(elbow+28,31),(elbow+58,32),(end-62,24),(end-25,20),(end,18))):
            a,b,v=(( "chest",upper,(x-shoulder+18)/62) if x<=shoulder+44 else
                   (upper,lower,np.clip(.5+(x-elbow)/86,0,1)) if x<end-62 else
                   (lower,wrist,np.clip((x-end+42)/42,0,1)))
            pts=np.c_[side*x+0*t,.88*r*np.sin(t),1232-r*np.cos(t)]
            if i==13 and hands and spec.get("hands",True):
                pts=(palm.v[ho["rings"]["wrist"]]-center)/s
            pts=align(prev,pts)
            ids=ring(upper+"."+str(i),pts,a,b,float(v))
            bridge(prev,ids)
            prev=ids
        joints[upper]=[upper+".socket"]+[upper+"."+str(i) for i in range(4)]
        joints[lower]=[upper+"."+str(i) for i in range(4,11)]
        joints[wrist]=[upper+"."+str(i) for i in range(11,14)]
        if spec.get("hands",True):
            rim=np.array(ho["rings"]["wrist"])
            match=np.linalg.norm(pts[:,None,:]*s+center-palm.v[rim],axis=2).argmin(1)
            shared.append(dict(part=palm.name,pairs=np.c_[ids,rim[match]].tolist()))
        else:
            faces.extend([[prev[0],a,b] for a,b in zip(prev[1:-1],prev[2:])])
        prev=[trunk[0][(side*k)%48] for k in range(25)]+bridge_ids
        rings[thigh+".socket"]=prev
        for i,(z,r,depth,y) in enumerate(((731,hip*.45,72,0),(701,hip*.456,72,0),(652,hip*.431,65,0),
                (542,51,51,-3),(477,42,42,-5),(451,40,41,-5),(437,40,41,-5),(425,41,43,-5),
                (413,39,40,-5),(399,38,38,-4),(370,42,43,0),(312,46,48,8),(211,34,37,7),
                (130,25,29,0),(93,26,31,0),(74,29,44,-9),(55,38,85,-46),(38,41,103,-61),
                (15,42,104,-61),(3,39,100,-61))):
            a,b,v=(("hips",thigh,(.10,.40,1.)[i]) if z>=650 else
                   (thigh,calf,np.clip(.5+(425-z)/108,0,1)) if z>130 else
                   (calf,foot,np.clip((127-z)/70,0,1)))
            pts=align(prev,circle(36,x0,r,z,y,depth))
            ids=ring(thigh+"."+str(i),pts,a,b,float(v))
            bridge(prev,ids)
            prev=ids
        joints[thigh]=[thigh+".socket"]+[thigh+"."+str(i) for i in range(4)]
        joints[calf]=[thigh+"."+str(i) for i in range(4,11)]
        joints[foot]=[thigh+"."+str(i) for i in range(13,17)]
        faces.extend([[prev[0],a,b] for a,b in zip(prev[1:-1],prev[2:])])
    # Omitted socket interiors are never exported as orphaned vertices.
    keep,inv=np.unique(faces,return_inverse=True)
    lookup={int(k):i for i,k in enumerate(keep)}
    rings={n:[lookup[i] for i in r if i in lookup] for n,r in rings.items()}
    for item in shared:
        item["pairs"]=[[lookup[a],b] for a,b in item["pairs"]]
    v,f=shell(np.asarray(verts)[keep],inv.reshape(-1,3))
    o=dict(kind="body",_body=spec,_bones=bones,rings=rings,joints=joints,_shared=shared)
    yield Part(name,v*s+center,f,tone,locked,o,skin=np.asarray(skin)[keep])
    yield from hands


def joint_review(base,part):
    from igl.copyleft import cgal
    rings=part.origin["rings"]
    result={}
    def area(p,ids):
        x=p.v[ids]
        x=x-x.mean(0)
        return .5*np.linalg.norm(np.cross(x,np.roll(x,-1,axis=0)).sum(axis=0))
    for joint,names in part.origin["joints"].items():
        ratios={k:float(area(part,rings[k])/max(area(base,rings[k]),1.e-9)) for k in names}
        worst=min(ratios,key=ratios.get)
        result[joint]=dict(section_ratios=ratios,worst=worst,minimum=ratios[worst])
    hits=cgal.remesh_self_intersections(part.v,part.f,detect_only=True)[2]
    return dict(joints=result,pinched=sum(r["minimum"]<.6 for r in result.values()),
                self_intersections=len(hits),intersection_examples=hits[:5].tolist())


def adjust(scene,edit,check):
    from .performance import skeleton
    fields(edit,"op part set limit_mm")
    fields(edit["set"],"origin_mm scale shoulders_mm hips_mm waist_mm arm_mm")
    limit=positive(edit["limit_mm"],"limit_mm")
    current=scene[edit["part"]]
    spec=current.origin["_body"]
    rig=skeleton(scene)
    start=next(i for i,b in enumerate(rig) if b["name"]==current.origin["_bones"]["hips"])
    base=list(rig[:start])
    updated=list(base)
    before=list(generate(spec,base))
    after=list(generate(dict(spec,**edit["set"]),updated))
    require([b["name"] for b in updated]==[b["name"] for b in rig[:len(base)]],"骨架已重排","mapping")
    changes=[]
    for p,q in zip(before,after):
        old=scene[p.name]
        require(not old.locked and np.array_equal(old.f,q.f),"身体拓扑已改变或部件已锁定",part=p.name)
        new=replace(old,v=q.v+old.v-p.v,origin=dict(old.origin,**q.origin))
        changes.append(check(old,new,limit))
        scene[p.name]=new
    owner=next(n for n,p in scene.items() if "_rig" in p.origin)
    scene[owner]=replace(scene[owner],origin=dict(scene[owner].origin,_rig=updated+rig[len(base):]))
    return dict(op="anatomy",part=current.name,linked=changes)
