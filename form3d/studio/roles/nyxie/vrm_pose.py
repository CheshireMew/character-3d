"""Build a portable humanoid in its own T-pose, without changing the source rig."""
import numpy as np
from scipy.spatial.transform import Rotation

from .reduction import unpack


def unit(v):
    length = np.linalg.norm(v)
    if not np.isfinite(length) or length < 1e-8:
        raise ValueError("骨段长度或手掌方向无效")
    return v / length


def align(a, b):
    a, b = unit(a), unit(b)
    axis = np.cross(a, b)
    if a @ b < -.999999:
        raise ValueError("骨骼朝向与人形相反，请核对左右侧")
    return Rotation.from_rotvec(axis * (np.arctan2(np.linalg.norm(axis), a @ b) /
                                        max(1e-12, np.linalg.norm(axis)))).as_matrix()


def axes(direction, across):
    u = unit(direction)
    v = unit(np.cross(across, u))
    return np.column_stack((u, v, np.cross(u, v)))


def combine(ids, values):
    """Collapse duplicate influences after removing controls and seam helpers."""
    j, w = ids.copy(), values.astype(float)
    for i in range(3):
        for k in range(i+1, 4):
            same = j[:, i] == j[:, k]
            w[same, i] += w[same, k]
            w[same, k] = 0
    if not np.isfinite(w).all() or (w < 0).any() or (w.sum(axis=1) < 1.e-6).any():
        raise ValueError("蒙皮权重无效")
    w /= w.sum(axis=1, keepdims=True)
    j[w == 0] = 0
    order = np.argsort(-w, axis=1, kind="stable")
    return np.take_along_axis(j, order, 1), np.take_along_axis(w, order, 1)


