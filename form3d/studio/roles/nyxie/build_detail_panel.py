"""Build Nyxie's native material controls from the HD38 master (Blender 5.2).
The saved file only uses stock nodes, simple drivers and the embedded atlases.
"""
import bpy
from pathlib import Path
import sys, json
import numpy as np
from mathutils import Vector, Quaternion
source, dest = [Path(x).resolve() for x in sys.argv[sys.argv.index('--')+1:]]
if dest.exists() or dest == source:
    raise FileExistsError('请使用新的母版文件名')
bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False)
S = bpy.context.scene
assert 'HD38' in S and 'NX_HD39' not in S
groups = {
    "头发与猫耳": "strands:发束细丝 glint:顺发反光 fuzz:猫耳短绒 ear:耳面细节",
    "面部与嘴唇": "skin:肤色与散射 pores:毛孔与细纹 lip:唇纹与润泽 oral:牙齿与舌面",
    "眼睛与眉睫": "iris:虹膜与巩膜 cornea:角膜与泪膜 lids:上下眼睑 lashes:睫毛与眼线 brows:眉毛",
    "上衣与蝴蝶结": "cape:短披肩 blouse:内搭上衣 collar:领口布带 bow:胸前蝴蝶结 backbow:后腰蝴蝶结",
    "衣袖与花边": "chiffon:紫色纱袖 lace:接袖花边 cuffs:腕口荷叶边",
    "裙装与腰封": "belt:腰封布料 skirt:短裙 ruffles:裙摆花边 train:外裙拖尾 lining:内衬",
    "头饰与胸针": "moon:发饰月牙 hairchain:发饰垂链 ruby:猫眼红宝石 brooch:胸针金托 pendant:胸前垂饰",
    "腰饰与袜扣": "buckle:腰封金扣 chain:腰链与吊坠 backmoon:后腰月牙 backchain:后腰挂链 backgem:后腰红宝石 sockring:袜口圆扣",
    "鞋袜与针织": "socks:长袜针织 rib:袜口及袜带 leather:鞋面皮纹 tongue:鞋舌皮纹 strap:搭带与滚边 seam:鞋面缝线 sole:橡胶鞋底",
    "鞋面饰件": "sapphire:蓝宝石 setting:鞋扣与镶边 shoechain:鞋面链条"
}
modes = dict(custom="自定义", on="全部开启", off="全部关闭", clay="灰模检查")
control = bpy.data.objects.new('00 · 高清材质控制',bpy.data.meshes.new('材质面板'))
S.collection.objects.link(control)
control.hide_select = False
control.show_name = False
g = bpy.data.node_groups.new("夜希 · 材质", 'GeometryNodeTree')
g.is_modifier = True
fi = g.interface
fi.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
fi.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
mode = fi.new_socket(name='显示模式',in_out='INPUT',socket_type='NodeSocketMenu')
mode.description='全部开启或关闭不会改变自定义数值。灰模保留自定义的发丝和耳绒，隐去面部描边'
def node(tree,kind,name,x,y):
    n=tree.nodes.new(kind)
    n.label=name
    n.location=(x,y)
    return n
menu=node(g,'GeometryNodeMenuSwitch','显示模式',-850,520)
menu.data_type='FLOAT'
for i,name in enumerate(modes.values()):
    if i<2: menu.enum_items[i].name=name
    else: menu.enum_items.new(name)
gi=node(g,'NodeGroupInput','控制项目',-1200,680)
go=node(g,'NodeGroupOutput','面板',1500,450)
g.links.new(gi.outputs[1],menu.inputs[0])
items={}
# The empty controller carries a summary of the selected values. This keeps
# the native modifier inputs editable and avoids any alteration of the avatar.
totals=[menu.outputs[0]]
for section,fields in groups.items():
    p=fi.new_panel(section,default_closed=bool(items))
    for entry in fields.split():
        key,title=entry.split(':')
        enable=fi.new_socket(name=title,in_out='INPUT',socket_type='NodeSocketBool',parent=p)
        enable.default_value=key!='fuzz'
        enable.force_non_field=True
        enable.description=title+' · 取消时保留强度设置'
        power=fi.new_socket(name=title+'强度',in_out='INPUT',socket_type='NodeSocketFloat',parent=p)
        power.force_non_field=True
        power.subtype='PERCENTAGE'
        power.min_value=0.;power.max_value=100.;power.default_value=100.
        power.description='0% 关闭，100% 保留 HD38 的全部细节'
        items[key]=[title,enable.identifier,power.identifier]
        m=node(g,'ShaderNodeMath',title,-800,-len(items)*185)
        m.operation='MULTIPLY'
        for i,sock in enumerate((enable,power)):
            g.links.new(next(s for s in gi.outputs if s.identifier==sock.identifier),m.inputs[i])
        totals.append(m.outputs[0])
