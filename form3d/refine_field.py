"""Local edits on authored meshes. Pure NumPy, also usable in Blender."""
import numpy as np
from .shape_field import check, fields, number, vector, smooth

OPS = dict(
    deform="handles [detail_steps feather_steps feather_mm]",
    profile="sections [axis right radius_mm fade_mm ribs]",
    slide="pairs factor",
    extrude="delta_mm [element]",
    roll="radius_mm [angle_deg segments]",
    cut="point_mm normal",
    bridge="[twist]",
    bevel="width_mm [segments profile]",
    rewire="[mode]",
    subdivide="[cuts]",
    assign="slot",
    shade="slots [node] socket [multiply add]",
    sheer="slots [node] color [edge_color absorption]",
)
SCHEMA = dict(
    source="原始 .blend。每次从源文件重放。可给 frame, layers, inspect, shots, samples, device, out（新 .blend）。",
    layers="按顺序给 {id,op,part 或 parts,[enabled,select,protect,mirror_x_mm],操作参数}。"
           "拓扑操作先于形变，要求独立且没有形态键的网格。deform、slide 逐层生成相对形态键。"
           "坐标是世界毫米，当前混合形态、骨骼变形前。mirror_x_mm 把负侧折到正侧计算形变和选框。",
    operations=OPS,
    profile="同 profile_sculpt 的截面与棱线，支持选区、保护区与逐层形态键。",
    select="可组合 box_mm:[下角,上角], vertices, edges, faces, rims（每条开放边界的一个顶点 ID）, islands（各连通片任一顶点 ID）, near_mm（靠近这些坐标的连通片）, "
           "materials（槽号）, group（顶点组）, features:[boundary,seam,sharp,material,crease], angle_deg。"
           "各字段取交集，各数组内取并集。protect 再排除相同格式的选区。拓扑操作必须显式 select。",
    handles="每项给 at_mm, radius_mm（正数或三轴）, 可给 delta_mm, scale（三轴）, rotate_deg（XYZ）, "
            "axes（局部 X 和 Y 方向）, flat（满强度半径倍数）。高斯作用范围在 4 倍处结束。"
            "detail_steps 控制分离细节的次数，0 用于刚性嵌件。feather_mm 按与锁定点的距离缓入，未提供时用 feather_steps 拓扑步数。可给 strength、limit_mm。",
    topology="slide.pairs 为 [起点ID,邻点ID] 列表。extrude.element 默认 faces，也可用 edges。roll 沿开口边卷边，angle_deg 的符号控制方向。"
             "cut 用平面切分选区。bridge 选两条边环。bevel.width_mm 世界毫米。rewire.mode 为 flip、beautify 或 quads。",
    shade="assign 把选中面改用已有材质槽 slot。shade 指定 slots，默认所有主着色器，或按 node 名称指定。socket 为输入名，multiply 和 add 是线性 RGB 或标量，保留原贴图。指定 select 后仅更改选区内完整面，其他面仍用原材质。",
    inspect="数组，每项 {part,[select,limit,picks]}，返回选中的点边面编号、边界和坐标。"
            "picks 每项含 center_mm,width_mm,size,[yaw_deg,elevation_deg],pixels:[[x,y],...]，在目标网格拾取。",
    sheer="用线性透射色 color [r,g,b] 保留原有透明度贴图。可给主着色器名称 node 和斜视透射色 edge_color。",
    absorption="可在 sheer 中给 {color,strokes}。每个笔触用 at_mm、radius_mm，可给 axes、strength，累加后限制在 0 到 1 之间。写入网格属性，控制局部透光颜色的乘数。",
    shots="各项给 center_mm,width_mm,size,[yaw_deg,elevation_deg], before 或 after 新 PNG 路径。MCP 的 inline=true 直接返回图像。"
          "与拾取共用相机，像素从左上开始。",
)


