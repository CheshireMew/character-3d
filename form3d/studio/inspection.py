"""Read actual Three.js runtime poses. A sample with no declared pairs never certifies clearance."""
from dataclasses import replace
from pathlib import Path
import json
import numpy as np
from ..validation import fields, require
from .three_player import read_player
from ..file_info import stamp


def spoken(path,gl,duration,aliases=None):
    extras=gl.d["scenes"][0].get("extras",{})
    controls=extras["nyxie"].get("faceControls",[]) if "nyxie" in extras else extras.get("form3d",{}).get("expressions",{})
    return speech_curves(path,controls,duration,aliases)


def speech_curves(path,controls,duration,aliases=None):
    source=stamp(path)
    data=json.loads(Path(path).read_text("utf-8-sig"))
    fps=data["fps"]
    raw={**data["mouth"],**data.get("add",{})}
    aliases={} if aliases is None else aliases
    require(isinstance(aliases,dict) and aliases.keys()<=raw.keys() and all(isinstance(x,str) and x for x in aliases.values()),
            "口播映射需要有效的源通道与目标表情","mapping")
    curves={aliases.get(k,k):v for k,v in raw.items()}
    require(len(raw)==len(curves)==len(data["mouth"])+len(data.get("add",{})),"口播通道重名","mapping")
    require(curves and np.isfinite(fps) and fps>0 and len({len(x) for x in curves.values()})==1,"口播控制轨长度或帧率不一致")
    n=len(next(iter(curves.values())))
    require(n>0 and np.isfinite(list(curves.values())).all(),"口播控制轨包含无效数值")
    unknown=curves.keys()-set(controls)
    require(not unknown,"当前角色没有这些口播控制","mapping",missing=sorted(unknown))
    require(stamp(path)==source,"读取口播时输入已变化","stale")
    peaks=[int(np.argmax(abs(np.asarray(x))))/fps for x in curves.values()]
    return dict(fps=fps,curves=curves),dict(source=source,frames=n,fps=fps,
        channels=list(curves),mapping=aliases,seconds=(n-1)/fps,clip_seconds=duration,
        outside_clip=max(0,n-int(np.floor(duration*fps+1e-4))-1)),peaks


def frame_limits(parts,d,rules):
    """Fix the shot on the rest pose once. Do not reframe to follow a moving hand."""
    from ..camera import Camera
    from ..character_regions import group
    from ..camera import project
    require(isinstance(rules,dict),"framing 需要按镜头名登记")
    targets={}
    for name,spec in rules.items():
        fields(spec,"camera parts margin_px")
        cam=Camera(spec["camera"],parts)
        margin=spec.get("margin_px",0)
        names=spec["parts"]
        require(isinstance(names,list) and names and 0<=margin<min(cam.size)/2,"请指定检查部件和有效的镜头边距")
        for key in names:
            ids={n:np.unique(parts[n].f[ix]) for n,ix in group(parts,d,key).items()}
            targets[name+"/"+key]=(cam,margin,ids,name,key)
    def measure(scene):
        result={}
        for label,(cam,margin,ids,name,key) in targets.items():
            xy=project(cam,np.vstack([scene[n].v[ix] for n,ix in ids.items()]))+.5
            low,high=xy.min(0),xy.max(0)
            edges=np.r_[low,cam.size-high]
            result[label]=dict(parts=[key],views=[dict(view=name)],camera=cam.as_dict(),
                    margin_px=margin,edges_px=dict(zip(("left","top","right","bottom"),edges.tolist())),
                    outside=int(((xy<margin)|(xy>np.array(cam.size)-margin)).any(axis=1).sum()),
                    state="review" if edges.min()<margin else "pass")
        return result
    return measure


