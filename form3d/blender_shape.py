"""Render an authored scene in a fixed orthographic comparison rig."""
import json
from pathlib import Path
import sys
import math
import bpy
from mathutils import Vector
import numpy as np


def save_copy(filename):
    path = Path(filename)
    if path.exists():
        raise FileExistsError("请指定新的工程文件 " + str(path))
    status = bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, compress=True)
    if 'FINISHED' not in status or not path.is_file() or not path.stat().st_size:
        raise RuntimeError("工程另存未完成 " + str(path))
    # Read the saved data directory without replacing the active scene.
    with bpy.data.libraries.load(str(path), link=False) as (source, _):
        if not source.scenes:
            raise RuntimeError("另存工程中没有可读场景 " + str(path))
    print("FORM3D_SAVED " + json.dumps(str(path)), flush=True)


def render(scene, shots, stage, samples, device):
    from mathutils import Euler
    scale = 1000 * scene.unit_settings.scale_length
    if not any(stage in shot for shot in shots):
        return []
    if scene.render.engine == 'CYCLES':
        scene.cycles.samples = samples
        scene.cycles.use_denoising = True
        scene.cycles.seed = 0
        scene.cycles.use_animated_seed = False
        if device != 'SCENE':
            scene.cycles.device = 'CPU'
            if device != 'CPU':
                prefs = bpy.context.preferences.addons['cycles'].preferences
                prefs.compute_device_type = device
                prefs.refresh_devices()
                if any(d.type == device for d in prefs.devices):
                    for d in prefs.devices:
                        d.use = d.type == device
                    scene.cycles.device = 'GPU'
    cam = bpy.data.objects.new('Form3D review', bpy.data.cameras.new('Form3D review'))
    scene.collection.objects.link(cam)
    cam.data.type = 'ORTHO'
    cam.data.clip_start, cam.data.clip_end = 1. / scale, 100000. / scale
    scene.camera = cam
    scene.render.use_border = False
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_file_extension = True
    scene.render.use_persistent_data = scene.cycles.device == 'CPU'
    result = []
    for shot in shots:
        if stage not in shot:
            continue
        out = Path(shot[stage])
        if out.exists():
            raise ValueError('预览文件已存在 ' + str(out))
        w,h = shot['size']
        scene.render.resolution_x,scene.render.resolution_y = w,h
        cam.rotation_euler = Euler((math.radians(90-shot.get('elevation_deg',0)),0,math.radians(shot.get('yaw_deg',0))))
        cam.location = Vector(shot['center_mm'])/scale + cam.rotation_euler.to_matrix() @ Vector((0,0,4000/scale))
        cam.data.ortho_scale = shot['width_mm'] * max(1,h/w) / scale
        scene.render.filepath = str(out)
        bpy.context.view_layer.update()
        status = bpy.ops.render.render(write_still=True,scene=scene.name)
        if 'FINISHED' not in status or not out.is_file() or not out.stat().st_size:
            raise RuntimeError("预览未完成 " + str(out))
        result.append(str(out))
    return result


def plan(scene, edits):
    from form3d.shape_field import sculpt
    scale=scene.unit_settings.scale_length*1000.
    groups={}
    for step,edit in enumerate(edits):
        for name in edit.get("parts",[]) or [edit.get("part")]:
            groups.setdefault(name,[]).append(step)
    updates={}
    batches={}
    for name,steps in groups.items():
        obj=scene.objects.get(name)
        if not obj or obj.type!='MESH' or obj.data.users>1:
            raise ValueError("请指定独立网格 "+str(name))
        data=obj.data
        if data.shape_keys and not data.shape_keys.use_relative:
            raise ValueError("需相对形态键 "+name)
        original=np.empty((len(data.vertices),3),'f')
        ref=data.shape_keys.reference_key.data if data.shape_keys else data.vertices
        ref.foreach_get("co",original.ravel())
        matrix=np.asarray(obj.matrix_world,dtype=float)*scale
        world=original@matrix[:3,:3].T+matrix[:3,3]
        tri=np.empty((len(data.loop_triangles),3),'i')
        data.loop_triangles.foreach_get('vertices',tri.ravel())
        batches.setdefault(tuple(steps),[]).append((name,original,matrix,world,tri))
    for steps,batch in batches.items():
        # Keep material splits coupled during the face guard, too.
        base=np.concatenate([row[3] for row in batch])
        starts=np.cumsum([0]+[len(row[3]) for row in batch])
        faces=np.concatenate([row[4]+start for start,row in zip(starts,batch)])
        try:
            changed,stats,relaxed=sculpt(base,faces,[edits[i] for i in steps])
        except ValueError as e:
            raise ValueError(", ".join(row[0] for row in batch)+" / "+str(e)) from e
        for start,(name,original,matrix,world,_) in zip(starts,batch):
            shift=changed[start:start+len(world)]-world
            ids=np.flatnonzero(np.any(shift!=0,axis=1))
            if not len(ids):
                raise ValueError("作用区未覆盖网格 "+name)
            coords=original.copy()
            coords[ids]+=shift[ids]@np.linalg.inv(matrix[:3,:3].T)
            updates[name]=(original,coords,ids,dict(vertices=len(world),changed=len(ids),
                peak_mm=float(np.max(np.linalg.norm(shift,axis=1))),relaxations=relaxed,step_ids=list(steps)))
    return updates