def validate(q):
    ids = set()
    layers = q.get("layers", [])
    look = q.get("inspect", [])
    check(isinstance(layers, list) and isinstance(look, list) and (layers or look or q.get("shots")),
          "需要 layers、inspect 或 shots")
    for layer in layers:
        check(isinstance(layer, dict) and layer.get("op") in OPS, "未知的精修操作")
        op = layer["op"]
        fields(layer, "id op part parts enabled " +
               "select protect mirror_x_mm " +
               ("strength limit_mm " if op in ("slide","deform","profile") else "") +
               OPS[op].replace("[","").replace("]",""))
        name = layer["id"]
        check(isinstance(name,str) and name.strip() and len(name.encode()) <= 54 and name not in ids,
              "图层 id 为空、过长或重复")
        ids.add(name)
        parts = layer.get("parts", [layer.get("part")])
        check(("part" in layer) != ("parts" in layer) and isinstance(parts,list) and parts
              and all(isinstance(p,str) and p for p in parts) and len(set(parts)) == len(parts),
              "指定 part 或不重复的 parts")
        check(type(layer.get("enabled",True)) is bool, "enabled 需要布尔值")
        if op not in ("deform","shade","sheer","slide","profile"):
            check(layer.get("select"), "拓扑操作需要显式选区")
        if op == "deform":
            check(isinstance(layer["handles"],list) and layer["handles"], "需要形变控制点")
            for h in layer["handles"]:
                handle(h)
    for row in look:
        fields(row, "part select limit picks")
        check(type(row.get("limit",12)) is int and 0 <= row.get("limit",12) <= 256, "limit 应在 0 到 256 之间")


def handle(h):
    fields(h, "at_mm radius_mm delta_mm scale rotate_deg axes flat")
    radius = h["radius_mm"]
    radius = vector(radius if isinstance(radius,list) else [radius]*3)
    check(np.min(radius)>0, "作用半径必须为正")
    axes = np.eye(3)
    if "axes" in h:
        u,v = map(vector,h["axes"])
        w = np.cross(u,v)
        check(np.linalg.norm(w)>1e-10,"需要两个独立方向")
        u, w = u/np.linalg.norm(u), w/np.linalg.norm(w)
        axes = np.array([u,np.cross(w,u),w])
    scale = vector(h.get("scale",[1]*3))
    check(np.min(scale)>0, "缩放必须为正")
    rotation = np.eye(3)
    for i,a in enumerate(np.radians(vector(h.get("rotate_deg",[0]*3)))):
        mat = np.eye(3)
        j,k = (i+1)%3,(i+2)%3
        mat[j,j] = mat[k,k] = np.cos(a)
        mat[k,j], mat[j,k] = np.sin(a), -np.sin(a)
        rotation = mat @ rotation
    affine = axes.T @ (rotation * scale - np.eye(3)) @ axes
    flat = number(h.get("flat",0))
    check(flat>=0,"满强度半径不能为负")
    return vector(h["at_mm"]), axes.T/radius, flat, affine, vector(h.get("delta_mm",[0]*3))


def field(x, controls, gain, rotate=False):
    delta = np.zeros_like(x)
    jacobian = np.zeros((len(x),3,3)) if rotate else None
    for origin, metric, flat, affine, shift in controls:
        r = x-origin
        d = r @ metric
        length = np.linalg.norm(d,axis=1)
        ids = np.flatnonzero(length < flat+4)
        if not len(ids):
            continue
        t = np.maximum(length[ids]-flat,0)
        taper = np.clip(4-t,0,1)
        g = gain*np.exp(-.5*t*t)
        weight = g*smooth(taper)
        motion = r[ids] @ affine.T + shift
        delta[ids] += weight[:,None]*motion
        if rotate:
            slope = -t*weight - 6*g*taper*(1-taper)
            grad = (d[ids] @ metric.T)*(slope/np.maximum(length[ids],1e-12))[:,None]
            jacobian[ids] += (weight[:,None,None]*affine + motion[:,:,None]*grad[:,None,:])
    return delta, jacobian


def brush_mask(v,layer):
    """Absorption is sampled once on the cloth and travels with its vertices."""
    paint = layer["absorption"]
    fields(paint,"strokes color")
    x = v.copy()
    if "mirror_x_mm" in layer:
        plane = number(layer["mirror_x_mm"])
        x[:,0] = plane+np.abs(x[:,0]-plane)
    result = np.zeros(len(x))
    for stroke in paint["strokes"]:
        fields(stroke,"at_mm radius_mm axes strength")
        origin,metric,*_ = handle({k:v for k,v in stroke.items() if k!="strength"})
        d = (x-origin)@metric
        result += number(stroke.get("strength",1))*np.exp(-.5*np.sum(d*d,axis=1))
    return np.clip(result,0,1).astype("f")


