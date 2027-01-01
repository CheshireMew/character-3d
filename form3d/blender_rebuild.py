"""Apply a portable surface design to the open scene. Does not save over the source."""
import sys
import json
from pathlib import Path
import bpy
import numpy as np
from mathutils.kdtree import KDTree

if __name__=="__main__":
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from form3d.rail_surface import instances, recess, span, trim, ornaments
from form3d.plates import fabricate
from form3d.shape_field import fields, check, number
from form3d.blender_shape import save_copy, render, apply, plan


def rgb(color):
    check(isinstance(color,str) and len(color)==7 and color.startswith('#'),"颜色应为 #RRGGBB")
    c=np.array(list(bytes.fromhex(color[1:])))/255.
    return np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4)


def finish(name,d):
    fields(d,"color shadow opacity grazing_opacity tint tint_shadow roughness metal glow")
    mat=bpy.data.materials.new(name)
    mat.use_nodes=True
    tree=mat.node_tree
    nodes=tree.nodes
    shader=next(n for n in nodes if n.type=="BSDF_PRINCIPLED")
    output=next(n for n in nodes if n.type=="OUTPUT_MATERIAL")
    mat.diffuse_color=(*rgb(d['color']),1)
    shader.inputs["Base Color"].default_value=mat.diffuse_color
    if "shadow" in d:
        attr=nodes.new("ShaderNodeVertexColor")
        attr.layer_name="Form3D.Tone"
        attr.location=(-450,230)
        tree.links.new(attr.outputs[0],shader.inputs['Base Color'])
    for label,key,default in [('Metallic','metal',0),('Roughness','roughness',.5)]:
        val=number(d.get(key,default))
        check(0<=val<=1,key+" 应在 0 和 1 之间")
        shader.inputs[label].default_value=val
    if "glow" in d:
        shader.inputs["Emission Color"].default_value=mat.diffuse_color
        if "shadow" in d:
            tree.links.new(attr.outputs[0],shader.inputs["Emission Color"])
        shader.inputs["Emission Strength"].default_value=number(d["glow"])
    opacity=number(d.get("opacity",1))
    grazing=number(d.get("grazing_opacity",opacity))
    check(0<grazing<=1,"斜视不透明度应在 0 和 1 之间")
    check(0<opacity<=1,"opacity 应在 0 和 1 之间")
    if min(opacity,grazing)<1:
        clear=nodes.new('ShaderNodeBsdfTransparent')
        clear.inputs[0].default_value=(*rgb(d.get("tint","#ffffff")),1)
        if "tint_shadow" in d:
            tint=nodes.new("ShaderNodeVertexColor")
            tint.layer_name="Form3D.Transmission"
            tint.location=(-450,-450)
            tree.links.new(tint.outputs[0],clear.inputs[0])
        clear.location=(0,-470)
        mix=nodes.new('ShaderNodeMixShader')
        mix.inputs[0].default_value=opacity
        if grazing!=opacity:
            geo=nodes.new('ShaderNodeNewGeometry')
            dot=nodes.new('ShaderNodeVectorMath')
            dot.operation='DOT_PRODUCT'
            tree.links.new(geo.outputs['Normal'],dot.inputs[0])
            tree.links.new(geo.outputs['Incoming'],dot.inputs[1])
            angle=nodes.new('ShaderNodeMath')
            angle.operation='ABSOLUTE'
            tree.links.new(dot.outputs['Value'],angle.inputs[0])
            fade=nodes.new('ShaderNodeMapRange')
            fade.inputs['To Min'].default_value=grazing
            fade.inputs['To Max'].default_value=opacity
            tree.links.new(angle.outputs[0],fade.inputs[0])
            tree.links.new(fade.outputs[0],mix.inputs[0])
            for i,node in enumerate((geo,dot,angle,fade)):
                node.location=(-780+i*205,-780)
        mix.location=(300,30)
        output.location=(560,40)
        tree.links.new(clear.outputs[0],mix.inputs[1])
        tree.links.new(shader.outputs[0],mix.inputs[2])
        tree.links.new(mix.outputs[0],output.inputs['Surface'])
    return mat


def world_mesh(obj,scale):
    m=obj.data
    v=np.empty((len(m.vertices),3),'f')
    m.vertices.foreach_get("co",v.ravel())
    matrix=np.array(obj.matrix_world)*scale
    e=np.empty((len(m.edges),2),'i')
    m.edges.foreach_get("vertices",e.ravel())
    return v@matrix[:3,:3].T+matrix[:3,3],e