def apply(scene, updates, key):
    for name in updates:
        obj=scene.objects[name]
        if obj.data.shape_keys and key in obj.data.shape_keys.key_blocks:
            raise ValueError("形态键已存在 "+name+" / "+key)
    for name,(_,values,_,_) in updates.items():
        obj=scene.objects[name]
        if not obj.data.shape_keys:
            obj.shape_key_add(name="Basis",from_mix=False)
        block=obj.shape_key_add(name=key,from_mix=False)
        block.data.foreach_set('co',values.ravel())
        block.value=1.0
        obj.data.update()
    bpy.context.view_layer.update()


def save_patch(path, updates, key):
    arrays={}
    meta={"format":"form3d.keys/1","key":key,"parts":[]}
    for i,(name,(base,new,ids,_)) in enumerate(updates.items()):
        meta["parts"].append(dict(name=name,count=len(base)))
        arrays[f"ids{i}"]=ids.astype(np.int32)
        arrays[f"base{i}"]=base[ids]
        arrays[f"new{i}"]=new[ids]
    with open(path,"xb") as stream:
        np.savez_compressed(stream,meta=json.dumps(meta),**arrays)


def load_patch(path, scene=None):
    """Add a saved relative shape key to matching objects in an open Blender scene."""
    scene=scene or bpy.context.scene
    updates={}
    with np.load(path,allow_pickle=False) as doc:
        meta=json.loads(str(doc["meta"]))
        if meta.get("format")!="form3d.keys/1":
            raise ValueError("不支持的形态键格式")
        for i,entry in enumerate(meta["parts"]):
            name=entry["name"]
            obj=scene.objects[name]
            data=obj.data
            if obj.type!="MESH" or data.users>1 or len(data.vertices)!=entry["count"] or (
                    data.shape_keys and not data.shape_keys.use_relative):
                raise ValueError("源网格或形态键不匹配 "+name)
            source=data.shape_keys.reference_key.data if data.shape_keys else data.vertices
            coords=np.empty((len(source),3),'f')
            source.foreach_get("co",coords.ravel())
            ids=doc[f"ids{i}"]
            if not np.array_equal(coords[ids],doc[f"base{i}"]):
                raise ValueError("源顶点已变化 "+name)
            coords[ids]=doc[f"new{i}"]
            updates[name]=(None,coords,ids,None)
    apply(scene,updates,meta["key"])
    return list(updates)


def main(q):
    scene=bpy.context.scene
    if "frame" in q:
        scene.frame_set(q["frame"])
    edits=q["edits"]
    updates=plan(scene,edits)
    shots=q.get('shots',[])
    key=q.get('key','Form3D.Profile')
    def images(stage):
        return render(scene,shots,stage,q.get('samples',12),q.get('device','SCENE'))
    # Save the authored camera and render settings before setting up review
    # views. The temporary camera only exists in the headless process.
    if q.get('out'):
        apply(scene,updates,key)
        save_copy(q['out'])
        blocks=[scene.objects[name].data.shape_keys.key_blocks[key] for name in updates]
        for block in blocks:
            block.value=0.
        before=images('before')
        for block in blocks:
            block.value=1.
    else:
        before=images('before')
        apply(scene,updates,key)
    after=images('after')
    if q.get('patch'):
        save_patch(q['patch'],updates,key)
    return dict(source=q['source'],key=key,objects={name:e[-1] for name,e in updates.items()},
                before=before,after=after,patch=q.get('patch'),out=q.get('out'))


if __name__=="__main__":
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    args=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    if args:
        if len(args)!=1:
            raise ValueError("请在 -- 后指定一个形态键补丁")
        print("FORM3D "+json.dumps({"loaded":load_patch(args[0])}))
    else:
        print("FORM3D "+json.dumps(main(json.load(sys.stdin)),allow_nan=False))
