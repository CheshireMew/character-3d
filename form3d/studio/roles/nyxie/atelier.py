"""Publish an Atelier master on the indexed Gold10 actor without reordering the rig.
Run in Blender with -- <master.blend> <Gold10.glb> <new.glb> <work directory>.
The source master remains read-only. Bind-space samples follow all blendshapes.
"""
import sys
from pathlib import Path
import json
import numpy as np
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import nyxie_glb as ng
master,base,dest,work=map(Path,sys.argv[sys.argv.index('--')+1:])
if dest.exists():
    raise FileExistsError(str(dest))
bpy.ops.wm.open_mainfile(filepath=str(master),load_ui=False,use_scripts=False)
s=bpy.context.scene
gl=ng.load(base)
g=gl.d
ac=g['scenes'][0]['extras']['nyxie']
controller=json.loads(s['NX_HD39'])
board=s.objects[controller['object']].modifiers[controller['modifier']].properties.inputs
if getattr(board,controller['mode']).value!=controller['modes']['off'] or s.get('NX_BaseColorSource')!='blender':
    raise ValueError('需要已选用 Blender 底色并关闭高清微距的母版')
def arr(d,k='co',n=3,t='f'):
    a=np.empty((len(d),n),t)
    d.foreach_get(k,a.ravel())
    return a

def coords(v):
    return (v[:,[0,2,1]]*[.01,.01,-.01]).astype('f')

def attr(a):
    return gl.acc(a,target=34962)

def indices(a):
    return gl.acc(a.ravel(),'I',target=34963)

def norm(a):
    return a/np.maximum(1e-8,np.linalg.norm(a,axis=1,keepdims=True))

def srgb(v):
    return np.where(v<=.04045,v/12.92,((v+.055)/1.055)**2.4)

def agx(rgb):
    # Use the master's OCIO display transform for the shader's per-vertex output.
    n=len(rgb)
    width=512
    height=(n+width-1)//width
    data=np.ones((height*width,4),'f')
    data[:n,:3]=rgb[:,:3]
    tmp=bpy.data.images.new('Flow samples',width,height,float_buffer=True)
    tmp.pixels.foreach_set(data.ravel())
    tmp.update()
    s.render.image_settings.file_format='PNG'
    s.render.image_settings.color_mode='RGB'
    s.render.image_settings.color_depth='16'
    s.render.dither_intensity=0.
    path=work/'flow-values.png'
    tmp.save_render(str(path),scene=s)
    im=bpy.data.images.load(str(path),check_existing=False)
    result=np.empty(data.shape,'f')
    im.pixels.foreach_get(result.ravel())
    return np.clip(result[:n,:3] if im.is_float else srgb(result[:n,:3]),0,1).copy()

def visible(layer):
    if layer.exclude or layer.collection.hide_render:return
    yield from layer.collection.objects
    for ch in layer.children:yield from visible(ch)


def hair_paint(obj):
    me=obj.data
    nodes=me.materials[1].node_tree.nodes['HairFlow NPR'].node_tree
    # Use the normal of the actual hair for the baked sheen, instead of bake ray direction.
    a=nodes.nodes.new('ShaderNodeNewGeometry')
    def vector(op,x,y):
        n=nodes.nodes.new('ShaderNodeVectorMath')
        n.operation=op
        nodes.links.new(x,n.inputs[0]);n.inputs[1].default_value=y
        return n.outputs['Value']
    def arith(op,x,y=0):
        n=nodes.nodes.new('ShaderNodeMath')
        n.operation=op
        for i,p in enumerate((x,y)):
            if isinstance(p,bpy.types.NodeSocket):nodes.links.new(p,n.inputs[i])
            else:n.inputs[i].default_value=p
        return n.outputs[0]
    dot=vector('DOT_PRODUCT',a.outputs['Normal'],(0,-1,0))
    facing=arith('SUBTRACT',1.,arith('ABSOLUTE',dot))
    for link in list(nodes.nodes['Layer Weight'].outputs['Facing'].links):
        nodes.links.new(facing,link.to_socket)
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True);bpy.context.view_layer.objects.active=obj
    out=me.color_attributes.new(name='BakedFlow',type='FLOAT_COLOR',domain='POINT')
    me.color_attributes.active_color=out
    s.render.engine='CYCLES'
    s.cycles.samples=1
    s.cycles.bake_type='EMIT'
    s.render.bake.target='VERTEX_COLORS'
    s.render.bake.use_clear=True
    bpy.ops.object.bake(type='EMIT',target='VERTEX_COLORS')
    colors=arr(me.color_attributes['BakedFlow'].data,'color',4)
    print('hair raw',np.percentile(colors[:,:3],[0,1,5,50,90,99,100],axis=0),'zero',np.sum(colors[:,0]==0),flush=True)
    return colors


