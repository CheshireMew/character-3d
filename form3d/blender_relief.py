"""Blender subprocess. Offsets on the evaluated mesh at the captured pose only."""
import json
from io import BytesIO
from pathlib import Path
import sys
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_bind import require, position, source_info, check_topology


def modifier(obj,layer,values):
    title = "Form3D · "+layer["id"]
    attr = obj.data.attributes.new("F3D.offset","FLOAT_VECTOR","POINT")
    attr.data.foreach_set("vector",np.ascontiguousarray(values,dtype=np.float32).ravel())
    obj.data.update()
    group = bpy.data.node_groups.new(title,"GeometryNodeTree")
    group.interface.new_socket(name="Geometry",in_out="INPUT",socket_type="NodeSocketGeometry")
    sock = group.interface.new_socket(name="强度",in_out="INPUT",socket_type="NodeSocketFloat")
    sock.min_value = 0.
    sock.max_value = max(2.,layer["strength"])
    sock.default_value = layer["strength"]
    group.interface.new_socket(name="Geometry",in_out="OUTPUT",socket_type="NodeSocketGeometry")
    def node(kind,x,y):
        n = group.nodes.new(kind)
        n.location = x,y
        return n
    src = node("NodeGroupInput",-490,190)
    target = node("NodeGroupOutput",300,190)
    att = node("GeometryNodeInputNamedAttribute",-490,-20)
    att.data_type = "FLOAT_VECTOR"
    att.inputs["Name"].default_value = attr.name
    multiply = node("ShaderNodeVectorMath",-220,-10)
    multiply.operation = "SCALE"
    put = node("GeometryNodeSetPosition",38,190)
    link = group.links.new
    link(src.outputs[0],put.inputs["Geometry"])
    link(att.outputs["Attribute"],multiply.inputs[0])
    link(src.outputs[1],multiply.inputs["Scale"])
    link(multiply.outputs[0],put.inputs["Offset"])
    link(put.outputs[0],target.inputs[0])
    mod = obj.modifiers.new(title,"NODES")
    mod.node_group = group
    mod.show_expanded = False
    mod.show_render = mod.show_viewport = layer["enabled"]
    return mod


def check(v,goal):
    err = float(np.linalg.norm(v-goal,axis=1).max())
    require(err<=.002, f"当前修改器栈无法复现顶点位置，误差 {err:.6f} mm")
    return err


def attach(payload,meta):
    require(source_info()==meta["file"],"原文件或场景已变化，请重新捕获")
    parts = []
    for i,info in enumerate(meta["objects"]):
        obj = bpy.context.scene.objects[info["object"]]
        require(obj.type=="MESH" and not (obj.library or obj.data.library or obj.override_library or obj.is_instancer),
                "目标必须是当前场景中的本地网格")
        if obj.data.users>1:
            obj.data = obj.data.copy()
        ids = payload[f"ids{i}"]
        def read():
            return position(obj,meta["frame"],meta["anchor"])
        base,matrix,mesh = read()
        check_topology(mesh,ids,payload[f"f{i}"],info["material"],np.linalg.det(matrix)<0)
        check(base[ids],payload[f"base{i}"])
        # Confirm point-domain attributes survive the existing modifier stack in source order.
        probe = obj.data.attributes.new("F3D.index","INT","POINT")
        numbers = np.arange(len(base),dtype=np.int32)
        probe.data.foreach_set("value",numbers)
        obj.data.update()
        mesh = read()[2]
        a = mesh.attributes.get(probe.name)
        require(a is not None,"上游修改器丢失了顶点属性")
        actual = np.empty_like(numbers)
        a.data.foreach_get("value",actual)
        require(np.array_equal(actual,numbers),"上游修改器重排了顶点")
        obj.data.attributes.remove(probe)
        mods = []
        for j,row in enumerate(info["layers"]):
            offset = np.zeros_like(base)
            offset[ids] = payload[f"d{i}_{j}"] @ np.linalg.inv(matrix).T
            mods.append(modifier(obj,row,offset))
        parts.append((obj,base,ids,mods,info))
    report = []
    for enabled in (False,True):
        for obj,base,ids,mods,info in parts:
            for mod,row in zip(mods,info["layers"]):
                mod.show_viewport = enabled and row["enabled"]
        bpy.context.view_layer.update()
        for i,(obj,base,ids,mods,info) in enumerate(parts):
            goal = base.copy()
            if enabled:
                goal[ids] = payload[f"final{i}"]
            actual = position(obj,meta["frame"],meta["anchor"])[0]
            err = check(actual,goal)
            if not enabled:
                report.append(dict(object=obj.name,layers=[m.name for m in mods],disabled_error_mm=err))
            else:
                report[i]["max_error_mm"] = err
    return dict(objects=report,verified=True)


def run(payload,out):
    meta = json.loads(str(payload["meta"]))
    require(not out.exists(),"输出路径已存在")
    if "glb" in meta:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=meta["glb"],import_pack_images=True,merge_vertices=True)
        names = [o.name for o in bpy.context.scene.objects if o.type=="MESH"]
        require(names,"GLB 不包含网格")
        result = dict(objects=names)
    else:
        result = attach(payload,meta)
    require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,relative_remap=True),
            "未保存到指定文件")
    return dict(path=str(out),**result)


if __name__=="__main__":
    with np.load(BytesIO(sys.stdin.buffer.read()),allow_pickle=False) as data:
        print("FORM3D",json.dumps(run(data,Path(sys.argv[sys.argv.index("--")+1])),allow_nan=False))