def diffuse(values, edges, steps, fixed):
    a,b = edges.T
    counts = np.bincount(edges.ravel(),minlength=len(values))
    active = (~fixed) & (counts>0)
    out = values.copy()
    for _ in range(steps):
        for col in out.T:
            v = np.bincount(a,col[b],len(col)) + np.bincount(b,col[a],len(col))
            col[active] = .5*(col[active] + v[active]/counts[active])
    return out


def deform(v, edges, mask, layer, fade=None):
    steps, feather = layer.get("detail_steps",6), layer.get("feather_steps",6)
    check(all(type(i) is int and 0<=i<=100 for i in (steps,feather)), "平滑步数为 0 至 100")
    # Smooth only the auxiliary surface. Transport the original residuals by
    # the local polar rotation, without applying the handle's scale to them.
    low = diffuse(v,edges,steps,~mask) if steps else v
    plane = number(layer["mirror_x_mm"]) if "mirror_x_mm" in layer else None
    ids = np.flatnonzero(mask)
    x = low[ids]
    detail = v[ids]-x
    if plane is not None:
        side = v[ids,0]<plane
        x[side,0] = 2*plane-x[side,0]
        detail[side,0] *= -1
    controls = [handle(h) for h in layer["handles"]]
    delta,jac = field(x,controls,number(layer.get("strength",1)),steps>0)
    if steps:
        active = np.flatnonzero(np.any(jac,axis=(1,2)))
        u,_,vh = np.linalg.svd(jac[active]+np.eye(3))
        rot = u@vh
        check(np.all(np.linalg.det(rot)>0), "控制点使局部坐标翻转，请减小强度或增大半径")
        delta[active] += np.einsum("nij,nj->ni",rot-np.eye(3),detail[active])
    if plane is not None:
        delta[side,0] *= -1
    if fade is not None:
        delta *= smooth(fade[ids,None])
    elif feather and not mask.all():
        delta *= diffuse(mask[:,None].astype(float),edges,feather,~mask)[ids]
    result = np.zeros_like(v)
    result[ids] = delta
    return result


def stabilize(v,tri,delta,mask):
    # A long narrow triangle can invert under a subpixel correction at a
    # single vertex. Project it back onto a positive signed area constraint.
    # Reject larger folds in guard instead of distorting the silhouette.
    selected = tri[np.any(delta[tri]!=0,axis=(1,2))]
    a,b,c = v[selected].transpose(1,0,2)
    n = np.cross(b-a,c-a)
    area = np.linalg.norm(n,axis=1)
    n /= np.maximum(area,1e-15)[:,None]
    original = delta.copy()
    corrected = set()
    for _ in range(16):
        a,b,c = (v+delta)[selected].transpose(1,0,2)
        gap = .3*area - np.sum(n*np.cross(b-a,c-a),axis=1)
        ids = np.flatnonzero((gap>.03*area)&(area>1e-7))
        if not len(ids):
            break
        faces = selected[ids]
        corrected.update(ids)
        opposite = np.stack([(c-b)[ids],(a-c)[ids],(b-a)[ids]],axis=1)
        grad = np.cross(n[ids,None],opposite)*mask[faces,None]
        step = gap[ids]/np.maximum(np.sum(grad**2,axis=(1,2)),1e-15)
        unique,index,counts = np.unique(faces.ravel(),return_inverse=True,return_counts=True)
        adjust = np.zeros((len(unique),3))
        np.add.at(adjust,index,(grad*step[:,None,None]).reshape(-1,3))
        delta[unique] += adjust/counts[:,None]
        check(np.max(np.linalg.norm(delta[unique]-original[unique],axis=1))<.035,
              "局部出现明显翻折，请加宽选区渐变或减小形变")
    return len(corrected)


def guard(v, tri, delta, limit):
    length = np.linalg.norm(delta,axis=1)
    peak = float(length.max())
    check(peak>1e-6,"没有影响任何顶点")
    if limit is not None:
        check(peak<=number(limit),f"最大位移 {peak:.3f} mm 超出限制")
    affected = tri[(length[tri]>1e-7).any(axis=1)]
    def normals(p):
        a,b,c = p[affected].transpose(1,0,2)
        return np.cross(b-a,c-a)
    before,after = normals(v),normals(v+delta)
    area = np.sum(before*before,axis=1)
    bad = (area>1e-14) & (np.sum(before*after,axis=1)<.04*area)
    check(not bad.any(),f"{int(bad.sum())} 个三角形翻转或塌缩，顶点 {affected[bad][:2].tolist()}")
    return dict(changed=int(np.sum(length>1e-6)),peak_mm=round(peak,4))