class Pose:
    def __init__(self, source):
        doc = source.d
        if len(doc.get("skins", [])) != 1:
            raise ValueError("需要夜希整模的单套蒙皮")
        skin = doc["skins"][0]
        names = [n["name"] for n in doc["nodes"]]
        parents = {names[c]: n["name"] for n in doc["nodes"] for c in n.get("children", [])}
        self.bones = [names[i] for i in skin["joints"]]
        if len(set(self.bones)) != len(self.bones):
            raise ValueError("检测到重名骨骼")
        matrices = np.linalg.inv(unpack(source,skin["inverseBindMatrices"]).astype(float)
                                 .reshape(-1,4,4).transpose(0,2,1))
        self.old = old = dict(zip(self.bones, matrices[:, :3, 3]))
        directions = dict(zip(self.bones, -matrices[:, :3, 2]))
        self.slots, self.human, self.parent, self.positions = {}, {}, {}, []
        self.turn = {}

        def add(name, label, parent=None, rotation=None):
            if parent is not None:
                pos = self.positions[self.slots[parent]] + self.turn[parent] @ (old[name] - old[parent])
            else:
                pos = old[name].copy()
            self.parent[name] = parent
            self.turn[name] = np.eye(3) if rotation is None else rotation
            self.slots[name] = len(self.positions)
            self.positions.append(pos)
            self.human[label] = name

        prev = None
        for name in ("Hips","Spine","Chest","Neck","Head"):
            add(name, name.lower(), prev)
            prev = name
        for side, sign, prefix in (("_L",1,"left"),("_R",-1,"right")):
            def point(key): return old[key+side]
            def add_side(key, parent, rot=None, vrm=None):
                add(key+side, prefix+(vrm or key), parent if parent in ("Hips","Chest") else parent+side, rot)
            lateral = np.array([sign,0.,0.])
            forward = np.array([0.,0.,1.])
            add_side("Shoulder","Chest")
            for key, parent, child in (("UpperArm","Shoulder","LowerArm"),("LowerArm","UpperArm","Hand")):
                add_side(key,parent,align(point(child)-point(key),lateral))
            # Use the actual palm plane. A pure arm raise leaves curled fingers
            # and can direct the palm towards the camera on a different build.
            palm = axes((point("MiddleProximal")+point("RingProximal"))*.5-point("Hand"),
                        point("IndexProximal")-point("LittleProximal"))
            wrist = axes(lateral,forward) @ palm.T
            add_side("Hand","LowerArm",wrist)
            for finger in ("Thumb","Index","Middle","Ring","Little"):
                parent = "Hand"
                target = lateral+forward if finger=="Thumb" else lateral
                for part in ("Proximal","Intermediate","Distal"):
                    key = finger+part
                    label = {"ThumbProximal":"ThumbMetacarpal","ThumbIntermediate":"ThumbProximal"}.get(key)
                    add_side(key,parent,align(wrist @ directions[key+side],target) @ wrist,label)
                    parent = key
            add_side("UpperLeg","Hips")
            add_side("LowerLeg","UpperLeg")
            toes = point("Toe")-point("Foot")
            toes[1] = 0
            foot = align(toes,forward)
            add_side("Foot","LowerLeg",foot)
            add_side("Toe","Foot",foot,"Toes")

        def owner(bone):
            # A shin helper is parented to the foot in the animated source,
            # but in a standard player it must turn with the knee.
            if bone.startswith("ShinSkin_"):
                return "LowerLeg_"+bone[-1]
            while bone not in self.slots:
                if bone not in parents:
                    return "Hips"
                bone = parents[bone]
            return bone
        self.lookup = np.array([self.slots[owner(b)] for b in self.bones], dtype=np.uint16)
        keys = list(self.slots)
        self.rot = np.array([self.turn[k] for k in keys])
        self.trans = np.array([self.positions[i]-self.turn[k] @ old[k] for i,k in enumerate(keys)])

    def transform(self, positions, normals, ids, weights):
        slots, weights = combine(self.lookup[ids], weights)
        result, shading = np.zeros_like(positions, dtype=float), np.zeros_like(normals, dtype=float)
        for k in range(4):
            ii = weights[:, k] > 0
            s = slots[ii, k]
            amount = weights[ii, k, None]
            result[ii] += amount*(np.einsum('ijk,ik->ij',self.rot[s],positions[ii])+self.trans[s])
            shading[ii] += amount*np.einsum('ijk,ik->ij',self.rot[s],normals[ii])
        return result, shading, slots, weights

    def hierarchy(self, doc, fit, ground):
        nodes, joint_nodes, rest = doc["nodes"], [], []
        offset = np.array([0., ground, 0.])

        def node(name, pos, parent=None, weighted=True):
            index = len(nodes)
            delta = pos-offset if parent is None else pos-parent[1]
            nodes.append(dict(name=name,translation=delta.tolist()))
            if parent is None:
                doc["scenes"][0]["nodes"].append(index)
            else:
                nodes[parent[0]].setdefault("children",[]).append(index)
            if weighted:
                joint_nodes.append(index)
                rest.append(pos-offset)
            return index, pos

        links = {}
        for key, slot in self.slots.items():
            links[key] = node(key,self.positions[slot],links.get(self.parent[key]))
        humanoid = {label:dict(node=links[key][0]) for label,key in self.human.items()}
        colliders = []
        for c in fit["colliders"]:
            idx, pivot = links[c["bone"]]
            sphere = dict(offset=(np.array(c["pos"])-pivot).tolist(),radius=c["radius"])
            colliders.append(dict(node=idx,shape=dict(sphere=sphere)))
        springs = []
        for strand in fit["chains"]:
            prev = links["Head"]
            joints = []
            if strand["first"] != len(rest)-len(self.slots)+1:
                raise ValueError("发束顺序与权重不一致")
            for i, p in enumerate(strand["points"]):
                prev = node(f"HairSpring_{strand['name']}_{i}",np.array(p),prev,i<len(strand["points"])-1)
                joints.append(dict(node=prev[0],hitRadius=strand["radius"],stiffness=strand["stiffness"],
                                   gravityPower=0.,gravityDir=[0,-1,0],dragForce=strand["drag"]))
            springs.append(dict(name=strand["name"],joints=joints,center=links["Chest"][0],colliderGroups=[0]))
        spring = dict(specVersion="1.0",colliders=colliders,
                      colliderGroups=[dict(name="Head and shoulders",colliders=list(range(len(colliders))))],
                      springs=springs)
        inverse = np.tile(np.eye(4),(len(rest),1,1))
        inverse[:,3,:3] = -np.array(rest)
        return humanoid, spring, joint_nodes, inverse