def transfer(obj,donor,coords,world,cache):
    # Interpolate the original skin locally. Never bind both sides to the same donor by reflection.
    armatures=[mod for mod in donor.modifiers if mod.type=='ARMATURE' and mod.object]
    if not armatures:
        return
    if donor.name not in cache:
        idx=KDTree(len(world))
        for i,co in enumerate(world):
            idx.insert(co,i)
        idx.balance()
        cache[donor.name]=idx
    idx=cache[donor.name]
    names={g.index:g.name for g in donor.vertex_groups}
    groups={}
    vertices=donor.data.vertices
    for i,v in enumerate(coords):
        weights={}
        for _,j,dist in idx.find_n(v,4):
            for g in vertices[j].groups:
                weights[g.group]=weights.get(g.group,0)+g.weight/max(dist**2,.001)
        total=sum(weights.values())
        check(total>0,"缺少供体权重 "+donor.name)
        for key,w in weights.items():
            if w/total<1.e-6:
                continue
            if key not in groups:
                groups[key]=obj.vertex_groups.new(name=names[key])
            groups[key].add([i],w/total,'REPLACE')
    for a in armatures:
        mod=obj.modifiers.new(a.name,'ARMATURE')
        mod.object=a.object
        mod.use_deform_preserve_volume=a.use_deform_preserve_volume
        mod.vertex_group=a.vertex_group
        mod.invert_vertex_group=a.invert_vertex_group