col=0
while len(totals)>1:
    tmp=[]
    for i in range(0,len(totals),2):
        if i+1==len(totals):
            tmp.append(totals[i]);continue
        n=node(g,'ShaderNodeMath','合计',-525+240*col,-i*180*(2**col))
        g.links.new(totals[i],n.inputs[0]);g.links.new(totals[i+1],n.inputs[1])
        tmp.append(n.outputs[0])
    totals=tmp;col+=1
state=node(g,'GeometryNodeStoreNamedAttribute','自定义强度合计',1150,360)
state.data_type='FLOAT';state.domain='POINT';state.inputs['Name'].default_value='detail_sum'
g.links.new(gi.outputs[0],state.inputs['Geometry'])
g.links.new(totals[0],state.inputs['Value']);g.links.new(state.outputs[0],go.inputs[0])
md=control.modifiers.new('高清材质','NODES')
md.node_group=g;md.show_group_selector=False;md.show_manage_panel=False
panel=dict(object=control.name,modifier=md.name,mode=mode.identifier,modes=modes,items=items)
S['NX_HD39']=json.dumps(panel,ensure_ascii=False)
def prop(i):
    return getattr(md.properties.inputs,i)
def drive(target,field,key=None,expr=None):
    pathmap={'m':mode.identifier}
    if key:
        _,e,t=items[key];pathmap.update(e=e,t=t)
    d=target.driver_add(field).driver
    for name,prop_id in pathmap.items():
        var=d.variables.new();var.name=name;var.type='SINGLE_PROP'
        tar=var.targets[0];tar.id=control
        tar.data_path=prop(prop_id).path_from_id()+'.value'
    d.expression=expr or ('1 if m==1 else (0 if m==2 else e*t/100)' if key else 'm==3')
    assert d.is_simple_expression

def take(data,attr,n=1,dtype='i'):
    ar=np.empty((len(data),n),dtype)
    data.foreach_get(attr,ar.ravel())
    return ar.ravel() if n==1 else ar
def shells(o):
    geo=o.data;geo.calc_loop_triangles()
    v=take(geo.vertices,'co',3,'f')*10
    f=take(geo.loop_triangles,'vertices',3)
    # Follow topology across UV splits without welding the actual mesh.
    _,inv=np.unique(v.round(4),axis=0,return_inverse=True);inv=inv.ravel()
    ids=np.arange(inv.max()+1)
    z=inv[f]
    for _ in range(240):
        old=ids.copy()
        np.minimum.at(ids,z.ravel(),ids[z].min(1).repeat(3))
        ids=ids[ids]
        if np.array_equal(old,ids): break
    return v,f,ids[inv[f[:,0]]],take(geo.loop_triangles,'polygon_index')
mapping={}
def mapmat(mat,key):
    assert mat not in mapping or mapping[mat]==key
    mapping[mat]=key
def split_assign(name,assign):
    o=S.objects[name];geo=o.data
    v,f,labels,pi=shells(o)
    orig=take(geo.polygons,'material_index');new=orig.copy()
    slots={}
    for sl in sorted(set(orig)):
        if not (sl in assign):continue
        src=geo.materials[sl]
        for i in np.unique(labels[orig[pi]==sl]):
            hit=(orig[pi]==sl)&(labels==i)
            box=v[f[hit].ravel()]
            key=assign[sl](box)
            if key not in slots:
                if src not in mapping:
                    target=src;slots[key]=int(sl)
                else:
                    target=src.copy()
                    target.name='HD39 · '+items[key][0]
                    slots[key]=len(geo.materials);geo.materials.append(target)
                mapmat(target,key)
            new[pi[hit]]=slots[key]
    geo.polygons.foreach_set('material_index',new)
    geo.update()
    print(name,slots,flush=True)
def gold(box):
    x,y,z=(box.min(0)+box.max(0))*.5
    if z>1410:return 'moon' if z>1539 else 'hairchain'
    if z>1190:return 'brooch' if z>1312 else 'pendant'
    if y>0:return 'backmoon' if z>1060 else 'backchain'
    return 'buckle' if z>1113 else 'chain'
