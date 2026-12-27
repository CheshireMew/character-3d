"""Blender background bridge for Form3D curved hair blades."""
from pathlib import Path
import sys
import json
import bpy
import numpy as np

def get(source, key, width=1, dtype='f'):
    v = np.empty(len(source)*width, dtype)
    source.foreach_get(key, v)
    return v.reshape(-1,width) if width>1 else v

def locks(scene):
    return {int(ob['分区编号']): ob for ob in scene.objects if '分区编号' in ob}

def capture(folder, scene):
    scene.frame_set(1)
    data={}
    kept=[]
    for number,ob in sorted(locks(scene).items()):
        if ob.get('建模'):
            kept.append(number)
            continue
        mesh=ob.data
        pos=get(mesh.vertices,'co',3).astype('d')
        a=np.asarray(ob.matrix_world)
        world=1000*(pos@a[:3,:3].T+a[:3,3])
        faces=get(mesh.loop_triangles,'vertices',3,'i')
        exterior=get(mesh.loop_triangles,'material_index',1,'i')==0
        idx,loc=np.unique(faces[exterior],return_inverse=True)
        data['v%d'%number]=world[idx].astype('f')
        data['f%d'%number]=loc.reshape(-1,3).astype('i')
        data['i%d'%number]=idx.astype('i')
    data['keep']=np.array(kept,dtype='i')
    data['source']=np.array(bpy.data.filepath)
    with (folder/'exterior.npz').open('xb') as stream:
        np.savez(stream,**data)
    print(json.dumps(dict(parts=(len(data)-2)//3,keep=kept)))

if __name__=='__main__':
    op,directory,*args=sys.argv[sys.argv.index('--')+1:]
    folder=Path(directory).resolve()
    if op=='capture':capture(folder,bpy.context.scene)
    elif op=='build':build(folder,bpy.context.scene,Path(args[0]).resolve())
    else:raise ValueError(op)

