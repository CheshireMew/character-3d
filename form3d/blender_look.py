"""Blender background adapter for reversible material, shading and lighting studies."""
import json
import sys
from pathlib import Path

import bpy


def require(ok,message):
    if not ok:
        raise ValueError(message)


def plug(tree,value,socket):
    if isinstance(value,bpy.types.NodeSocket):
        tree.links.new(value,socket)
    else:
        socket.default_value=value


def setting(node,key,value):
    sock = node.inputs.get(key) if isinstance(key,str) else node.inputs[key]
    require(sock and sock.enabled and not sock.is_linked, f"输入不存在或已连接 {node.name} / {key}")
    sock.default_value=value


def material_pass(material,cfg):
    """Insert colour transforms upstream of Principled and Emission; retain original links."""
    tree = material.node_tree
    require(tree is not None,"材质缺少节点")
    original=list(tree.nodes)
    for edit in cfg.get("inputs",[]):
        matches=[n for n in original if n.name==edit["node"] or n.label==edit["node"]]
        require(len(matches)==1,f"请指定唯一节点 {edit['node']}")
        setting(matches[0],edit["socket"],edit["value"])
    if not cfg.keys()-{"inputs","label"}:
        return
    types={n.type for n in original}
    if "roughness" in cfg:
        require("BSDF_PRINCIPLED" in types,"修改粗糙度需要顶层 Principled BSDF")
    if "normal" in cfg and not types.intersection({"BSDF_PRINCIPLED","BSDF_DIFFUSE"}):
        require("shade" in cfg or ("outline" in cfg and "attribute" not in cfg["outline"]),
                "当前表面没有可用的法线输入")
    frame=tree.nodes.new("NodeFrame")
    frame.label=cfg.get("label","Form3D · 表面")
    frame.use_custom_color=True
    frame.color=(.155,.22,.34)
    def add(typ,title,x,y):
        n=tree.nodes.new("ShaderNode"+typ)
        n.parent=frame
        n.location=(x,y)
        n.label=title
        return n
    def attr(key,x,y,port="Fac"):
        n=add("Attribute",key,x,y)
        n.attribute_name=key
        return n.outputs[port]
    def maths(operation,a,b,x,y,title):
        n=add("Math",title,x,y)
        n.operation=operation
        plug(tree,a,n.inputs[0])
        plug(tree,b,n.inputs[1])
        return n.outputs[0]
    def vector(operation,a,b,x,y,title):
        n=add("VectorMath",title,x,y)
        n.operation=operation
        plug(tree,a,n.inputs[0])
        if b is not None:
            plug(tree,b,n.inputs[1])
        return n.outputs[1 if operation=="DOT_PRODUCT" else 0]
    def maprange(value,a,b,lo,hi,x,y,title):
        n=add("MapRange",title,x,y)
        n.clamp=True
        n.interpolation_type='SMOOTHSTEP'
        for i,f in enumerate([value,a,b,lo,hi]):
            plug(tree,f,n.inputs[i])
        return n.outputs[0]
    def mix(src,c,f,x,y,title,kind="MULTIPLY"):
        n=add("MixRGB",title,x,y)
        n.blend_type=kind
        for i,v in enumerate([f,src,c]):
            plug(tree,v,n.inputs[i])
        return n.outputs[0]
    geo=add("NewGeometry","曲面",-1450,-40)
    normal=geo.outputs["Normal"]
    if "normal" in cfg:
        opt=cfg["normal"]
        direction=opt["direction"]
        m=sum(t*t for t in direction)**.5
        corrected=mix(normal,(*[v/m for v in direction],1.),opt["strength"],-1230,0,"法线偏向","MIX")
        normal=vector("NORMALIZE",corrected,None,-1020,0,"着色法线")
    effects=[]
    if "tint" in cfg:
        effects.append(((*cfg["tint"],1.),1.,"底色"))
    if "flow" in cfg:
        f=cfg["flow"]
        if "attribute" in f:
            uv=attr(f["attribute"],-1440,-420,"Vector")
        else:
            uv=add("TexCoord","局部坐标",-1440,-420).outputs["UV"]
        v=vector("MULTIPLY",uv,(f["across"],f["along"],1.),-1180,-420,"横向频率及纵向变化")
        n=add("TexNoise","顺向纹理",-950,-420)
        plug(tree,v,n.inputs["Vector"])
        n.inputs["Scale"].default_value=1.
        n.inputs["Detail"].default_value=1.3
        n.inputs["Roughness"].default_value=.48
        level=maprange(n.outputs["Fac"],.27,.73,1-f["depth"],1+f["depth"],-715,-420,"纤维反差")
        effects.append((level,1.,"顺向细纹"))
    if "shade" in cfg:
        cfgs=cfg["shade"]
        d=cfgs["direction"]
        m=sum(t*t for t in d)**.5
        angle=vector("DOT_PRODUCT",normal,tuple(t/m for t in d),-745,245,"分区受光")
        level=maprange(angle,*cfgs["range"],*cfgs["gain"],-530,245,"亮暗过渡")
        effects.append((level,1.,"局部光照"))
    if "shadow" in cfg:
        sh=cfg["shadow"]
        a=attr(sh["attribute"],-704,-775)
        f=maths("MULTIPLY",a,sh["strength"],-485,-775,"投影强度")
        effects.append(((*sh["color"],1.),f,"接触阴影"))
    if "outline" in cfg:
        opt=cfg["outline"]
        if "attribute" in opt:
            dist=attr(opt["attribute"],-995,-1160)
        else:
            angle=vector("DOT_PRODUCT",normal,geo.outputs["Incoming"],-1230,-1115,"视线夹角")
            dist=maths("ABSOLUTE",angle,0.,-995,-1115,"轮廓")
        f=maprange(dist,0.,opt["width"],opt["strength"],0.,-735,-1115,"边缘衰减")
        if "weight" in opt:
            f=maths("MULTIPLY",f,attr(opt["weight"],-745,-1420),-510,-1115,"分区权重")
        effects.append(((*opt["color"],1.),f,"轮廓色"))
    paths={}
    for n in original:
        if n.type not in ("BSDF_PRINCIPLED","EMISSION","BSDF_DIFFUSE"):
            continue
        port=n.inputs[0]
        if n.type!="EMISSION" and "normal" in cfg:
            require(not n.inputs["Normal"].is_linked,"材质法线已有连接，请先在原着色器内处理")
            plug(tree,normal,n.inputs["Normal"])
        if n.type=="BSDF_PRINCIPLED" and "roughness" in cfg:
            setting(n,"Roughness",cfg["roughness"])
        if not effects:
            continue
        src=port.links[0].from_socket if port.is_linked else tuple(port.default_value)
        if src not in paths:
            value=src
            for j,(color,mask,title) in enumerate(effects):
                value=mix(value,color,mask,-240+215*j,160-320*len(paths),title)
            paths[src]=value
        plug(tree,paths[src],port)
    require(paths or not effects,"材质顶层未找到可编辑的表面节点")
    frame.location=(min(n.location.x for n in original)-190,
                    min(n.location.y for n in original)-610)