def check(parts,d,renderer,request,base,rev,on_frame=None):
    from ..pose_metrics import shape,seams,contacts,visibility,face_gaps
    from ..stress import summarize,locate
    from ..delivery_mesh import prepare
    from ..glb import decode
    from ..rig import model
    from .playback import assemble,runtime,tracks,sample_times,sample_scene
    if request is True:
        request={}
    fields(request,"clips fps views seek framing area_candidates")
    framing=frame_limits(parts,d,request.get("framing",{}))
    fps=request.get("fps",30)
    require(12<=fps<=120,"动作采样频率需要在 12 至 120 之间")
    original=any(p.origin.get("_runtime") for p in parts.values())
    if original:
        with runtime(parts) as gl:
            raw=assemble(gl,parts,base,d,rev).build()
    else:
        expanded,ix,_=prepare(parts,d,{},None)
        raw=model(expanded,d,source=parts,mapping=ix,rev=rev)
    gl=decode(raw)
    clips=request.get("clips",[a["name"] for a in gl.d.get("animations",[])])
    require(isinstance(clips,list) and clips,"没有可供复查的动作")
    jobs=[]
    speech={}
    for name in clips:
        spec=dict(name=name) if isinstance(name,str) else name
        fields(spec,"name times face face_track face_map tail")
        tail=spec.get("tail","report")
        require(tail in ("report","hold") and ("tail" not in spec or "face_track" in spec),
                "口播超长处理支持 report 或 hold")
        require("face_map" not in spec or "face_track" in spec,"请为口播映射提供 face_track")
        channels=tracks(gl,spec["name"])
        times=sample_times(channels,spec.get("times"))
        voice=None
        if "face_track" in spec:
            require("face" not in spec,"同一动作只能使用一组表情输入")
            duration=float(max(x[0][-1] for x in channels.values()))
            voice,speech[spec["name"]],peaks=spoken(spec["face_track"],gl,duration,spec.get("face_map"))
            audit=speech[spec["name"]]
            audit.update(tail=tail,held_frames=0,unplayed_frames=audit["outside_clip"])
            if tail=="hold" and audit["outside_clip"]:
                # Keep the clip clamped on its final pose while speech advances on its own clock.
                count=audit["outside_clip"]
                times=sorted(set(times+[duration]+[i/audit["fps"] for i in range(audit["frames"]-count,audit["frames"])]))
                audit.update(held_frames=count,unplayed_frames=0)
            if "times" not in spec:
                times=sorted(set(times+[t for t in peaks if t<=duration]))
        schedule=[[float(t),"play"] for t in sorted(set([0.,*times]))]
        if request.get("seek",True) and len(times)>1:
            schedule.extend([[float(times[0]),"rewind"],[float(times[-1]),"seek"]])
        jobs.append(dict(name=spec["name"],schedule=schedule,fps=fps,face=spec.get("face"),voice=voice))
    names=list(dict.fromkeys(p.origin["mesh"] if original else n for n,p in parts.items()))
    meta,frames=read_player(raw,names,jobs)
    ranges={}
    start=0
    for n in names:
        end=start+meta["materials"][n]["vertices"]
        ranges[n]=slice(start,end)
        start=end
    refs={}
    if not original:
        for n,a in ix.items():
            unique,refs[n]=np.unique(a,return_index=True)
            require(np.array_equal(unique,np.arange(len(parts[n].v))),"播放版映射有缺口",part=n)
    outputs={}
    views=request.get("views",["front","three","side","back"])
    current=None
    active=False
    candidates={}
    threshold=request.get("area_candidates")
    if threshold is not None:
        require(original and .15<=threshold<=1,"播放版面积筛查比例需要在 0.15 与 1 之间")
        def area(p):
            a,b,c=p.v[p.f].transpose(1,0,2)
            return np.linalg.norm(np.cross(b-a,c-a),axis=1)
        reference_area={k:area(p) for k,p in parts.items()}
        candidates={k:set() for k in parts}
    for i,(row,xyz) in enumerate(zip(meta["frames"],frames)):
        name,t=row["name"],row["seconds"]
        if name!=current:
            current=name
            channels=tracks(gl,name)
        reference=sample_scene(gl,parts,channels,t)
        scene={}
        for n,p in parts.items():
            key=p.origin["mesh"] if original else n
            ids=p.source_ids if original else refs.get(n,slice(None))
            scene[n]=replace(p,v=xyz[ranges[key]][ids],shading=None)
        if on_frame:
            on_frame(i,scene)
        if threshold is not None:
            for k,p in scene.items():
                candidates[k].update(np.flatnonzero(area(p)<reference_area[k]*threshold).tolist())
        active|=row["active"]
        delta={n:float(np.linalg.norm(p.v-reference[n].v,axis=1).max()) for n,p in scene.items()}
        declared=contacts(scene,d,renderer)
        baseline=contacts(reference,d,renderer)
        live_shape=shape(scene,parts)
        track_shape=shape(reference,parts)
        diagnostics={k:dict(runtime=v["degenerate"],tracks=track_shape[k]["degenerate"],
                             compressed_delta=v["collapsed"]-track_shape[k]["collapsed"])
                     for k,v in live_shape.items() if v["degenerate"] or v["collapsed"] or track_shape[k]["degenerate"]}
        outputs[i]=dict(**row,peak_vs_tracks_mm=delta,contacts=declared,track_contacts=baseline,
                        deformation=diagnostics,
                        new_collisions=[k for k,v in declared.items() if v["state"]=="fail" and baseline[k]["state"]!="fail"],
                        seams=seams(scene,d),shape=live_shape,face=face_gaps(scene),
                        visibility=visibility(scene,d,renderer,views),framing=framing(scene))
        locate(scene,outputs[i],renderer,views)
    summary=summarize(outputs)
    for k in ("first","worst"):
        if summary[k]:
            frame=outputs[summary[k]["frame"]]
            summary[k].update(clip=frame["name"],seconds=frame["seconds"],mode=frame["mode"])
    bad=any(a.get("state")=="fail" or a.get("self_intersections") or a.get("degenerate")
            for r in outputs.values() for key in ("contacts","seams","shape","face") for a in r[key].values())
    return dict(player="Three.js r"+meta["version"],frames=list(outputs.values()),summary=summary,speech=speech,
                area_candidates={k:sorted(v) for k,v in candidates.items() if v},
                scope="track poses, runtime contact, cloth, spring and mapped ear/hair morphs; excludes camera shader offsets",
                contacts="sampled" if d.get("contacts") else "not_run",physics="runtime" if active else "no_active_driver",
                state="fail" if bad else "review" if summary["events"] or not d.get("contacts")
                or any(x["unplayed_frames"] for x in speech.values()) else "measured")
