"""Shared cross-section deformation, in world millimetres. Also runs in Blender."""
import numpy as np

SCHEMA = dict(
    profile_sculpt="edit 步骤用 {op:profile_sculpt,part,sections,limit_mm}。model_sculpt 的 edits 也可用 parts 数组代替 part。"
                   "截面按轴向递增。每行 center_mm，可给 scale[宽,深]、offset_mm、roll_deg、relief、sweep_deg。"
                   "可选 axis、right、mirror_x_mm、radius_mm[满强度半径,外沿半径]、ribs、fade_mm。"
                   "首尾截面保持原形或指定正的端部渐变距离 fade_mm。每步限制最大位移 limit_mm。",
    ribs="每道用 angle_deg、width_deg、height_mm，另可用 shift_mm 沿轴移动、shape 取 soft/edge/round。"
         "零度指向正面，正角转向右侧。relief 控制强度，sweep_deg 控制棱线走向。",
    coordinates="世界坐标毫米，默认轴 +Z、右 +X、正面 -Y。mirror_x_mm 为左右对称平面，按其右侧数据计算两侧。",
    surface="缝两侧同时选择并使用相同步骤时，相同坐标得到相同位移。relief 默认为 0，设为 1 启用完整棱线强度。",
    model_sculpt="source 为原始 .blend，edits 为修改列表。可给 key、frame、shots、samples、device、patch(.npz)、out(.blend)。"
                 "仅写新文件。省略输出时返回各部件的位移和受影响顶点数。",
    shots="每项给 center_mm、width_mm、size[宽,高]，可给 yaw_deg、elevation_deg，至少指定一个 before 或 after 的 PNG 输出路径。",
)

def check(ok, message):
    if not ok:
        raise ValueError(message)


def fields(row, keys):
    check(isinstance(row, dict), "需要 JSON 对象")
    extra = row.keys() - set(keys.split())
    check(not extra, f"未知塑形参数 {sorted(extra)}")


def vector(v, n=3):
    check(isinstance(v,(tuple,list)) and len(v)==n and all(type(x) in (int,float) and np.isfinite(x)
          for x in v), f"需要 {n} 个有限数字")
    return np.asarray(v, dtype=float)


def number(x):
    check(type(x) in (int,float) and np.isfinite(x), "需要有限数字")
    return float(x)


def smooth(t):
    t = np.clip(t,0,1)
    return t*t*(3-2*t)


def curve(t, knots, values):
    # Shape-preserving cubic Hermite interpolation. Zero endpoint tangents
    # avoid a crease where an identity section meets the unchanged surface.
    span = np.diff(knots)[:,None]
    slope = np.diff(values,axis=0)/span
    a,b = slope[:-1],slope[1:]
    w1,w2 = 2*span[1:]+span[:-1],span[1:]+2*span[:-1]
    tangents = np.zeros_like(values)
    np.divide((w1+w2)*a*b, w1*b+w2*a, out=tangents[1:-1],where=a*b>0)
    i = np.clip(np.searchsorted(knots,t)-1,0,len(knots)-2)
    u = np.clip((t-knots[i])[:,None]/span[i],0,1)
    return (values[i]+(values[i+1]-values[i])*smooth(u)
            +span[i]*u*(1-u)*((1-u)*tangents[i]-u*tangents[i+1]))


def unit(v):
    size=np.linalg.norm(v)
    check(size>1.e-8,"截面轴线与横向必须非零且不平行")
    return v/size


