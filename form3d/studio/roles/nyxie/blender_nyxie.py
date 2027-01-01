"""Nyxie character adapter. Blender background only. The master is never saved."""

from pathlib import Path
import sys, json, gc
import bpy
import numpy as np
from mathutils import Matrix
from mathutils.kdtree import KDTree

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reduction import simplify, playback_lod, narrow_joint_indices
import nyxie_glb
import brooch
import paint_bridge
import fitted_surface
import garment_motion
from wardrobe import bind_panels

out = Path(sys.argv[sys.argv.index("--") + 1])
job = json.loads(sys.stdin.buffer.read())
mapping = np.load(job["mapping"], allow_pickle=False)
gl = nyxie_glb.load(job["rig"])
d = gl.d
values = gl.values
PRIM = {m["name"][3:]: m["primitives"][0] for m in d["meshes"]}
parts = {}
insets = {}
D = bpy.data
B = bpy.context
s = B.scene


def msg(*a):
    print("NX", *a, flush=True)


def arr(d, k="co", n=3, t="f"):
    a = np.empty(len(d) * n, t)
    d.foreach_get(k, a)
    return a.reshape(-1, n) if n > 1 else a


def ks(o):
    return o.data.shape_keys.key_blocks if o.data.shape_keys else []


def dr(o):
    return o.animation_data.drivers if o and o.animation_data else []


def pos(o):
    return np.array(o.matrix_world)


def xyz(a, m):
    return a @ m[:3, :3].T + m[:3, 3]


C = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], dtype="f")
rig = D.objects.get("Nyxie | Portrait")
fx = D.objects.get("Nyxie | Dynamics")
B.view_layer.update()


def meshdata(o, ev=False, use_surface_uv=False):
    g = o.evaluated_get(B.evaluated_depsgraph_get()) if ev else o
    me = g.data
    m = pos(g)
    v = arr(me.vertices)
    if not ev:
        for k in list(ks(o))[1:]:
            if k.value and not k.mute:
                v += k.value * (arr(k.data) - arr(k.relative_key.data))
    pv = xyz(v, m) @ C.T
    nn = arr(me.vertices, "normal") @ np.linalg.inv(m[:3, :3]) @ C.T
    nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9)
    nn[np.linalg.norm(nn, axis=1) < 0.2] = [0.0, 0.0, 1.0]
    uv_name = o.get("Form3D.RuntimeUV", "UV_Paint")
    if clearance and use_surface_uv:
        # NX.BaseColor can be linked to UV_Finish while the compatibility atlas uses UV_Stage.
        base = o.data.materials[0].node_tree.nodes["NX.BaseColor"]
        mapping_node = base.inputs["Vector"].links[0].from_node
        if mapping_node.type == "UVMAP":
            uv_name = mapping_node.uv_map
    uv = arr(me.uv_layers[uv_name].data, "uv", 2)
    uv[:, 1] = 1.0 - uv[:, 1]
    ix = arr(me.loops, "vertex_index", 1, "i")
    tr = arr(me.loop_triangles, "loops", 3, "i")
    r = np.empty(len(ix), [("v", "i"), ("u", "f"), ("w", "f")])
    r["v"] = ix
    r["u"], r["w"] = uv.T
    _, pick, ind = np.unique(r, return_index=True, return_inverse=True)
    ids = ix[pick]
    f = ind.ravel()[tr]
    return pv[ids].astype("f"), nn[ids].astype("f"), uv[pick], f.astype("I"), ids, m


info = json.loads(str(mapping["face"]))
tokens = {
    key: json.dumps([expr, var, lo, hi], sort_keys=True)
    for key, expr, var, lo, hi in info
}
N = list(mapping["names"])
neck = s.get("Fusion08.衔接") and D.objects.get("F08 · 下颌与后颈过渡")
clearance = tuple(k for k in s.keys() if k.startswith(("F09.后颈.", "F09.领侧.")))
if neck:
    # The background build never writes the source. Stop the neutral action
    # overwriting the control samples when the evaluated mesh is requested.
    if s.animation_data:
        s.animation_data.action = None
    B.view_layer.update()