def texcoords(mesh):
    loops=arr(mesh.loops,'vertex_index',1,'i').ravel()
    uv=arr(mesh.uv_layers['UVMap'].data,'uv',2)
    out=np.zeros((len(mesh.vertices),2),'f')
    out[loops]=uv
    if np.max(abs(out[loops]-uv))>1.e-5:
        raise ValueError("需拆分 UV 接缝 "+mesh.name)
    out[:,1]=1-out[:,1]
    return out

def skin(o,me):
    lookup={v.index:joint[v.name] for v in o.vertex_groups if v.name in joint}
    w=np.zeros((len(me.vertices),4),'f')
    j=np.zeros_like(w,dtype='uint16')
    if len(lookup)==1:
        w[:,0]=1
        j[:,0]=next(iter(lookup.values()))
    else:
        for i,v in enumerate(me.vertices):
            links=sorted(((gr.weight,lookup[gr.group]) for gr in v.groups if gr.group in lookup and gr.weight>0),reverse=True)
            for col,(weight,bone) in enumerate(links[:4]):
                j[i,col]=bone
                w[i,col]=weight
        total=w.sum(1)
        if total.min()<=0: raise ValueError("未绑定 "+o.name+' '+str((total<=0).sum()))
        w/=total[:,None]
    return j,w

def normal(me):
    loops=arr(me.loops,'vertex_index',1,'i').ravel()
    result=np.zeros((len(me.vertices),3),'f')
    result[loops]=arr(me.corner_normals,'vector')
    bad=np.linalg.norm(result,axis=1)<.01
    result[bad]=arr(me.vertices,'normal')[bad]
    result[np.linalg.norm(result,axis=1)<.01]=(0,0,1)
    return norm(coords(result))

def triangles(me):
    me.calc_loop_triangles()
    return arr(me.loop_triangles,'vertices',3,'i')

def setpos(a,xyz):
    a['POSITION']=gl.acc(xyz,target=34962,limits=True)

def baked_atlas(im,steps,label):
    # Sample the Blender ramp in linear space into a portable, sRGB glTF atlas.
    # Each cloth sharing an input image may have its own material.
    if steps is None or all(np.allclose(t[1:],1) for t in steps):
        return bytes(im.packed_file.data)
    if im.is_float:raise ValueError("需要 Gold10 的内嵌 sRGB 贴图")
    w,h=im.size
    buf=np.empty((h,w,4),'f')
    im.pixels.foreach_get(buf.ravel())
    knots=np.array(steps)
    for y in range(0,h,80):
        patch=buf[y:y+80,:,:3]
        linear=srgb(patch)
        intensity=np.sqrt(linear@np.array([.2126,.7152,.0722],'f'))
        for c in range(3):
            linear[:,:,c]*=np.interp(intensity,knots[:,0],knots[:,c+1])
        patch[:]=np.where(linear<=.0031308,12.92*linear,1.055*np.power(linear,1/2.4)-.055)
    tex=bpy.data.images.new(label,width=w,height=h,alpha=True,float_buffer=False)
    tex.colorspace_settings.name='sRGB'
    tex.pixels.foreach_set(np.clip(buf,0,1).ravel())
    tex.file_format='PNG'
    tex.update()
    tex.pack()
    raw=bytes(tex.packed_file.data)
    if raw[:4]!=b'\x89PNG':raise ValueError('未生成 PNG 材质 '+label)
    return raw