split_assign('NX_Coat',{0:lambda box:'cape' if np.ptp(box[:,0])>300 else 'blouse'})
split_assign('NX_Details',{0:lambda box:'collar' if box[:,2].mean()>1200 else 'belt',1:gold,
    2:lambda box:'bow',3:lambda box:'backgem',4:lambda box:'backbow'})
split_assign('NX_Shoes',{1:lambda box:'sockring' if box[:,2].mean()>300 else 'setting',
    3:lambda box:'rib',4:lambda box:'leather',5:lambda box:'strap',6:lambda box:'sole',7:lambda box:'seam'})
for name,key in dict(Ears='ear',Hair='glint',Chiffon='chiffon',Cuffs='cuffs',WristReturn='cuffs',
        Lace='lace',Ruby='ruby',ShortSkirt='skirt',Ruffles='ruffles',Train='train',Lining='lining').items():
    mapmat(S.objects['NX_'+name].data.materials[0],key)
for part,idx,keys in [('Lids',0,['lashes','lids','brows']),('Mouth',0,['oral','oral']),('Hosiery',1,['socks','rib'])]:
    for i,k in enumerate(keys):mapmat(S.objects['NX_'+part].data.materials[i+idx],k)
for title,key in {'夜希 · 鞋舌连续细皮纹':'tongue','夜希 · 墨黑细织缎布':'bow','HD35 · 弧面蓝宝石':'sapphire',
    'HD35 · 圆线金链':'shoechain','HD35 · 磨光金口':'setting','HD35 · 金托凹槽':'setting','HD35 · 暖金包镶':'setting'}.items():
    mapmat(bpy.data.materials[title],key)
print('Controls',len(items),set(items)-set(mapping.values()),flush=True)

def source_of(s):
    return s.links[0].from_socket if s.is_linked else s.default_value
def connect(tree,src,sock):
    if isinstance(src,bpy.types.NodeSocket): tree.links.new(src,sock)
    else: sock.default_value=src

