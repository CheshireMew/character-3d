"""Generate body and performance probes from explicit rig semantics or known base contracts."""
from .performance import skeleton
from .validation import require
import numpy as np


def fit_pads(parts,rig,pose,digits,rotations,solution):
    """Close the hand to just before the two weighted finger pads intersect."""
    from .performance import transforms,skin_points
    import igl
    from igl.copyleft import cgal
    pads=[]
    names=[b["name"] for b in rig]
    for chain in digits:
        joint=names.index(chain[-1])
        meshes=[]
        for p in parts.values():
            if p.skin is None:
                continue
            mask=((p.skin[:,:4]==joint)*p.skin[:,4:]).sum(1)>.5
            faces=p.f[mask[p.f].all(1)]
            if len(faces):
                ids,ix=np.unique(faces,return_inverse=True)
                meshes.append((p.v[ids],ix.reshape(faces.shape),p.skin[ids]))
        if len(meshes)!=1:
            return dict(state="not_run",reason="ambiguous_distal_mesh")
        pads.append(meshes[0])
    def measure(t):
        for n,rot in zip(digits[0]+digits[1],rotations(solution*t)):
            pose[n]=rot.as_euler("xyz",degrees=True).tolist()
        matrices=transforms(rig,dict(rotate=pose))
        (a,f),(b,g)=[(skin_points(v,w,matrices),tri) for v,tri,w in pads]
        hits=cgal.intersect_other(a,f,b,g,detect_only=True)[0]
        gap=0. if len(hits) else float(np.sqrt(min(igl.point_mesh_squared_distance(a,b,g)[0].min(),
                                                  igl.point_mesh_squared_distance(b,a,f)[0].min())))
        return dict(triangle_pairs=len(hits),sampled_gap_mm=gap,blend=t)
    target=measure(1.)
    current=target
    if target["sampled_gap_mm"]<.2:
        lo,hi=0.,1.
        current=measure(lo)
        if current["sampled_gap_mm"]>=.2:
            for _ in range(11):
                mid=(lo+hi)/2
                if measure(mid)["sampled_gap_mm"]<.2:
                    hi=mid
                else:
                    lo=mid
            current=measure(lo)
    return dict(**current,initial_pairs=target["triangle_pairs"],
                state="pass" if not current["triangle_pairs"] and .2<=current["sampled_gap_mm"]<=1. else "review")


def imported_gestures(rig,bones,side,parts=None,pads=None):
    """Use only complete, parent-verified chains in a measurable palm frame."""
    from .bases import PROFILES
    from .anatomy import finger_poses
    from scipy.spatial.transform import Rotation
    hand=bones.get(side+"Hand")
    by_name={b["name"]:b for b in rig}
    if hand not in by_name:
        return {}
    sets={}
    for digit in ("index","middle","little","ring","thumb"):
        matches=set()
        for pattern in PROFILES["fingers"]:
            chain=[hand]
            for fmt,segment in zip(pattern,("Proximal","Intermediate","Distal")):
                key=side+digit.title()+segment
                n=bones.get(key,fmt.format(digit=digit.title(),side=side,initial=side[0]))
                if n not in by_name or by_name[n].get("parent")!=chain[-1]:
                    break
                chain.append(n)
            if len(chain)==4:
                matches.add(tuple(chain))
        if len(matches)!=1:
            return {}
        sets[digit]=matches.pop()
    if len(set().union(*sets.values()))!=16:
        return {}
    def joint(finger,index=1):
        return np.array(by_name[sets[finger][index]]["head_mm"],float)
    z=joint("middle")-joint("middle",3)
    across=joint("little")-joint("index")
    y=np.cross(z,across)
    if min(np.linalg.norm(z),np.linalg.norm(y))<1.e-6:
        return {}
    z/=np.linalg.norm(z)
    y/=np.linalg.norm(y)
    thumb=[joint("thumb"),joint("thumb",2)]
    tilt=np.dot(thumb[1]-thumb[0],y)
    if abs(tilt)<.02*np.linalg.norm(across):
        return {}
    mirror=1 if tilt<0 else -1
    y*=mirror
    basis=Rotation.from_matrix(np.column_stack((np.cross(y,z),y,z)))
    result=finger_poses("hand"+side,sets,basis,mirror,thumb)
    # Imported phalanges may have very different length ratios from the template.
    # Fit the two distal ends to a pinch, retaining the bend of the authored pose.
    pose=result["hand"+side+".pinch"]["rotate"]
    digits=[sets[k][1:] for k in ("index","thumb")]
    if all("tail_mm" in by_name[n[-1]] for n in digits):
        from scipy.optimize import least_squares
        def segments(names):
            points=[by_name[n]["head_mm"] for n in names]+[by_name[names[-1]]["tail_mm"]]
            return np.asarray(points[0]),np.diff(points,axis=0)
        index,opposing=map(segments,digits)
        span=np.linalg.norm(index[1],axis=1).sum()
        def tip(chain,rotations):
            origin,steps=chain
            total=Rotation.identity()
            for step,r in zip(steps,rotations):
                total=total*r
                origin=origin+total.apply(step)
            return origin
        default=Rotation.from_euler("xyz",[pose[k] for chain in digits for k in chain],degrees=True)
        def rotations(x):
            return Rotation.from_rotvec(np.vstack([np.outer(x[:3],basis.apply([1.,0,0])),
                                                   x[3:].reshape(3,3)]))*default
        def residual(x):
            rot=rotations(x)
            gap=np.linalg.norm(tip(index,rot[:3])-tip(opposing,rot[3:]))
            return np.r_[gap/span-.12,.035*x]
        bounds=np.r_[np.full(3,.45),np.full(3,.72),np.full(6,.35)]
        fit=least_squares(residual,np.zeros(12),bounds=(-bounds,bounds),max_nfev=100)
        if fit.success and abs(fit.fun[0])<.04:
            for n,rot in zip(digits[0]+digits[1],rotations(fit.x)):
                pose[n]=rot.as_euler("xyz",degrees=True).tolist()
            if parts is not None and pads is not None:
                pads[side]=fit_pads(parts,rig,pose,digits,rotations,fit.x)
        else:
            result.pop("hand"+side+".pinch")
    else:
        result.pop("hand"+side+".pinch")
    return result