def palette(o,pr,mat):
    me=o.data
    a=pr['attributes']
    pbr=mat['pbrMetallicRoughness']
    pbr['baseColorFactor']=[1.,1.,1.,1.]
    if 'emissiveFactor' in mat:mat['emissiveFactor']=[0.,0.,0.]
    node=me.materials[0].node_tree.nodes.get('NX Ink Palette')
    if not node:return
    pigment=arr(me.attributes['NX_Pigment'].data,'vector')
    # Preserve glTF's 0..1 colour domain. Restore headroom in the studio.
    factor=np.maximum(1.,pigment.max(axis=0))
    if np.max(factor)>1.00001:
        ac['colorScale'][o.name[3:]]=factor.tolist()
    a.pop('COLOR_0',None)
    if not np.allclose(pigment,1.):
        a['COLOR_0']=attr(np.clip(pigment/factor,0.,1.))
    tex=node.inputs[0].links[0].from_node.image
    steps=[(e.position,*(4.*v for v in e.color[:3])) for e in node.node_tree.nodes['NX Tone'].color_ramp.elements]
    info=pbr['baseColorTexture']
    old=g['textures'][info['index']]['source']
    raw=baked_atlas(tex,steps,o.name+'-Base')
    if not all(np.allclose(t[1:],1) for t in steps) or len(raw)!=g['bufferViews'][g['images'][old]['bufferView']]['byteLength']:
        pbr['baseColorTexture']=gl.texture(o.name+'-Atelier',raw)
    if 'emissiveTexture' in mat:
        mat['emissiveTexture']=pbr['baseColorTexture'].copy()
    if o.name in {'NX_Details','NX_Shoes'}:
        # Keep neutral dielectrics separate from the original polished gold masks.
        mat['doubleSided']=True

def replace_core(o,pr):
    me=o.data
    a=pr['attributes']
    n=g['accessors'][a['POSITION']]['count']
    if o.name=='NX_Shoes':
        if pr.get('targets'):raise ValueError("鞋履含变形，需要迁移权重")
        j,w=skin(o,me)
        a.clear()
        a.update(JOINTS_0=gl.acc(j,'H',target=34962),WEIGHTS_0=attr(w))
        pr['indices']=indices(triangles(me))
    elif n!=len(me.vertices):
        raise ValueError("顶点顺序不兼容 "+o.name)
    if o.name in {'NX_Details','NX_Face'}:
        # Carry the visible triangles through MASK and Geometry Nodes. Preserve all
        # original joint, morph and contact indices, even for the hidden vertices.
        field=me.attributes.new('AtelierIndex','INT','POINT')
        field.data.foreach_set('value',np.arange(len(me.vertices),dtype='i'))
        me.update()
        bpy.context.view_layer.update()
        ev=o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        ids=arr(ev.attributes['AtelierIndex'].data,'value',1,'i').ravel()
        faces=ids[triangles(ev)]
        if ids.min()<0 or ids.max()>=n:raise ValueError(o.name)
        pr['indices']=indices(faces)
        print(o.name,len(ids),'visible',len(faces),'triangles')
    if o.name in {'NX_Coat','NX_Ruby','NX_Slit','NX_Details','NX_Shoes'}:
        setpos(a,coords(arr(me.vertices)))
        a['NORMAL']=attr(normal(me))
        if me.uv_layers.get('UVMap'):a['TEXCOORD_0']=attr(texcoords(me))
    mat=g['materials'][pr['material']]
    if o.name=='NX_Hair':
        rgb=agx(hair_paint(o))
        print('baked range',np.percentile(rgb,[5,50,95],axis=0))
        if np.any(~np.isfinite(rgb)) or np.median(rgb)<.002:raise ValueError('HairFlow bake failed')
        a['COLOR_0']=attr(rgb)
        mat.clear()
        mat.update(name=o.name,doubleSided=True,pbrMetallicRoughness={'metallicFactor':0.,'roughnessFactor':.86})
    elif o.name not in {'NX_Slit','NX_Ruby'}:
        palette(o,pr,mat)