class Material:
    def __init__(self,mat):
        self.mat=mat;self.tree=mat.node_tree;self.ns=self.tree.nodes
        self.out=next(n for n in self.ns if n.type=='OUTPUT_MATERIAL' and n.is_active_output)
        self.bs=next((n for n in self.ns if n.type=='BSDF_PRINCIPLED'),None)
        self.x=max(n.location.x for n in self.ns)+340
        self.sources={}
    def named(self,name):
        return next(n for n in self.ns if n.label==name)
    def control(self,k):
        if k not in self.sources:
            title=items[k][0] if k else '灰模检查'
            n=node(self.tree,'ShaderNodeValue',title,self.x-90,1180-158*len(self.sources))
            n.name='HD39_'+(k or 'clay')
            drive(n.outputs[0],'default_value',k)
            self.sources[k]=n.outputs[0]
        return self.sources[k]
    def mix(self,a,b,w,label,x,y,typ='MIX_SHADER'):
        n=node(self.tree,{'MIX_SHADER':'ShaderNodeMixShader','COLOR':'ShaderNodeMixRGB','FLOAT':'ShaderNodeMix'}[typ],label,x,y)
        if typ=='FLOAT': n.data_type='FLOAT'
        connect(self.tree,w,n.inputs[0])
        for index,val in zip(([2,3] if typ=='FLOAT' else [1,2]),(a,b)):
            connect(self.tree,val,n.inputs[index])
        return n.outputs[0]
    def bypass(self,n,k,port=1):
        # Gate one contribution inside a stack without changing neighbouring layers.
        out=n.outputs[0];orig=[l.to_socket for l in out.links]
        m=self.mix(source_of(n.inputs[port]),out,self.control(k),n.label+'强度',
                   n.location.x+12,n.location.y-269,'COLOR')
        for s in orig:connect(self.tree,m,s)
    def scale_attr(self,name,k):
        n=self.named(name)
        out=n.outputs['Fac'];orig=[l.to_socket for l in out.links]
        mul=node(self.tree,'ShaderNodeMath',name+'强度',n.location.x+175,n.location.y-140)
        mul.operation='MULTIPLY'
        connect(self.tree,self.control(k),mul.inputs[0]);connect(self.tree,out,mul.inputs[1])
        for s in orig:connect(self.tree,mul.outputs[0],s)
    def face(self):
        # Independent skin, pore and lip weights. The original backface shader stays intact.
        self.scale_attr('HD36_Grain','pores')
        self.scale_attr('HD36_Lip','lip')
        for title in ('薄层肤色','皮下色泽','脸颊与鼻尖血色'):
            self.bypass(self.named(title),'skin')
        lip=self.named('HD36_Lip').outputs['Fac']
        remap=node(self.tree,'ShaderNodeMapRange','唇部区域',self.x-385,-450)
        remap.inputs[2].default_value=.18
        connect(self.tree,lip,remap.inputs[0])
        blend=self.mix(self.control('skin'),self.control('lip'),remap.outputs[0],'皮肤与唇部',self.x-135,-460,'FLOAT')
        for j,(name,low) in enumerate([('Roughness',.60),('Coat Weight',0.),('Subsurface Weight',0.),('Sheen Weight',0.),('Specular IOR Level',.18)]):
            s=self.bs.inputs[name]
            connect(self.tree,self.mix(low,source_of(s),blend,name,self.x+140,-j*220,'FLOAT'),s)
        self.mat['HD39_channel']='skin,pores,lip'
    def base(self,k):
        hd=self.bs
        lo=node(self.tree,'ShaderNodeBsdfPrincipled','保留底色与原有结构',self.x,-80)
        src=source_of(hd.inputs['Base Color'])
        if isinstance(src,bpy.types.NodeSocket):
            n=src.node
            if n.type=='MIX_RGB' and n.label in ['保留原染色','原有染色','原有底色','原色缝线','保留条纹与染色','染色绒丝','缎面浮线']:
                src=source_of(n.inputs[1])
            if k=='ear':src=self.ns['Image Texture'].outputs[0]
            if k=='bow' and n.type=='MIX_RGB' and not n.label:
                src=tuple(.5*(np.asarray(n.inputs[1].default_value)+np.asarray(n.inputs[2].default_value)))
        if k=='cornea':
            iris=self.mix(self.ns['Mix (Legacy)'].outputs[0],src,self.control('iris'),'保留基础眼色',self.x-415,130,'COLOR')
            src=iris
            for n in ['Base Color','Emission Color']:connect(self.tree,iris,hd.inputs[n])
        connect(self.tree,src,lo.inputs['Base Color'])
        for name in ('Alpha','Metallic','Emission Strength','Emission Color','Transmission Weight','IOR'):
            val=source_of(hd.inputs[name])
            if name=='Emission Color' and k in {'cornea','ear','lashes','lids','brows','oral'}:val=src
            connect(self.tree,val,lo.inputs[name])
        # Keep the normal map for the large folds. Bypass the extra micro-bump.
        normal=next((n for n in self.ns if n.type=='NORMAL_MAP' and n.outputs[0].is_linked),None)
        if normal:connect(self.tree,normal.outputs[0],lo.inputs['Normal'])
        r=.59
        if k in {'moon','hairchain','brooch','pendant','chain','buckle','backmoon','backchain','setting','sockring','shoechain'}: r=.34
        elif k in {'sapphire','ruby','backgem'}:r=.245
        elif k in {'leather','tongue','strap'}:r=.365
        elif k=='glint':r=.64
        elif k=='sole':r=.68
        elif k=='cornea':r=.48
        lo.inputs['Roughness'].default_value=r
        lo.inputs['Specular IOR Level'].default_value=.20
        self.mat['HD39_channel']='iris,cornea' if k=='cornea' else k
        return self.mix(lo.outputs[0],source_of(self.out.inputs[0]),self.control(k),'基础与高清',self.x+400,380)
    def finish(self,k):
        src=source_of(self.out.inputs[0])
        if k=='skin':self.face()
        elif k:src=self.base(k)
        d=node(self.tree,'ShaderNodeBsdfDiffuse','结构灰',self.x+510,-200)
        d.inputs[0].default_value=(.52,.52,.52,1.)
        d.inputs['Roughness'].default_value=.26
        mix=self.mix(src,d.outputs[0],self.control(None),'灰模检查',self.x+765,420)
        self.out.location=(self.x+1010,420)
        connect(self.tree,mix,self.out.inputs['Surface'])
        return self.sources

face=S.objects['NX_Face']
mapmat(face.data.materials[0],'skin')
mapmat(S.objects['NX_Eyes'].data.materials[0],'cornea')
handled=set()
for mat in {s.material for o in S.objects if o.type in ['MESH','CURVES','CURVE'] and not o.hide_render
            and any(not c.hide_render for c in o.users_collection) for s in o.material_slots if s.material and s.material.node_tree}:
    if mat in (face.data.materials[1],) or any(n.type=='EMISSION' for n in mat.node_tree.nodes):continue
    handled.update(Material(mat).finish(mapping.get(mat)))