class Profile:
    """A common spatial field for complete parts, including disconnected trim."""
    def __init__(self, edit):
        fields(edit,"op part parts sections axis right mirror_x_mm radius_mm fade_mm ribs limit_mm")
        self.limit=number(edit.get("limit_mm"))
        check(self.limit>0,"limit_mm 必须大于零")
        self.mirror=number(edit["mirror_x_mm"]) if "mirror_x_mm" in edit else None
        axis=unit(vector(edit.get("axis",[0,0,1])))
        back=unit(np.cross(axis,vector(edit.get("right",[1,0,0]))))
        self.frame=np.array([np.cross(back,axis),back,axis]).T
        rows=edit.get("sections")
        check(isinstance(rows,list) and len(rows)>=2,"需要至少两个截面")
        table=[]
        for r in rows:
            fields(r,"center_mm scale offset_mm roll_deg relief sweep_deg")
            center=vector(r.get("center_mm"))@self.frame
            scale=vector(r.get("scale",[1,1]),2)
            check(min(scale)>0,"截面缩放须为正数")
            offset=vector(r.get("offset_mm",[0,0,0]))@self.frame
            table.append([*center,*scale,*offset,number(r.get("roll_deg",0)),
                          number(r.get("relief",0)),number(r.get("sweep_deg",0))])
        self.table=np.asarray(table)
        self.knots=self.table[:,2]
        check(np.all(np.diff(self.knots)>1.e-6),"截面中心必须沿轴向依次递增")
        self.fade=number(edit.get("fade_mm",0))
        check(0<=2*self.fade<=np.ptp(self.knots),"端部渐变距离超出轴向长度的一半")
        if not self.fade:
            for row in self.table[[0,-1]]:
                check(np.allclose(row[3:10],[1,1,0,0,0,0,0]),"首尾截面须保持原形，或设置 fade_mm")
        self.radius=vector(edit["radius_mm"],2) if "radius_mm" in edit else None
        if self.radius is not None:
            check(0<=self.radius[0]<self.radius[1],"radius_mm 需要 [完整作用半径, 外沿半径]")
        self.ribs=[]
        ribs=edit.get("ribs",[])
        check(isinstance(ribs,list),"ribs 需要数组")
        for rib in ribs:
            fields(rib,"angle_deg width_deg height_mm shift_mm shape")
            angle,width=np.deg2rad([number(rib.get(k)) for k in ("angle_deg","width_deg")])
            shape=rib.get("shape","soft")
            check(0<width<=np.pi and shape in ("soft","round","edge"),"棱线宽度应在 0 至 180 度内，检查截面类型")
            height,shift=number(rib.get("height_mm",0)),number(rib.get("shift_mm",0))
            self.ribs.append((angle,width,shape,height,shift))

    def transform(self, vertices):
        mirror=self.mirror
        v=np.asarray(vertices,dtype=float).copy()
        if mirror is not None:
            left=v[:,0]<mirror
            v[left,0]=2*mirror-v[left,0]
        local=v@self.frame
        active=np.flatnonzero((local[:,2]>self.knots[0]) & (local[:,2]<self.knots[-1]))
        result=np.zeros_like(v)
        if not len(active):
            return result
        t=local[active,2]
        cx,cy,_,sx,sy,dx,dy,dz,roll,relief,sweep=curve(t,self.knots,self.table).T
        x,y=local[active,0]-cx,local[active,1]-cy
        r=np.hypot(x,y)
        weight=np.ones_like(r)
        if self.radius is not None:
            a,b=self.radius
            weight*=smooth((b-r)/(b-a))
        if self.fade:
            weight*=smooth(np.minimum(t-self.knots[0],self.knots[-1]-t)/self.fade)
        if mirror is not None:
            weight*=smooth((v[active,0]-mirror)/np.maximum(1.e-6,np.abs(cx)*.5))
        u,w=x*sx,y*sy
        if self.ribs:
            phase=np.arctan2(x,-y)-np.deg2rad(sweep)
            lift,slide=np.zeros_like(t),np.zeros_like(t)
            for angle,width,shape,height,shift in self.ribs:
                d=np.abs((phase-angle+np.pi)%(2*np.pi)-np.pi)/width
                a=np.maximum(0,1-d)
                if shape=="soft":
                    a=smooth(a)
                elif shape=="round":
                    a=(a*(2-a))**2
                else:
                    a=a*a
                lift+=a*height
                slide+=a*shift
            # Fade angular detail before the centre, where polar angle
            # becomes undefined. Keep the radial map away from zero.
            strength=relief*smooth(r/max(1.,max(abs(x[3])+abs(x[4]) for x in self.ribs)*3))
            ratio=lift*strength/np.maximum(1.e-8,r)
            u+=x*ratio
            w+=y*ratio
            dz+=slide*strength
        cs,sn=np.cos(np.deg2rad(roll)),np.sin(np.deg2rad(roll))
        move=np.column_stack((u*cs-w*sn-x+dx,u*sn+w*cs-y+dy,dz))
        result[active]=(move*weight[:,None])@self.frame.T
        if mirror is not None:
            result[left,0]*=-1
        result[np.abs(result)<1.e-10]=0
        check(np.isfinite(result).all(),"截面塑形产生了无效坐标")
        return result


