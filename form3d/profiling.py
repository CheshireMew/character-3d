"""Stage timings and geometry reproducibility for the current immutable revision."""
import os
import time
import numpy as np
from .validation import require
from .camera import Camera


def memory():
    if os.name=="nt":
        import ctypes as C
        from ctypes.wintypes import DWORD,HANDLE
        class Counters(C.Structure):
            _fields_=[("cb",DWORD),("faults",DWORD),("peak",C.c_size_t),("working",C.c_size_t),
                      ("tail",C.c_size_t*6)]
        c=Counters()
        c.cb=C.sizeof(c)
        k=C.windll.kernel32
        k.GetCurrentProcess.restype=HANDLE
        get=C.windll.psapi.GetProcessMemoryInfo
        get.argtypes=[HANDLE,C.POINTER(Counters),DWORD]
        require(get(k.GetCurrentProcess(),C.byref(c),c.cb),"无法读取进程内存")
        return c.working,c.peak
    import resource
    import sys
    return None,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=="darwin" else 1024)


def measure(db,renderer,q):
    from .delivery import release
    from .reference_metrics import evaluate
    from .performance import pose_scene
    from .pose_review import contacts,seams,shape
    from .studio.playback import runtime,sample_scene,tracks
    rev=q.get("rev",db.head)
    parts,d=db.scene(rev),db.design(rev)
    n=q.get("runs",2)
    require(type(n) is int and 2<=n<=10,"重现性需要 2 至 10 次相同输入")
    camera=Camera(q.get("camera",dict(view="three",size=[384,384])),parts)
    pose=q.get("pose")
    clip=q.get("clip")
    require(not (pose and clip),"请选择姿势或者内嵌轨道")
    if clip:
        from .review import require_project
        require_project(db,rev)
    logs=[]
    peak=0.
    deviation=0
    compare=None
    same=True
    for i in range(n):
        log={}
        start=time.perf_counter()
        def stage(name,fn,*args):
            now=time.perf_counter()
            value=fn(*args)
            cost=time.perf_counter()-now
            live,high=memory()
            log[name]=dict(ms=round(cost*1000,3),working_bytes=live,process_peak_bytes=high)
            return value
        if clip:
            with runtime(parts,d) as gl:
                moved=stage("skin",sample_scene,gl,parts,tracks(gl,clip["name"]),float(clip["seconds"]))
        else:
            moved=stage("skin",pose_scene,parts,d,d["poses"][pose] if pose else {})
        image=stage("projection",renderer.surface,moved,camera)
        stage("shape",shape,moved,parts)
        stage("seams",seams,moved,d)
        if d.get("contacts"):
            stage("contact",contacts,moved,d,renderer)
        if d.get("references"):
            stage("references",evaluate,renderer,moved,d)
        if q.get("delivery",True):
            result=stage("export_readback",release,db,dict(rev=rev),renderer)
            log["export_readback"].update(bytes=result["bytes"],verified=result["verification"]["state"])
        elapsed=time.perf_counter()-start
        logs.append(dict(total_ms=round(elapsed*1000,3),stages=log))
        if compare:
            baseline,view=compare
            for name,p in baseline.items():
                b=moved[name]
                same &= np.array_equal(p.f,b.f)
                peak=max(peak,float(np.linalg.norm(p.v-b.v,axis=1).max()))
            deviation=max(deviation,int((view.labels!=image.labels).sum()))
        else:
            compare=moved,image
    median={k:float(np.median([r["stages"][k]["ms"] for r in logs])) for k in logs[0]["stages"]}
    return dict(rev=rev,runs=logs,median_ms=median,bottleneck=max(median,key=median.get),peak_mm=peak,
                triangles=sum(len(p.f) for p in parts.values()),projection_changed_px=deviation,
                memory_scope="current Form3D process lifetime high-water mark, excludes external players and GPU",
                peak_bytes=max(t["process_peak_bytes"] for r in logs for t in r["stages"].values()),
                topology_identical=same,state="repeatable" if same and peak<=1.e-7 and not deviation else "review")