def build(scene,d):
    fields(d,"drawings materials pieces hide recess edits checks")
    scale=scene.unit_settings.scale_length*1000
    drawings=d.get('drawings',{})
    sources={}
    old={}
    def read(name):
        if name not in old:
            obj=scene.objects.get(name)
            check(obj and obj.type=='MESH',"缺少网格 "+name)
            sources[name]=obj
            old[name]=world_mesh(obj,scale)
        return old[name]
    for name in d.get('hide',[]):
        read(name)
    pending=[]
    panel_groups={}
    names=set()
    for piece in d["pieces"]:
        check(piece["material"] in d["materials"],"材质不存在")
        for name,src,v,f,t in instances(piece,drawings):
            check(name and name not in names and len(name.encode())<=63 and name not in bpy.data.objects,
                  "网格名重复或无效 "+name)
            names.add(name)
            read(src)
            flip=name!=piece["name"]
            if piece.get("plate"):
                # Form both sides from the same surface coordinates. Reflection
                # reverses the normal, including explicitly specified axes.
                if flip:
                    v=v.copy()
                    v[:,0]=2*piece["mirror_x_mm"]-v[:,0]
                for suffix,style,points,quads,tone in fabricate(piece,v,f,t):
                    label=name+suffix
                    check(not suffix or (label not in names and label not in bpy.data.objects and
                          len(label.encode())<=63),"分片网格名重复或过长")
                    names.add(label)
                    panel_groups.setdefault(name,[]).append(label)
                    if flip:
                        points[:,0]=2*piece["mirror_x_mm"]-points[:,0]
                        quads=quads[:,::-1]
                    pending.append((style,label,src,points,quads,tone))
                continue
            pending.append((piece,name,src,v,f,t))
            for suffix,material,points,quads in ornaments(piece,v,f[:,::-1] if flip else f,flip):
                label=name+suffix
                check(label not in names and label not in bpy.data.objects and len(label.encode())<=63,
                      "饰钉名称重复或无效")
                names.add(label)
                pending.append((dict(material=material),label,src,points,quads,np.ones(len(points))))
            for index,spec in enumerate(piece.get("tracks",[])):
                label=name+".edge"+str(index+1)
                check(label not in names and label not in bpy.data.objects and len(label.encode())<=63,
                      "饰线名称重复或无效")
                names.add(label)
                params=dict(piece,reverse=bool(piece.get("reverse"))!=flip)
                path,quads=trim(params,v,spec)
                pending.append((dict(material=spec["material"]),label,src,path,quads,np.ones(len(path))))
    check(pending,"未指定新曲面")
    changes={}
    for rule in d.get('recess',[]):
        for name in rule['parts']:
            v,_=read(name)
            obj=sources[name]
            check(obj.data.users==1 and not obj.data.shape_keys,"压低底层需要独立、无形态键的网格 "+name)
            changes[name]=recess(changes.get(name,v),rule)
    edits=plan(scene,d["edits"]) if d.get("edits") else {}
    check(not (edits.keys() & changes.keys()),"同一部件请只选一种底层整形方式")
    for name,v in changes.items():
        base=old[name][0]
        obj=sources[name]
        m=np.array(obj.matrix_world)[:3,:3]*scale
        pts=np.empty((len(base),3),'f')
        obj.data.vertices.foreach_get('co',pts.ravel())
        pts+=(v-base)@np.linalg.inv(m.T)
        edits[name]=(None,pts,None,None)
    painted={p["material"] for p,*_ in pending if p.get("bands")}
    materials={name:finish("Form3D."+name,{"shadow":row["color"],**row} if name in painted else row)
               for name,row in d['materials'].items()}
    cache={}
    made={}
    for piece,name,src,v,f,t in pending:
        donor=sources[src]
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata((v/scale).tolist(),[],f.tolist())
        mesh.update()
        obj=bpy.data.objects.new(name,mesh)
        scene.collection.objects.link(obj)
        if donor.parent:
            obj.parent=donor.parent
            obj.matrix_parent_inverse=donor.parent.matrix_world.inverted()
        material=piece['material']
        mesh.materials.append(materials[material])
        colors=d['materials'][material]
        a=rgb(colors['color'])
        b=rgb(colors.get('shadow',colors['color']))
        rgba=np.ones((len(t),4),'f')
        rgba[:,:3]=b+(a-b)*t[:,None]
        for finish_id,mix in piece.get("bands",[]):
            target=rgb(d["materials"][finish_id]["color"])
            rgba[:len(mix),:3]+=(target-rgba[:len(mix),:3])*mix
        layer=mesh.color_attributes.new(name="Form3D.Tone",type='FLOAT_COLOR',domain='POINT')
        layer.data.foreach_set("color",rgba.ravel())
        if "tint_shadow" in colors:
            a=rgb(colors.get("tint","#ffffff"))
            b=rgb(colors["tint_shadow"])
            rgba[:,:3]=b+(a-b)*t[:,None]
            layer=mesh.color_attributes.new(name="Form3D.Transmission",type='FLOAT_COLOR',domain='POINT')
            layer.data.foreach_set("color",rgba.ravel())
        if piece.get("smooth",True):
            mesh.polygons.foreach_set("use_smooth",np.ones(len(f),bool))
        if "front" in piece:
            n=piece["front"]
            sides=np.arange(len(f))>=2*n
            mesh.polygons.foreach_set("use_smooth",~sides if piece["smooth"] else np.zeros(len(f),bool))
            if piece["edge"]:
                mesh.materials.append(materials[piece["edge"]])
                mesh.polygons.foreach_set("material_index",(np.arange(len(f))>=n).astype('i'))
        transfer(obj,donor,v,old[src][0],cache)
        thick=number(piece.get("thickness_mm",0))
        bevel=number(piece.get("bevel_mm",0))
        check(thick>=0 and bevel>=0,"厚度与倒角不能为负")
        if thick:
            m=obj.modifiers.new("Thickness",'SOLIDIFY')
            m.thickness=thick/scale
            m.offset=-1
            if piece.get("edge"):
                mesh.materials.append(materials[piece['edge']])
                m.material_offset_rim=1
        if bevel:
            m=obj.modifiers.new("Bevel",'BEVEL')
            m.width=bevel/scale
            m.segments=3
            m.limit_method='ANGLE'
            m.angle_limit=.34
            m.harden_normals=not piece.get('smooth',True)
        made[name]=dict(vertices=len(v),quads=len(f),donor=src)
    bpy.context.view_layer.update()
    measures=[]
    for c in d.get("checks",[]):
        fields(c,"drawing y_px span_px before after side window_mm")
        before=span([read(n) for n in c['before']],c,drawings)
        after=span([world_mesh(scene.objects[n],scale) for host in c["after"]
                    for n in panel_groups.get(host,[host])],c,drawings)
        measures.append(dict(y_px=c['y_px'],target=c['span_px'],before=before,after=after))
    if edits:
        apply(scene,edits,"Form3D.Backing")
    for name in d.get('hide',[]):
        sources[name].hide_render=True
        sources[name].hide_set(True)
    bpy.context.view_layer.update()
    return dict(pieces=made,checks=measures,hidden=d.get('hide',[]),backing=list(changes))


def main(q):
    scene=bpy.context.scene
    if "frame" in q:
        scene.frame_set(q["frame"])
    def images(stage):
        return render(scene,q.get("shots",[]),stage,q.get("samples",12),q.get("device","SCENE"))
    if q.get("out") and any("before" in s for s in q.get("shots",[])):
        # Do not serialize the review camera or output paths into a user's scene.
        review=scene.copy()
        before=render(review,q["shots"],"before",q.get("samples",12),q.get("device","SCENE"))
        camera=review.camera
        bpy.data.scenes.remove(review)
        bpy.data.objects.remove(camera,do_unlink=True)
    else:
        before=images('before')
    result=build(scene,q["design"])
    if q.get("out"):
        save_copy(q["out"])
    return dict(result,before=before,after=images('after'),out=q.get("out"))


if __name__=="__main__":
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    if args:
        job=json.loads(Path(args[0]).read_text(encoding="utf-8-sig"))
        check(Path(job["source"]).resolve()==Path(bpy.data.filepath).resolve(),"请载入参数指定的原工程")
        reply=build(bpy.context.scene,job["design"])
    else:
        reply=main(json.load(sys.stdin))
    print("FORM3D "+json.dumps(reply,allow_nan=False))
