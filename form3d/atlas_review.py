"""Measure shared textures directly on Form3D's unsplit corner UVs."""
import numpy as np

from .validation import fields, require


def shared_atlases(parts,groups):
    # Use the same edge continuity and pixel-space triangle tests as check-uv.
    from scripts.uv_atlas import report, islands
    require(isinstance(groups,dict) and groups,"atlases 需要有名称的图集配置")
    result={}
    for name,g in groups.items():
        fields(g,"parts pixels padding tiles reuse")
        names=g["parts"]
        require(isinstance(names,list) and names and all(n in parts for n in names)
                and len(names)==len(set(names)),"图集部件名无效或重复")
        pixels=g["pixels"]
        require(isinstance(pixels,list) and len(pixels)==2 and all(type(v) is int and v>0 for v in pixels),
                "pixels 需要实际贴图宽高")
        padding=g.get("padding",0)
        require(type(padding) in (int,float) and 0<=padding<min(pixels)/2,"图集边距无效")
        tiles=g.get("tiles",[1001])
        require(isinstance(tiles,list) and tiles and all(type(t) is int and t>=1001 for t in tiles)
                and len(tiles)==len(set(tiles)),"UDIM 图块无效或重复")
        reuse=g.get("reuse",[])
        require(isinstance(reuse,list) and all(isinstance(pair,list) and len(pair)==2 and pair[0]!=pair[1]
                and all(isinstance(s,str) for s in pair) for pair in reuse),"reuse 需要成对的部件名或岛编号")
        allowed=set(names)
        group,details={},{}
        for n in names:
            p=parts[n]
            require(p.has_uv or p.corners is not None,"图集部件没有 UV","mapping",part=n)
            uv=np.asarray(p.corners if p.corners is not None else p.art[p.f,:2],float)
            require(uv.shape==(*p.f.shape,2) and np.isfinite(uv).all(),"面角 UV 无效","mapping",part=n)
            a,b,c=p.v[p.f].transpose(1,0,2)
            area=np.linalg.norm(np.cross(b-a,c-a),axis=1)
            u,v=uv[:,1]-uv[:,0],uv[:,2]-uv[:,0]
            signed=u[:,0]*v[:,1]-u[:,1]*v[:,0]
            valid=(area>1e-12)&(abs(signed)>1e-14)
            inside=np.zeros(p.f.shape,dtype=bool)
            covered=np.zeros(len(p.f),dtype=bool)
            for tile in tiles:
                y,x=divmod(tile-1001,10)
                mask=((uv>=(x-1e-6,y-1e-6))&(uv<=(x+1+1e-6,y+1+1e-6))).all(axis=2)
                inside |= mask
                covered |= mask.all(1)
            def evidence(mask):
                return dict(count=int(mask.sum()),faces=np.flatnonzero(mask)[:8].tolist())
            details[n]=dict(degenerate=evidence(~valid),outside=evidence(~inside.all(1)),
                            cross_tile=evidence(inside.all(1)&~covered),
                            measured=int(valid.sum()),mirrored=int((signed<0).sum()))
            # Orthogonal UV axes are scaled separately for rectangular textures.
            du,dv=u*pixels,v*pixels
            determinant=abs(signed)*pixels[0]*pixels[1]
            e,f=b-a,c-a
            x=e*dv[:,1:]-f*du[:,1:]
            y=f*du[:,:1]-e*dv[:,:1]
            trace=(x*x+y*y).sum(1)[valid]
            product=(area*determinant)[valid]
            ratio=(trace+np.sqrt(np.maximum(0,trace**2-4*product**2)))/(2*product)
            details[n]["stretch_p95"]=float(np.percentile(ratio,95)) if valid.any() else None
            group[n]=(uv[valid],p.f[valid],np.flatnonzero(valid),area[valid],abs(signed[valid]))
            if any(s.startswith(n+"#") for pair in reuse for s in pair):
                allowed.update(f"{n}#{i}" for i in islands(uv[valid],p.f[valid]))
        for a,b in reuse:
            require(a in allowed and b in allowed and
                    (a.split("#")[0]!=b.split("#")[0] or "#" in a and "#" in b),
                    "复用需要两个已知的不同部件或精确的岛对","mapping",pair=[a,b])
        cfg=dict(pixels=pixels,padding=padding,tiles=tiles,reuse=reuse)
        item=report(group,cfg,.001)
        issues=(item["overlap"] or item["too_close"] or any(t["edge_violations"] for t in item["tiles"].values())
                or any(r[k]["count"] for r in details.values() for k in ("degenerate","outside","cross_tile")))
        item.update(parts=details,state="review" if issues else "measured")
        result[name]=item
    return result