def surface_inputs(material, spec):
    names={spec[k][p] for k in ("flow","outline","shadow") for p in ("attribute","weight")
           if p in spec.get(k,{})}
    uv="flow" in spec and "attribute" not in spec["flow"]
    if not (names or uv):
        return
    graph=bpy.context.evaluated_depsgraph_get()
    meshes=[o for o in bpy.context.scene.objects if o.type=="MESH" and not o.hide_render
            and any(slot.material==material for slot in o.material_slots)]
    require(meshes,f"{material.name} 未用于可渲染的网格")
    for o in meshes:
        data=o.evaluated_get(graph).data
        missing=names-set(data.attributes.keys())
        require(not missing,f"{o.name} 缺少属性 {sorted(missing)}")
        require(not uv or any(layer.active_render for layer in data.uv_layers),
                f"{o.name} 缺少渲染 UV，请指定 flow.attribute")


def apply_look(q):
    edits={}
    for name,spec in q.get("materials",{}).items():
        mat=bpy.data.materials.get(name)
        require(mat and not mat.library,f"未找到本地材质 {name}")
        if "objects" in spec:
            slots=[]
            for target in spec["objects"]:
                obj=bpy.context.scene.objects.get(target)
                require(obj and not obj.library and obj.type=="MESH",f"找不到本地网格 {target}")
                matching=[s for s in obj.material_slots if s.material==mat]
                require(matching,f"{target} 没有使用 {name}")
                slots.extend(matching)
            # Data-linked slots may be shared even by two distinct objects.
            mat=mat.copy()
            for slot in slots:
                slot.link="OBJECT"
                slot.material=mat
            edits[name]=dict(material=mat.name,objects=spec["objects"],slots=len(slots))
            spec={k:v for k,v in spec.items() if k!="objects"}
        surface_inputs(mat,spec)
        material_pass(mat,spec)
    for name,lights in q.get("lights",{}).items():
        obj=bpy.context.scene.objects.get(name)
        require(obj and obj.type=="LIGHT" and not obj.library and not obj.data.library,f"找不到本地灯 {name}")
        if obj.data.users>1:
            obj.data=obj.data.copy()
        for key,v in lights.items():
            if key=="size":
                require(obj.data.type=="AREA","只有面光源可调 size")
            setattr(obj.data,key,v)
    bpy.context.view_layer.update()
    return edits


def inventory():
    sc=bpy.context.scene
    return dict(lights={o.name:dict(type=o.data.type,energy=o.data.energy,color=list(o.data.color))
                        for o in sc.objects if o.type=="LIGHT"},
                materials={m.name:dict(objects=[o.name for o in sc.objects if o.type=="MESH" and
                                                any(slot.material==m for slot in o.material_slots)],
                                       controls=[n.label or n.name for n in m.node_tree.nodes if n.label or n.type=="BSDF_PRINCIPLED"])
                           for m in bpy.data.materials if m.node_tree and m.users})


if __name__=="__main__":
    q=json.load(sys.stdin.buffer)
    if q["op"]=="look_inspect":
        answer=inventory()
    else:
        out=Path(sys.argv[sys.argv.index("--")+1])
        require(not out.exists(),"请使用新文件名")
        scoped=apply_look(q)
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,relative_remap=True),
                "无法保存新版本")
        answer=dict(path=str(out),lights=list(q.get("lights",{})),materials=list(q.get("materials",{})),scoped=scoped)
    print("FORM3D",json.dumps(answer,allow_nan=False))
