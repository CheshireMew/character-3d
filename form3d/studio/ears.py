"""Convert only the visible ear down in the character library into lightweight ribbon guides."""
from pathlib import Path
import sys, bpy
import numpy as np
sys.dont_write_bytecode=True
import os
root=Path(os.environ['FORM3D_NYXIE_LEGACY_HOME'])
sys.path.insert(0,str(root.parent))
from nyxie_realtime06 import sc,head,rig,stage,C
def export_ears():
    inst=sc.objects[stage.head_name]
    transform=np.linalg.inv(np.array(rig.pose.bones['Head'].matrix)) @ np.array(inst.matrix_world)
    pieces=[]
    rng=np.random.default_rng(806)
    for ob in head.children['07  猫耳与耳毛'].all_objects:
        if ob.hide_render or ob.type!='CURVES':continue
        inner='耳内' in ob.name
        data=ob.data
        count=len(data.curves)
        n=len(data.points)//count
        if count*n!=len(data.points):raise ValueError('需要等长导线')
        p=np.empty((count,n,3),'f')
        data.attributes['position'].data.foreach_get('vector',p.ravel())
        radii=np.empty((count,n),'f')
        data.attributes['radius'].data.foreach_get('value',radii.ravel())
        # Keep the parent bone in charge of all head turns. No dependency on the hairstyle.
        ma=transform@np.array(ob.matrix_world)
        sel=np.sort(rng.choice(count,size=min(count,1850 if inner else 420),replace=False))
        pos=p[sel][:,np.linspace(0,n-1,6).round().astype('i')]
        local=(pos@ma[:3,:3].T+ma[:3,3])@C.T
        rad=np.clip(radii[sel,0]/(4e-5 if inner else 1e-4),.62,1.45)
        width=(.00135 if inner else .00042)*rad
        # Occlusion increases at the root and in the recessed part of each ear.
        light=np.clip((-.016-pos[:,:,1])/.048,0,1)
        lum=np.clip(.81+.22*light+rng.normal(0,.04,(len(sel),1)),.69,1.1)
        pieces.append(np.concatenate((local,np.broadcast_to(width[:,None,None]*(1 if inner else -1),local.shape[:2]+(1,)),lum[...,None]),axis=2))
        print('EAR',ob.name,len(sel),local.min((0,1)),local.max((0,1)))
    if len(pieces)!=4:raise ValueError('检查猫耳分组')
    np.concatenate(pieces).astype('<f4').tofile(root/'ears.bin')
if __name__=='__main__': export_ears()