def extras():
    materials={
        'Bow41':([.0284375,.025144,.03699],.65,0.),
        'Tongue41':([.012,.011,.020],.26,0.),
        'Backing41':([.003,.010,.075],.36,0.),
        'Sapphire41':([.006,.055,.47],.115,.06),
        'ShoeGold41':([.98,.55,.124],.22,1.)
    }
    parts={name:[] for name in materials}
    for o in set(visible(bpy.context.view_layer.layer_collection)):
        if o.type!='MESH' or o.hide_render or not o.visible_camera or o.name.startswith('NX_') or not o.data.materials:continue
        label=o.data.materials[0].name
        if '墨黑细织缎布' in label:name='Bow41'
        elif '鞋舌' in label:name='Tongue41'
        elif '弧面蓝宝石' in label:name='Sapphire41'
        elif '深蓝衬底' in label:name='Backing41'
        elif label.startswith('HD35') and '金' in label:name='ShoeGold41'
        else:raise ValueError('未识别部件 '+o.name)
        parts[name].append(o)
        for mod in o.modifiers:
            mod.show_viewport=mod.show_render
            if mod.type=='SUBSURF':mod.levels=min(2,mod.render_levels)
    bpy.context.view_layer.update()
    dg=bpy.context.evaluated_depsgraph_get()
    for name,objs in parts.items():
        if not objs:raise ValueError('缺少部件 '+name)
        blocks=[]
        count=0
        for o in sorted(objs,key=lambda ob:ob.name):
            ev=o.evaluated_get(dg)
            me=ev.data
            if not np.allclose(np.array(ev.matrix_world),np.eye(4),atol=1.e-5):raise ValueError('非绑定空间 '+o.name)
            j,w=skin(o,me)
            blocks.append((coords(arr(me.vertices)),normal(me),j,w,triangles(me)+count))
            count+=len(me.vertices)
        pos,nrm,j,w,tri=[np.concatenate(seq,axis=0) for seq in zip(*blocks)]
        a=dict(NORMAL=attr(nrm),JOINTS_0=gl.acc(j,'H',target=34962),WEIGHTS_0=attr(w))
        setpos(a,pos)
        color,rough,metal=materials[name]
        label='NX_'+name
        material=gl.add('materials',dict(name=label,doubleSided=True,pbrMetallicRoughness=dict(
            baseColorFactor=color+[1.],metallicFactor=metal,roughnessFactor=rough)))
        mesh=gl.add('meshes',dict(name=label,primitives=[dict(attributes=a,indices=indices(tri),material=material)]))
        node=gl.add('nodes',dict(name=label,mesh=mesh,skin=0,extras={'nyxiePart':name}))
        g['scenes'][0]['nodes'].append(node)
        print(label,len(objs),count,len(tri),flush=True)

joint={g['nodes'][n]['name']:i for i,n in enumerate(g['skins'][0]['joints'])}
s.objects['Nyxie_Root'].data.pose_position='REST'
bpy.context.view_layer.update()
ac.update(blenderColor=True,colorScale={},atelier={'master':master.name,'hair':'HairFlow41','hd':False})
for m in g['meshes']:
    print('Sync',m['name'],flush=True)
    replace_core(s.objects[m['name']],m['primitives'][0])
extras()
gl.save(dest)
print('Studio GLB:',dest,dest.stat().st_size)
