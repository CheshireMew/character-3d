"""An open lip seam in the head grid, with continuous inner wall and independent oral layers."""
import numpy as np
from .geometry import Part
from .validation import positive, require, fields
from .surfaces import strip_faces


def construct(row,v,f,origin,depth,center,w,h):
    spec=row.get("mouth",{})
    fields(spec,"width_mm height_mm smile_mm color depth_mm opening_mm teeth tongue")
    width=positive(spec.get("width_mm",w*.195),"width_mm")
    opening=positive(spec.get("height_mm",h*.004),"height_mm")
    travel=positive(spec.get("opening_mm",h*.052),"opening_mm")
    deep=positive(spec.get("depth_mm",h*.076),"depth_mm")
    require(.09*w<width<.30*w and opening+travel<h*.084,"口宽或开口超出面中区域")
    sides=origin["sides"]
    ix=np.arange(-6,7)%sides
    n=len(ix)
    u=np.linspace(-1.,1.,n)
    arch=np.sqrt(1-.993*u*u)
    bottom,top=15*sides+ix,16*sides+ix
    # Remove precisely the strip between the two lip arcs, preserving vertex ids on both sides.
    omit=np.isin(f,np.r_[bottom,top]).all(1)
    require(omit.sum()==2*(n-1),"唇缘拓扑与头部截面不符")
    origin["rings"].update(mouthLower=bottom.tolist(),mouthUpper=top.tolist())
    controls={"open":(1,0,0),"smile":(0,1,0),"round":(0,0,1)}
    original=v.copy()
    def shape(op=0,sm=0,rnd=0):
        x=width*.5*u*(1+.08*sm-.22*rnd)
        mid=-.347*h+(spec.get("smile_mm",h*.011)+sm*.013*h)*u*u
        low=mid-arch*(.5*opening+op*travel)
        high=mid+arch*(.5*opening+.06*op*travel)
        def at(z):
            return np.c_[x,depth(x,z)-.55*arch,z]
        lo,hi=at(low),at(high)
        skin=original.copy()
        for edge,base,stop,sign in ((lo,15,9,-1),(hi,16,20,1)):
            end=original[stop*sides+ix]
            for r in range(base,stop,sign):
                a=(r-base)/(stop-base)
                coord=(1-a)*edge+a*end
                coord[:,1]=depth(coord[:,0],coord[:,2])-.55*arch*(1-a)
                skin[r*sides+ix]=coord
        # The entire perimeter, including the two commissures, follows the skin.
        loops=[np.vstack((lo,hi[::-1]))]
        for amount,scale in ((.12,.99),(.58,.97),(1.,.89)):
            inner=loops[0].copy()
            inner[:,0]*=scale
            inner[:,1]+=deep*amount
            inner[:,2]+=(np.repeat([-1.,1.],n))*amount*h*.012
            loops.append(inner)
        rim=lo.copy()
        rim[:,2]-=.006*h*arch
        rim[:,1]=depth(rim[:,0],rim[:,2])-.7*arch
        layers={"head":skin,"mouth":np.vstack(loops),"lip":np.vstack([rim,lo])}
        for label,start,end,front in (("teeth",.74,.995,.21),("lowerTeeth",.016,.126,.31),("tongue",.11,.38,.45)):
            strip=[]
            for t in np.linspace(start,end,4):
                p=(lo*(1-t)+hi*t)[2:-2].copy()
                p[:,1]+=deep*(front+.10*u[2:-2]**2)
                strip.append(p)
            layers[label]=np.vstack(strip)
        return layers
    base=shape()
    variants={k:shape(*args) for k,args in controls.items()}
    def morphs(label):
        return {k:(layers[label]-base[label]).tolist() for k,layers in variants.items()}
    origin["_shapes"]=morphs("head")
    count=2*n
    idx=np.arange(4*count).reshape(4,count)
    grid=np.vstack((idx[-1,:n],idx[-1,n:][::-1]))
    wall=np.vstack((strip_faces(idx,True),strip_faces(grid,False)))
    parent=row["id"]
    parts=[Part(parent,base["head"]+center,f[~omit],row.get("color","#ffe1d5"),row.get("locked",False),origin)]
    for label,color in (("mouth",spec.get("color","#562430")),("lip","#da8b87"),
                        ("teeth",spec.get("teeth","#fff7f3")),("lowerTeeth",spec.get("teeth","#fff7f3")),
                        ("tongue",spec.get("tongue","#d57380"))):
        vertices=base[label]
        faces=wall if label=="mouth" else strip_faces(np.arange(len(vertices)).reshape(2 if label=="lip" else 4,-1),False)
        o=dict(kind="mouth",parent=parent,region=label,columns=n,_shapes=morphs(label))
        if label=="mouth":
            o["_shared"]=[dict(part=parent,pairs=np.c_[idx[0],np.r_[bottom,top[::-1]]].tolist()),
                          dict(part=parent+".lip",pairs=np.c_[np.arange(n),np.arange(n,2*n)].tolist())]
        parts.append(Part(parent+"."+label,vertices+center,faces,color,row.get("locked",False),o))
    return parts


def original_strips(row,depth,center,w,h):
    """Keep the original indices and blink/open channels of pre-cavity .f3d projects."""
    mouth=row.get("mouth",{})
    width=positive(mouth.get("width_mm",w*.195),"width_mm")
    opening=positive(mouth.get("height_mm",h*.006),"height_mm")
    u=np.tile(np.linspace(-.995,.995,33),(5,1))
    across=np.linspace(-1,1,5)[:,None]
    x=width*u*.5
    arc=np.sqrt(1-u*u)
    mid=-.347*h+mouth.get("smile_mm",h*.011)*u**2
    for label,bias,size,tone in (("mouth",0.,.5,mouth.get("color","#733940")),("lip",-.86,.4,"#da8b87")):
        def shape(z):
            return np.stack([x,depth(x,z)-.36,z],axis=2).reshape(-1,3)
        z=mid+(bias+across*size)*arc*opening
        xyz=shape(z)
        opened=shape(z+((across-1)*.5 if label=="mouth" else -1.)*h*.054*arc)
        origin=dict(kind="mouth",parent=row["id"],region=label,_shape=(opened-xyz).tolist())
        yield Part(row["id"]+"."+label,xyz+center,strip_faces(np.arange(x.size).reshape(x.shape),False),
                   tone,row.get("locked",False),origin)