def head(name, selected):
    chunks = []
    off = 0
    channels = list(mapping["shapes." + name])
    active = [tokens[k] for k in channels]
    for nm in selected:
        o = D.objects[nm]
        splice = name == "Face" and neck and "F08.Ring" in o.data.attributes
        if splice:
            fitted_surface.mark_sources(o, neck)
            B.view_layer.update()
        p, n, uv, f, ids, m = meshdata(o, bool(splice))
        if splice:
            join = fitted_surface.splice(o, neck, ids, arr)
        d = {}
        for k in list(ks(o))[1:]:
            key = nm + "|" + k.name
            if key not in tokens:
                continue
            h = tokens[key]
            delta = arr(k.data) - arr(k.relative_key.data)
            if splice:
                delta = fitted_surface.propagate(join, delta, neck, k.name, arr)
            else:
                delta = delta[ids]
            vec = delta @ m[:3, :3].T @ C.T
            if h not in active:
                if abs(vec).max() > 1.0e-7:
                    msg("extra channel", key, abs(vec).max())
                continue
            d[active.index(h)] = vec
        # Preserve authored contact distances through UV splits without proximity tests.
        attr = next((a for a in o.data.attributes if a.name.endswith("Margin")), None)
        distances = arr(attr.data, "value", 1)[ids] if attr and not splice else np.zeros(len(ids), "f")
        if name == "Lids" and s.get("睫毛贴合") == "Fusion10" and nm.split(" · ")[-1].startswith("Lashes"):
            distances = -distances
        chunks.append((p, n, uv, f + off, d, distances))
        off += len(p)
    p, n, uv, f, r = [np.concatenate([q[j] for q in chunks]) for j in (0, 1, 2, 3, 5)]
    morph = np.zeros((len(active), len(p), 3), "f")
    off = 0
    for c in chunks:
        for i, vec in c[4].items():
            morph[i, off : off + len(vec)] = vec
        off += len(c[0])
    parts[name] = dict(p=p, n=n, uv=uv, f=f, morph=morph, margin=r, channels=channels)
    if name == "Face" and neck:
        parts[name]["join"] = join
        assert len(join["weights"]) == len(p)


for name, labels in job["profile"]["head"].items():
    selected = [n for n in N if n.split(" · ")[-1].split(".")[0] in labels]
    if not selected:
        raise ValueError("头部绑定缺少部件 " + name)
    head(name, selected)
hair = D.objects["夜希 · Edge2 头发"]
ears = [D.objects["夜希 · 猫耳." + x] for x in "LR"]