def suite(parts,d):
    bones=dict(d.get("bones",{}))
    names={b["name"] for b in skeleton(parts)}
    if any(p.origin.get("kind")=="base" for p in parts.values()):
        from .bases import PROFILES
        for key, options in PROFILES["bones"].items():
            matches = names.intersection(options)
            if len(matches)==1 and not matches.intersection(bones.values()):
                bones.setdefault(key,next(iter(matches)))
    poses={}
    unavailable={}
    pads={}
    def add(key,rot=None,expressions=None):
        rot=rot or {}
        missing=sorted(rot.keys()-bones.keys())
        if missing:
            unavailable[key]=missing
            return
        pose=dict(rotate={bones[k]:v for k,v in rot.items()})
        if expressions:
            pose["expressions"]=expressions
        poses[key]=pose
    for side,sign in (("Left",1),("Right",-1)):
        add("raise"+side,{side+"UpperArm":[0,-55*sign,0]})
        add("bend"+side,{side+"LowerArm":[0,0,-98*sign]})
        add("point"+side,{side+"UpperArm":[0,18*sign,-52*sign],side+"LowerArm":[0,0,-25*sign]})
        if not any(p.origin.get("_finger_bones") and p.origin["side"]==sign for p in parts.values()):
            hand=imported_gestures(skeleton(parts),bones,side,parts,pads)
            if hand and "hand"+side+".pinch" not in hand:
                unavailable["hand"+side+".pinch"]=["fingertip_alignment"]
            poses.update(hand)
            if hand and "point"+side in poses:
                poses["point"+side]["rotate"].update(hand["hand"+side+".point"]["rotate"])
        for p in parts.values():
            if p.origin.get("_finger_bones") and p.origin["side"]==sign and "point"+side in poses:
                point=d.get("poses",{}).get(p.name+".point",{})
                poses["point"+side]["rotate"].update(point.get("rotate",{}))
        add("wrist"+side,{side+"Hand":[20,27*sign,-8*sign]})
        add("step"+side,{side+"UpperLeg":[-45,0,0],side+"LowerLeg":[65,0,0]})
    add("sit",{side+joint:[x,0,0] for side in ("Left","Right")
               for joint,x in (("UpperLeg",-80),("LowerLeg",85))})
    add("twist",dict(spine=[0,0,32]))
    add("bow",dict(head=[22,0,0]))
    add("turn",dict(head=[0,0,46]))
    controls=d.get("expressions",{})
    for prefix in [k[:-5] for k in controls if k=="blink" or k.endswith(".blink")]:
        for label,keys in (("half",{"blink":.5}),("winkL",{"blink.L":1}),("winkR",{"blink.R":1}),
                 ("smileBlink",dict(smile=.8,blink=.65)),("surpriseVowel",dict(surprise=.85,aa=.9)),
                 ("speakTurn",dict(oh=.85,lookLeft=.5))):
            weights={}
            missing=[]
            for k,v in keys.items():
                if prefix+k in controls:
                    weights[prefix+k]=v
                elif k=="smile" and all(prefix+k+j in controls for j in (".L",".R")):
                    weights.update({prefix+k+j:v for j in (".L",".R")})
                else:
                    missing.append(prefix+k)
            key=prefix+label
            if missing:
                unavailable[key]=missing
                if not weights:
                    continue
                key+=".partial"
            add(key,dict(head=[-8,0,30]) if label in ("speakTurn","surpriseVowel") else {},weights)
    return poses,dict(bones=bones,unavailable=unavailable,generated=list(poses),fingertips=pads)