# The ink shell is separate geometry and must never become a second, solid skin.
me=face.data;me.calc_loop_triangles()
tri=take(me.loop_triangles,'vertices',3);slots=take(me.loop_triangles,'material_index')
shell=np.unique(tri[slots==1])
assert not np.intersect1d(shell,np.unique(tri[slots==0])).size
vg=face.vertex_groups.new(name='HD39 · 仅描边')
vg.add(shell.tolist(),1.,'REPLACE')
mask=face.modifiers.new('灰模隐藏描边','MASK');mask.vertex_group=vg.name;mask.invert_vertex_group=True
for key in ['show_render','show_viewport']:drive(mask,key)
for obj in S.objects:
    if not obj.get('fiber_surface'):continue
    k='strands' if obj['fiber_surface']=='NX_Hair' else 'fuzz'
    handled.add(k)
    obj['HD39_channel']=k
    # Scale physical radius after the deformation modifier, zero returns an empty component.
    gn=bpy.data.node_groups.new('HD39 · '+items[k][0],'GeometryNodeTree')
    for io in ['INPUT','OUTPUT']:gn.interface.new_socket(name='毛发',socket_type='NodeSocketGeometry',in_out=io)
    ii=node(gn,'NodeGroupInput','原曲线',-805,180)
    oo=node(gn,'NodeGroupOutput','显示',480,190)
    rad=node(gn,'GeometryNodeInputRadius','原始半径',-750,-240)
    mul=node(gn,'ShaderNodeMath','直径比例',-390,-178);mul.operation='MULTIPLY'
    gain=node(gn,'ShaderNodeValue','显示强度',-752,-435);gain.name='HD39_'+k
    drive(gain.outputs[0],'default_value',k)
    gn.links.new(gain.outputs[0],mul.inputs[1]);gn.links.new(rad.outputs[0],mul.inputs[0])
    adjust=node(gn,'GeometryNodeSetCurveRadius','保留发根与收尖',-120,10)
    gn.links.new(ii.outputs[0],adjust.inputs[0]);gn.links.new(mul.outputs[0],adjust.inputs['Radius'])
    valid=node(gn,'ShaderNodeMath','启用',-360,328);valid.operation='GREATER_THAN';valid.inputs[1].default_value=0.
    gn.links.new(gain.outputs[0],valid.inputs[0])
    switch=node(gn,'GeometryNodeSwitch','显示曲线',168,194);switch.input_type='GEOMETRY'
    gn.links.new(valid.outputs[0],switch.inputs['Switch']);gn.links.new(adjust.outputs[0],switch.inputs['True'])
    gn.links.new(switch.outputs[0],oo.inputs[0])
    obj.modifiers.new('细丝强度','NODES').node_group=gn
assert not set(items)-handled,set(items)-handled
# Open on the native modifier panel, pinned so selecting hair or clothes won't hide it.
bpy.context.view_layer.update()
for o in bpy.context.selected_objects:o.select_set(False)
control.select_set(True);bpy.context.view_layer.objects.active=control
for area in bpy.context.screen.areas:
    space=area.spaces.active
    if area.type=='PROPERTIES':
        space.context='MODIFIER'
        space.pin_id=control
        space.use_pin_id=True
    elif area.type=='VIEW_3D':
        space.overlay.show_overlays=False
        space.clip_end=1200.
        space.region_3d.view_rotation=Quaternion((.70710678,.70710678,0.,0.))
        space.region_3d.view_location=Vector((0,-2,128.7))
        space.region_3d.view_distance=95.
        space.region_3d.view_perspective='ORTHO'
        space.shading.color_type='TEXTURE'
        space.shading.use_scene_lights_render=True
        space.shading.use_scene_world_render=True
S.name='夜希 · Gold10 HD39'
S.render.filepath='//HD39-'
S.render.use_persistent_data=False
S['材质控制']='选择 00 · 高清材质控制，在修改器面板调整。按 Z 选择渲染查看。自定义默认关闭猫耳短绒。'
bpy.context.preferences.filepaths.save_version=0
dest.parent.mkdir(exist_ok=True,parents=True)
assert all(md.is_input_used(s) and md.is_input_visible(s) for row in items.values() for s in row[1:])
bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,relative_remap=False)
print('saved',dest,dest.stat().st_size)