def sculpt(vertices, faces, edits):
    """Solve in shared coordinates. Relax only the offset on risky elements."""
    v=np.asarray(vertices,dtype=float)
    current=v.copy()
    reports=[]
    for edit in edits:
        field=Profile(edit)
        delta=field.transform(current)
        peak=float(np.linalg.norm(delta,axis=1).max(initial=0))
        check(peak<=field.limit+1.e-7,f"截面最大位移 {peak:.3f} mm 超出 {field.limit:g} mm 上限")
        current+=delta
        reports.append(dict(peak_mm=peak,moved=int(np.count_nonzero(np.any(delta,axis=1)))))
    touched=(v!=current).any(1)
    tri=faces[touched[faces].any(1)]
    if not len(tri):
        return current,reports,0
    def normals(points):
        a,b,c=points[tri].transpose(1,0,2)
        return np.cross(b-a,c-a)
    old=normals(v)
    area=(old*old).sum(1)
    for iteration in range(90):
        new=normals(current)
        dot=(old*new).sum(1)
        size=(new*new).sum(1)
        bad=(area>1.e-16)&((dot<.12*area)|(size>9*area))
        if not np.any(bad):
            if iteration:
                total=sum(number(e['limit_mm']) for e in edits)
                peak=float(np.linalg.norm(current-v,axis=1).max(initial=0))
                check(peak<=total+1.e-7,f"保护面片后的最大位移 {peak:.3f} mm 超出累计上限 {total:g} mm")
            return current,reports,iteration
        if not iteration:
            _,groups=np.unique(v,axis=0,return_inverse=True)
            groups=groups.ravel()
        if iteration==14:
            constrained=np.zeros(len(tri),bool)
        if iteration>=14 and iteration%3==2 and np.count_nonzero(constrained|bad)<=256:
            # Solve coupled slivers together. Preserve the altitude from the
            # longest edge, while allowing that edge to follow the profile.
            constrained|=bad
            ids=tri[constrained]
            points=v[ids]
            lengths=np.linalg.norm(points[:,[1,2,0]]-points[:,[2,0,1]],axis=2)
            order=(np.argmax(lengths,axis=1)[:,None]+np.arange(3))%3
            ids=np.take_along_axis(ids,order,axis=1)
            x,a,b=v[ids].transpose(1,0,2)
            h=b-a
            t=((x-a)*h).sum(1)/np.maximum(1.e-20,(h*h).sum(1))
            keys,inverse=np.unique(groups[ids.ravel()],return_inverse=True)
            mat=np.zeros((len(ids),len(keys)))
            np.add.at(mat,(np.arange(len(ids))[:,None],inverse.reshape(-1,3)),
                      np.column_stack((np.ones_like(t),t-1,-t))*touched[ids])
            _,first=np.unique(groups[ids.ravel()],return_index=True)
            representatives=ids.ravel()[first]
            move=current[representatives]-v[representatives]
            # Drop nearly dependent constraints rather than magnify noise
            # in the thin tips of a fan. Recheck every face on the next pass.
            delta=np.linalg.lstsq(mat,-mat@move,rcond=.005)[0]
            patch=np.flatnonzero(touched&np.isin(groups,keys))
            current[patch]+=delta[np.searchsorted(keys,groups[patch])]
            continue
        # Project the offending triangles onto the signed-area constraint.
        # Moving the short altitude of a thin triangle needs much less travel
        # than averaging its offsets, which would distort the adjacent fan.
        ids=tri[bad]
        small=dot[bad]<.12*area[bad]
        normal=np.where(small[:,None],old[bad],new[bad])
        target=np.where(small,.25*area[bad]-dot[bad],2.7*np.sqrt(size[bad]*area[bad])-size[bad])
        x=current[ids]
        gradient=np.cross(x[:,[1,2,0]]-x[:,[2,0,1]],normal[:,None])
        gradient*=touched[ids,None]
        step=target/np.maximum(1.e-24,(gradient*gradient).sum((1,2)))
        corrections=(gradient*step[:,None,None]).reshape(-1,3)
        keys,inverse=np.unique(groups[ids.ravel()],return_inverse=True)
        weights=np.bincount(inverse)
        delta=np.column_stack([np.bincount(inverse,weights=a)/weights for a in corrections.T])
        patch=np.flatnonzero(touched&np.isin(groups,keys))
        current[patch]+=.92*delta[np.searchsorted(keys,groups[patch])]
    raise ValueError(f"局部修形在 {int(bad.sum())} 个三角面造成过度变形，请增大渐变范围或减小位移")


def grid_steps(piece,level):
    steps=piece.get("steps",[128,6] if "rings" in piece else [2,3])
    check(type(level)==int and 0<=level<=3,"细分等级需要 0 至 3")
    return [s*(2**level) for s in steps]