def locate(scene,row,renderer,views):
    """Project a diagnostic sample. A pixel blocked by another surface is not a visible defect."""
    from .camera import project
    from .camera import Camera
    probes=[]
    for n,a in row["shape"].items():
        if a["degenerate"] or a["collapsed"] or a.get("reversed_triangles"):
            t=(a.get("examples") or [a["most_compressed"]])[0]
            if t is not None:
                probes.append((a,n,t))
    for a in row["contacts"].values():
        if a["state"]=="fail" and a.get("example"):
            p=a["example"][0]
            probes.append((a,p["part"],p["triangle"]))
    if not probes:
        return
    points=[]
    for a,n,t in probes:
        p=scene[n].v[scene[n].f[t]].mean(0)
        points.append(p)
        a.update(sample_mm=p.tolist(),sample_triangle=int(t),views=[])
    points=np.array(points)
    for view in views:
        cam=Camera(dict(view=view,size=[512,512]),scene)
        depth=renderer.surface(scene,cam)
        pixels=np.rint(project(cam,points)).astype(int)
        for (a,n,_),(x,y),z in zip(probes,pixels,(points-cam.center)@cam.axes[2]):
            first=depth.names[depth.labels[y,x]]
            a["views"].append(dict(view=view,pixel=[int(x),int(y)],first=first,
                sample_visible=bool(first==n and abs(z-depth.depth[y,x])<=depth.pitch)))


def summarize(rows):
    events=[]
    for key,r in rows.items():
        for group in ("contacts","seams","visibility","face","shape","framing"):
            for n,a in r.get(group,{}).items():
                score=(a.get("collapsed",0)+a.get("pinched",0)+a.get("self_intersections",0)+a.get("degenerate",0)
                       +a.get("reversed_triangles",0))
                if a.get("state") in ("review","fail","not_run") or a.get("weight_mismatches"):
                    score+=max(1,a.get("triangle_pairs",0))
                if score:
                    events.append(dict(frame=key,check=group,id=n,severity=int(score),parts=a.get("parts",[n]),
                        views=[x["view"] for x in a.get("visible",a.get("views",[]))
                               if x.get("sample_visible",True) and x.get("visible_px",1)>0],
                        triangle=a.get("sample_triangle",a.get("most_compressed")),example=a.get("example")))
    return dict(first=events[0] if events else None,worst=max(events,key=lambda e:e["severity"]) if events else None,
                events=events)


def joint_folds(part,original,pose,rig):
    """Triangle orientation in the co-rotating frame. Whole-limb rotations are not flips."""
    if part.skin is None or not pose.get("rotate"):
        return {}
    from .performance import transforms,skin_points
    palette=transforms(rig,pose)
    palette[:,:3,3]=0
    def area(p):
        a,b,c=p.v[p.f].transpose(1,0,2)
        return np.cross(b-a,c-a)
    base=area(original)
    new=area(part)
    average=np.zeros_like(base)
    for col in range(3):
        average+=skin_points(base,part.skin[part.f[:,col]],palette)/3
    flipped=np.flatnonzero((average*new).sum(1)<-1.e-10)
    return dict(reversed_triangles=len(flipped),examples=flipped[:6].tolist())