def decimate(o, rate, err):
    p, n, u, f, ids, m = meshdata(o, True, use_surface_uv=True)
    msg(o.name, "start", len(p), len(f), p.min(0).round(3), p.max(0).round(3))
    f, e = simplify(
        f,
        p * 1000,
        np.column_stack([u, n]),
        [9.0, 9.0, 0.56, 0.56, 0.56],
        np.zeros(len(p), "B"),
        rate,
        err,
    )
    sel, tri = np.unique(f.ravel(), return_inverse=True)
    msg(o.name, "real time", len(sel), len(tri) // 3, round(e, 4))
    return p[sel], n[sel], u[sel], tri.reshape(-1, 3).astype("I"), ids[sel]


def current(o, ids):
    g = o.evaluated_get(B.evaluated_depsgraph_get())
    return (xyz(arr(g.data.vertices)[ids], pos(g)) @ C.T).astype("f")


def set_pose(ctrl, val):
    for n in ctrl:
        s[n] = float(val)
    s.update_tag()
    B.view_layer.update()


def fur():
    src = []
    for o in [*ears, hair]:
        if o == hair and clearance:
            fraction = min(1., 185000 / max(1, len(o.data.loop_triangles)))
            part = decimate(o, fraction, .44)
        else:
            part = decimate(o, 0.195 if o != hair else 0.139, 1.06 if o != hair else 1.21)
        src.append(part)
        gc.collect()
    ear_parts = src[:2]
    P, N, U = [np.concatenate([z[i] for z in ear_parts]) for i in range(3)]
    F = np.concatenate([ear_parts[0][3], ear_parts[1][3] + len(ear_parts[0][0])])
    H = src[-1]

    def epos():
        return np.concatenate([current(o, r[-1]) for o, r in zip(ears, ear_parts)])

    def hpos():
        return current(hair, H[-1])

    md = {}
    mh = {}
    for side in "LR":
        for nm, val in [("down", 1.0), ("up", -0.7), ("half", 0.5)]:
            ctrl = ["EF01.压耳." + side]
            set_pose(ctrl, val)
            dp = epos() - P
            dh = hpos() - H[0]
            md[nm + side] = dp
            if nm == "down":
                mh["pull" + side] = dh
            msg(
                side,
                nm,
                round(np.max(abs(dp)) * 1000, 3),
                round(np.max(abs(dh)) * 1000, 3),
            )
            set_pose(ctrl, 0.0)
        if np.max(abs(md["half" + side])) > 1e-6:
            md["half" + side] -= 0.5 * md["down" + side]
    for nm, keys in [
        ("fringe", ["刘海摆动", "刘海末梢"]),
        ("sway", ["侧发偏摆.L", "侧发偏摆.R", "发尾回弹.L", "发尾回弹.R"]),
        ("bounce", ["刘海起落", "后发轻摆", "侧发扬起.L", "侧发扬起.R"]),
        ("tuft", ["呆毛摆动", "呆毛回钩"]),
        ("curve", ["呆毛屈伸"]),
    ]:
        q = ["EF02." + key for key in keys]
        assert all(k in s for k in q)
        set_pose(q, 1.0)
        mh[nm] = hpos() - H[0]
        set_pose(q, 0.0)
        msg(nm, round(np.max(abs(mh[nm])) * 1000, 3))
    for key in clearance:
        set_pose([key], 1.)
        mh[key] = hpos() - H[0]
        set_pose([key], 0.)
        if np.max(abs(mh[key])) < 1e-7:
            raise ValueError("发束避让形态没有随控制变化 " + key)
    for nm, q, morph in [("Ears", (P, N, U, F), md), ("Hair", H[:4], mh)]:
        p, n, u, f = q
        parts[nm] = dict(
            p=p,
            n=n,
            uv=u,
            f=f,
            morph=np.stack(list(morph.values())),
            channels=list(morph),
        )


fur()
if not np.any(parts["Lids"]["margin"]):
    raise ValueError("母版缺少眼周贴合数据")
bank = json.loads(s["Nyxie.MotionBank"])
motionEF = {}
for k, r in bank.items():
    act = D.actions.get(r["acts"][1])
    if not act:
        continue
    curves = act.layers[0].strips[0].channelbag(act.slots[0]).fcurves
    ff = np.arange(int(round(act.frame_range[0])), int(round(act.frame_range[1])) + 1)
    v = {
        c.data_path[2:-2]: [round(c.evaluate(float(t)), 5) for t in ff]
        for c in curves
        if "EF0" in c.data_path or "M04." in c.data_path or "F09." in c.data_path
    }
    motionEF[k] = v
owners = {
    o: inst
    for inst in s.objects
    if inst.instance_collection
    for o in inst.instance_collection.all_objects
}
named = list(mapping["bones"])
bones = list(rig.pose.bones) + [
    b for b in fx.pose.bones if not b.name.startswith("Sim.")
]
assert [b.name for b in bones] == named
bind = np.array([np.array(b.bone.matrix_local) for b in bones])
pose = np.array([np.asarray(b.matrix) for b in bones])

align = dict(bind=bind, pose=pose, local=[np.array(b.matrix_basis) for b in bones])


def coords(o):
    m = o.data
    v = arr(m.vertices)
    if ks(o):
        v = arr(ks(o)[0].data)
        for k in ks(o)[1:]:
            if (
                k.mute
                or not k.value
                or not k.name.startswith(("Body", "Joint", "Fusion", "Form3D."))
            ):
                continue
            v += k.value * (arr(k.data) - arr(k.relative_key.data))
    return v


def surf(o, vs, m):
    me = o.data
    if len(vs) < 500 or o.get("Nyxie.Set") == "details":
        return arr(me.vertices, "normal") @ np.linalg.inv(m[:3, :3])
    ix = arr(me.loop_triangles, "vertices", 3, "i")
    p = vs[ix]
    fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
    n = np.stack(
        [np.bincount(ix.ravel(), np.repeat(i, 3), minlength=len(vs)) for i in fn.T], 1
    )
    return n @ np.linalg.inv(m[:3, :3])


fields = {}


def update(group):
    attrs = PRIM[group]["attributes"]
    p = values(attrs["POSITION"], 3).copy()
    n = values(attrs["NORMAL"], 3).copy()
    j = values(attrs["JOINTS_0"], 4).copy()
    wt = values(attrs["WEIGHTS_0"], 4).copy()
    step = np.zeros_like(p)
    names, ids, vertices, count, raw = [
        mapping[group + "." + key] for key in ["objects", "oid", "v", "size", "local"]
    ]
    if len(ids) != len(p):
        raise ValueError("服装绑定需要更新 " + group)
    for oi, nm in enumerate(names):
        take = np.where(ids == oi)[0]
        vi = vertices[take]
        if not len(vi):
            continue
        o = D.objects[nm]
        me = o.data
        v = coords(o)
        base = arr(ks(o)[0].data if ks(o) else me.vertices)
        resid = np.zeros((len(vi), 3))
        if len(base) != count[oi]:
            kdt = KDTree(len(base))
            for k, pt in enumerate(base):
                kdt.insert(pt, k)
            kdt.balance()
            vi = np.fromiter((kdt.find(pt)[1] for pt in raw[take]), dtype="i")
            resid = raw[take] - base[vi]
            dist = np.linalg.norm(resid, axis=1)
            if np.max(dist) > 0.00002:
                msg(
                    "mapping",
                    nm,
                    np.round(1000 * np.percentile(dist, [50, 95, 100]), 4),
                )
        ma = pos(o)
        if o in owners:
            inst = owners[o]
            ma = pos(inst) @ ma
            ma[:3, 3] -= pos(inst)[:3, :3] @ np.asarray(
                inst.instance_collection.instance_offset
            )
        if nm.startswith("挂件") or o in owners or o.parent_type == "BONE":
            par = owners.get(o, o)
            if par.parent_type == "BONE":
                b = par.parent_bone
                if b not in ["Rosary.0", "Rosary.1"]:
                    ix = named.index(b)
                    ma = bind[ix] @ np.linalg.inv(pose[ix]) @ ma
        pp = xyz(v[vi] + resid, ma)
        if group == "Details" and nm in brooch.PIECES:
            ns = surf(o, v, ma) @ C.T
            ns /= np.maximum(np.linalg.norm(ns, axis=1, keepdims=True), 1.e-12)
            if np.min(np.linalg.norm(ns, axis=1)) < .9:
                raise ValueError("请检查胸针法线 " + nm)
            tint = me.attributes.get("Tint")
            insets[nm] = (xyz(v, ma) @ C.T, ns, arr(me.loop_triangles, "vertices", 3, "i"),
                          arr(tint.data, "color", 4) if tint else None)
        normal = surf(o, v, ma)[vi]
        normal /= np.maximum(1e-9, np.linalg.norm(normal, axis=1, keepdims=True))
        # Keep the evaluated skin, including the toes. Clearance belongs to the garment.
        p[take] = pp @ C.T
        n[take] = normal @ C.T
        for field in me.attributes:
            if field.name.startswith("F07.") and field.data_type == "FLOAT_VECTOR" and field.domain == "POINT":
                layers = fields.setdefault(group, {})
                vfield = layers.setdefault(field.name, np.zeros_like(p))
                vfield[take] = arr(field.data, "vector")[vi] @ ma[:3, :3].T @ C.T
        if ks(o):
            for k in ks(o):
                if "迈步" in k.name:
                    step[take] = (
                        (arr(k.data)[vi] - arr(k.relative_key.data)[vi])
                        @ ma[:3, :3].T
                        @ C.T
                    )
        # For partially revised skinning keep every unmarked rig vertex intact,
        # including the atlas copies on either side of a UV seam.
        skin = me.attributes.get("Form3D.Skin")
        if skin is not None or group in ["Coat", "Chiffon", "Hosiery"]:
            if skin is not None:
                if skin.domain != "POINT" or skin.data_type != "BOOLEAN":
                    raise ValueError(f"{nm} 的 Form3D.Skin 需要布尔型顶点标记")
                update_mask = arr(skin.data, "value", 1, "?")[vi]
                take, vi = take[update_mask], vi[update_mask]
            gn = [
                named.index(g.name) if g.name in named else -1 for g in o.vertex_groups
            ]
            if not any(i >= 0 for i in gn):
                continue
            for a, b in zip(take, vi):
                z = sorted(
                    (
                        (g.weight, gn[g.group])
                        for g in me.vertices[int(b)].groups
                        if gn[g.group] >= 0 and g.weight > 0.00001
                    ),
                    reverse=True,
                )[:4]
                if not z:
                    continue
                total = sum(f for f, _ in z)
                if max(j[a]) >= len(named):
                    continue
                j[a] = 0
                wt[a] = 0
                for i, (prob, bone) in enumerate(z):
                    j[a, i] = bone
                    wt[a, i] = prob / total

    parts[group] = dict(p=p, n=n, step=step, j=j, wt=wt)


body_names = sorted(k.split(".")[0] for k in mapping.files if k.endswith(".objects"))
for name in body_names:
    update(name)
meta = d["scenes"][0]["extras"]["nyxie"]
head_id = meta["bones"].index("Head")
pin_ids = [meta["bones"].index(b) for b in ("Moon", "Star", "Cross")]
chain_ids = [meta["bones"].index(b) for b in ("Rosary.0", "Rosary.1")]
mesh = {m["name"][3:]: m for m in d["meshes"]}
prim = {k: m["primitives"][0] for k, m in mesh.items()}
materials = {k: d["materials"][m["material"]] for k, m in prim.items()}


def setacc(old, x, t="f", **kwargs):
    i = gl.acc(x, t, **kwargs)
    if old is None:
        return i
    d["accessors"][old] = d["accessors"].pop()
    return old


skin = d["skins"][0]
J = skin["joints"]
inv = values(skin["inverseBindMatrices"], 16).reshape(-1, 4, 4).transpose(0, 2, 1)
bind = np.linalg.inv(inv.copy())
parents = {j: i for i, n in enumerate(d["nodes"]) for j in n.get("children", [])}
delta = np.zeros_like(bind[:, :3, 3])
authored_pin = bool(s.get("Form3D.PinFromRig"))
if authored_pin:
    # The indexed rig retains its rotation channels. Move each joint origin
    # independently so the skin rotates around the master's actual eyelets.
    anchors = align["bind"][pin_ids, :3, 3] @ C.T
    delta[pin_ids] = anchors - bind[pin_ids, :3, 3]
else:
    delta[pin_ids] = job["profile"]["pinOffset"]
for i in chain_ids:
    x, y, z = align["pose"][i, :3, 3]
    delta[i] = np.array([x, z, -y]) - bind[i, :3, 3]
for i in pin_ids + chain_ids:
    n = d["nodes"][J[i]]
    j = J.index(parents[J[i]])
    n["translation"] = (
        np.array(n.get("translation", [0, 0, 0]))
        + inv[j, :3, :3] @ (delta[i] - delta[j])
    ).tolist()
    inv[i, :3, 3] -= inv[i, :3, :3] @ delta[i]
del inv

for g in body_names:
    part = parts[g]
    attr = prim[g]["attributes"]
    for i, field in enumerate(fields.get(g, {}).values()):
        attr["_NXFIT"+str(i)] = gl.acc(field, target=34962)
    pts = part["p"]
    nrm = part["n"]
    # The authored neck transition must meet the body without narrowing the neck at export.
    assert (
        np.isfinite(pts).all() and len(pts) == d["accessors"][attr["POSITION"]]["count"]
    )
    if g == "Details" and not authored_pin:
        joint = values(attr["JOINTS_0"], 4)[:, 0].copy()
        pin = np.isin(joint, [head_id, *pin_ids])
        pts[pin] = values(attr["POSITION"], 3)[pin] + delta[pin_ids[0]]
        nrm[pin] = values(attr["NORMAL"], 3)[pin]
    # Use the existing atlas at its original UV seams for the fitted wardrobe.
    old = values(attr["NORMAL"], 3).copy()
    invn = (np.linalg.norm(nrm, axis=1) < 0.9) | (np.sum(old * nrm, 1) < 0)
    nrm[invn] = old[invn]
    attr["POSITION"] = setacc(attr["POSITION"], pts, target=34962, limits=True)
    attr["NORMAL"] = setacc(attr["NORMAL"], nrm, target=34962)
    if g in ("Chiffon", "Coat", "Hosiery") or any(
        "Form3D.Skin" in D.objects[n].data.attributes for n in mapping[g+".objects"]
    ):
        j = values(attr["JOINTS_0"], 4).copy()
        wt = values(attr["WEIGHTS_0"], 4).copy()
        ok = (part["j"].max(1) < len(meta["bones"])) & (j.max(1) < len(meta["bones"])) & (part["wt"].sum(1) > 0.999)
        wt[ok] = part["wt"][ok]
        j[ok] = part["j"][ok]
        attr["JOINTS_0"] = setacc(attr["JOINTS_0"], j, "H", target=34962)
        attr["WEIGHTS_0"] = setacc(attr["WEIGHTS_0"], wt, target=34962)
    if np.any(abs(part["step"]) > 1e-7):
        attr["_NXSTEP"] = gl.acc(part["step"], target=34962)

face_name, face_data = paint_bridge.portrait(s, job["face"])
d["images"][0].update(name=face_name, bufferView=gl.view(face_data))
for group in ("Hair", "Ears", "Face", "Eyes", "Lids", "Mouth"):
    p = prim[group]
    attrs = p["attributes"]
    part = parts[group]
    pts = part["p"]
    n = len(pts)
    f = part["f"]
    assert f.max() < n and np.isfinite(pts).all()
    assert (values(attrs["JOINTS_0"], 4)[:, 0] == head_id).all()
    js = np.zeros((n, 4), "H")
    js[:, 0] = head_id
    wt = np.zeros((n, 4), "f")
    wt[:, 0] = 1
    if "join" in part:
        join = part["join"]
        js[:, :3] = [meta["bones"].index(k) for k in ("Chest", "Neck", "Head")]
        wt[:, :3] = join["weights"]
        attrs["_NXTHROAT"] = gl.acc(join["tone"], target=34962)
    attrs["POSITION"] = setacc(attrs["POSITION"], pts, target=34962, limits=True)
    attrs["NORMAL"] = setacc(attrs["NORMAL"], part["n"], target=34962)
    attrs["TEXCOORD_0"] = setacc(
        attrs.pop("COLOR_0", attrs.get("TEXCOORD_0")), part["uv"], target=34962
    )
    attrs["JOINTS_0"] = setacc(attrs["JOINTS_0"], js, "H", target=34962)
    attrs["WEIGHTS_0"] = setacc(attrs["WEIGHTS_0"], wt, target=34962)
    p["indices"] = setacc(
        p["indices"], f.ravel(), "H" if n < 65535 else "I", target=34963
    )
    channels = part["channels"]
    deltas = part["morph"]
    if group in ("Hair", "Ears"):
        tag = "B4-Hair" if group == "Hair" else "M04-Ears"
        source = fitted_surface.paint(hair if group == "Hair" else ears[0]) if clearance else None
        tex = gl.texture(tag, source or nyxie_glb.texture(job["appearance"], tag))
        mat = materials[group]
        pr = mat["pbrMetallicRoughness"]
        pr.update(
            baseColorTexture=tex,
            baseColorFactor=[1.0, 1.0, 1.0, 1.0],
            roughnessFactor=0.88,
        )
        mat.update(emissiveTexture=tex, emissiveFactor=[0.29, 0.29, 0.29])
        mesh[group].update(
            weights=[0.0] * len(channels), extras={"targetNames": list(channels)}
        )
        p["targets"] = [{} for _ in deltas]
    else:
        assert len(p["targets"]) == len(channels) == len(deltas)
        assert np.array_equal(channels, mapping["shapes." + group])
        if group == "Lids":
            attrs["_NXMARGIN"] = gl.acc(part["margin"], target=34962)
    for q, vec in zip(p["targets"], deltas):
        q["POSITION"] = setacc(
            q.get("POSITION"), vec, limits=True, sparse=True, target=34962
        )
    print(group, len(pts), len(f), len(channels))
inset_counts, detail_keep = brooch.separate(gl, mapping, insets, setacc)
meta["wardrobe"] = bind_panels(gl, mapping, detail_keep, job["profile"])
meta["look"] = {
    "id": job["version"],
    "adapter": "nyxie",
    "insets": inset_counts,
    "fittedCollar": True,
    **{prop: s.get(k, value) for prop, (k, value) in job["profile"]["look"].items()},
    "headBind": head_id,
    "quality": job["quality"],
    "lashes": s.get("睫毛贴合", ""),
    "neck": bool(neck),
    "hairControls": list(clearance),
    "hair": s.get("发色版本", s.get("头发材质", "B4-Hair01")),
    "eyes": s.get("面部版本") if neck else s.get("虹膜版本", "Eyes03"),
}

for anim in d["animations"]:
    curves = motionEF[anim["name"]]
    h = lambda key: np.asarray(curves[key], "f")
    ea = []
    hp = []
    for side, lbl in [("L", "左"), ("R", "右")]:
        q = np.clip(
            0.064 * h("M04." + lbl + "耳") + h("EF01.惯性耳根." + side), -0.7, 1.0
        )
        down = np.maximum(q, 0.0)
        ea.extend([down, np.maximum(-q / 0.7, 0.0), 4.0 * down * (1.0 - down)])
        hp.append(q + 0.44 * np.maximum(-q, 0.0) + 0.28 * h("EF02.耳侧延迟." + side))
    hp.extend(
        [
            0.62 * h("EF02.刘海摆动") + 0.38 * h("EF02.刘海末梢"),
            sum(
                0.29 * h("EF02.侧发偏摆." + s) + 0.21 * h("EF02.发尾回弹." + s)
                for s in "LR"
            ),
            0.48 * h("EF02.刘海起落")
            + 0.28 * h("EF02.后发轻摆")
            + 0.12 * (h("EF02.侧发扬起.L") + h("EF02.侧发扬起.R")),
            0.73 * h("EF02.呆毛摆动") + 0.27 * h("EF02.呆毛回钩"),
            h("EF02.呆毛屈伸"),
        ]
    )
    hp.extend(h(key) if key in curves else np.zeros_like(hp[0]) for key in clearance)
    for name, rows in [("Hair", hp), ("Ears", ea)]:
        node = next(
            i for i, n in enumerate(d["nodes"]) if n.get("name") == "NX_" + name
        )
        ix = next(
            s["input"]
            for s in anim["samplers"]
            if d["accessors"][s["input"]]["count"] == len(rows[0])
        )
        assert len(mesh[name]["weights"]) == len(rows)
        anim["channels"].append(
            dict(sampler=len(anim["samplers"]), target=dict(node=node, path="weights"))
        )
        anim["samplers"].append(
            dict(input=ix, output=gl.acc(np.stack(rows, axis=1).ravel()))
        )


def rotation(i):
    q = Matrix(align["local"][i][:3, :3].tolist()).to_quaternion()
    return [round(x, 7) for x in (q.x, q.y, q.z, q.w)]


meta["look"]["relax"] = {
    k: rotation(i)
    for i, k in enumerate(meta["bones"])
    if k.startswith("Auto.")
    and ("Proximal_" in k or "Intermediate_" in k or "Distal_" in k)
}
if len(meta["look"]["relax"]) != 30:
    raise ValueError("指骨与母版不符")
d["asset"]["generator"] = "Form3D Studio / Nyxie " + job["version"]
meta["look"]["reduced"] = playback_lod(gl, job["profile"]["quality"][job["quality"]], setacc)
shared = paint_bridge.sync(gl, materials)
if shared:
    meta["look"]["fabric"] = shared
if job["quality"] == "compact":
    narrow_joint_indices(gl, setacc)
garment_motion.bake(gl, fields, meta, bank, rig, fx)
gl.compact()
report = dict(meshes=len(d["meshes"]), motions=len(d["animations"]), version=job["version"])
if job.get("verify"):
    gl.document()
    report["max_mm"] = nyxie_glb.compare_positions(gl, job["appearance"])
else:
    gl.save(out)
print("FORM3D " + json.dumps(report, ensure_ascii=False))
