"""Static inspection under a moving softbox, including the real GLB alpha channel."""
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image

from ..eye import rgb
from ..validation import require
from ..texture_cache import texture
from ..runtime_paths import settings

VS = """
#version 330
in vec3 point,normal;
in vec4 tint;
out vec4 vertexTint;
out vec3 xyz;
in vec2 texcoord;
uniform mat3 camera;
uniform vec3 origin,scale;
out vec2 st;
out vec3 n;
void main(){
    xyz=camera*(point-origin);
    gl_Position=vec4(xyz*scale,1.);
    vertexTint=tint;
    n=camera*normal;
    st=texcoord;
}
"""

# Keep the finish calculation identical across both inspection and playback.
FINISH = (Path(__file__).parents[1]/"studio/finish.mjs").read_text("utf8").split("export const finishGLSL = `",1)[1].split("`;",1)[0]
FS = """
#version 330
""" + FINISH + """
in vec4 vertexTint;
in vec3 xyz;
uniform bool painted,hasBump,hasGlow,hasAO;
uniform sampler2D ao;
uniform float bumpScale,aoStrength;
uniform vec3 glowFactor;
uniform int checker,diagnostic;
uniform sampler2D bump,glow;
uniform float cutoff;
in vec3 n;
in vec2 st;
out vec4 result;
uniform vec4 base;
uniform sampler2D art,orm,solid,previous;
uniform bool hasArt,hasOrm;
uniform vec2 factors;
uniform vec3 lamp;
uniform int layer,kind;
uniform float sheen,matte,overrideMetal;
float square(float x){return x*x;}
vec3 schlick(vec3 f,float x){return f+(1.-f)*pow(1.-clamp(x,0.,1.),5.);}
vec3 evaluate(vec3 N, vec3 L, vec3 a,float m,float r){
    // Trowbridge-Reitz distribution and height-correlated Smith visibility.
    vec3 H=normalize(L+vec3(0.,0.,1.));
    float nl=max(0.,dot(N,L)),nv=max(.015,N.z);
    float nh=clamp(dot(N,H),0.,1.),h=clamp(H.z,0.,1.);
    float k=square(square(max(r,.27)));
    float D=k/(3.14159*square(nh*nh*(k-1.)+1.));
    float G=.5/max(.001,nl*sqrt(nv*nv*(1.-k)+k)+nv*sqrt(nl*nl*(1.-k)+k));
    vec3 F=schlick(mix(vec3(.035),a,m),h);
    float fibre=(2.+1./r)*pow(max(0.,1.-nh*nh),.5/r)/6.283185;
    float vis=.25/max(.01,nl+nv-nl*nv);
    vec3 glossy=D*G*F;
    if(kind==1)glossy=mix(fibre*vis*sqrt(a)*sheen,glossy,m);
    if(kind==2)glossy*=.015;
    return nl*(glossy+(1.-m)*a*.32);
}
void main(){
    ivec2 p=ivec2(gl_FragCoord.xy);
    if(layer>0){
        if(gl_FragCoord.z>=texelFetch(solid,p,0).r)discard;
        if(layer>1 && gl_FragCoord.z<=texelFetch(previous,p,0).r+.0000004)discard;
    }
    vec4 t=hasArt?texture(art,st):vec4(1.);
    if(checker>0){
        vec2 cell=floor(st*16.);
        vec3 grid=mix(vec3(.065,.13,.23),vec3(.78,.82,.85),mod(cell.x+cell.y,2.));
        if(mod(cell.x,4.)==0.)grid*=vec3(.48,.82,1.);
        if(mod(cell.y,4.)==0.)grid*=vec3(1.,.63,.41);
        if(any(lessThan(st,vec2(0.)))||any(greaterThan(st,vec2(1.))))grid=vec3(.85,.06,.09);
        result=vec4(checker==1?grid:vec3(.32),1.);
        return;
    }
    if(painted)t*=vec4(pow(max(vertexTint.rgb,vec3(0.)),vec3(1./2.2)),vertexTint.a);
    if(t.a*base.a<cutoff) discard;
    vec3 a=pow(t.rgb,vec3(2.2))*base.rgb;
    float alpha=layer>0?t.a*base.a:1.;
    if(alpha<.005) discard;
    if(diagnostic==1){result=vec4(a*alpha,alpha);return;}
    vec2 mr=factors*(hasOrm?texture(orm,st).bg:vec2(1.));
    float m=overrideMetal<0.?mr.x:overrideMetal;
    float r=clamp(matte<0.?mr.y:matte,.11,1.);
    vec3 N=normalize(n);if(N.z<0.)N=-N;
    if(hasBump){
        vec3 a1=dFdx(xyz),a2=dFdy(xyz);
        vec2 b1=dFdx(st),b2=dFdy(st);
        float det=b1.x*b2.y-b2.x*b1.y;
        if(abs(det)>.00000000001){
            vec3 T=normalize((a1*b2.y-a2*b1.y)*sign(det));
            T=normalize(T-N*dot(T,N));
            vec3 B=normalize(cross(N,T))*sign(det);
            vec3 sampled=2.*texture(bump,st).xyz-1.;
            sampled.xy*=bumpScale;
            N=normalize(mat3(T,B,N)*sampled);
        }
    }
    vec3 R=reflect(vec3(0.,0.,-1.),N);
    if(diagnostic==2){
        float diffuse=.63+.32*(1.05*max(0.,dot(N,lamp))+.30*max(0.,dot(N,normalize(vec3(.68,.24,.63)))));
        result=vec4(a*diffuse*alpha,alpha);return;
    }
    // A neutral studio with large window, negative fill and a narrow rim.
    float sky=.21+.74*smoothstep(-.6,.56,R.y);
    float window=smoothstep(.75-.3*r,.85+.1*r,dot(R,normalize(lamp+vec3(.08,.1,.05))));
    float strip=1.-smoothstep(.035,.07+.27*r,abs(R.x+.57+.16*R.y));
    float card=1.-.87*(1.-smoothstep(.09,.12+.29*r,abs(R.y+.35*R.x+.06)));
    vec3 env=mix(a,vec3(1.),.15*pow(1.-max(N.z,.0),4.))*
        (sky*card+window*(1.-r)*1.05+strip*1.06);
    vec3 c=mix(a*(kind==2?.78:.63),env,m);
    if(hasAO)c*=mix(1.,texture(ao,st).r,aoStrength);
    c+=evaluate(N,lamp,a,m,r)*1.05;
    c+=evaluate(N,normalize(vec3(.68,.24,.63)),a,m,r)*.30;
    // Compress bright reflections without darkening black cloth.
    c+=glowFactor*(hasGlow?pow(texture(glow,st).rgb,vec3(2.2)):vec3(1.));
    c=f3dFinish(c,a,N);
    vec3 excess=max(c-.70,0.);
    c=min(c,vec3(.70))+excess/(1.+excess/.30);
    result=vec4(c*alpha,alpha);
}
"""

CLOTH = {"NX_Train","NX_Lining","NX_ShortSkirt","NX_Chiffon","NX_Ruffles","NX_Coat","NX_Lace","NX_Cuffs","NX_Hosiery"}
PAINT = {"NX_Face","NX_Eyes","NX_Lids","NX_Iris.L","NX_Iris.R","NX_Mouth","NX_Body","NX_Hands","NX_Hair","NX_Ears"}


class Look:
    def __init__(self, renderer):
        self.r = renderer
        self.program = renderer.ctx.program(vertex_shader=VS,fragment_shader=FS)
        self.textures = {}

    def close(self):
        for tex in self.textures.values():
            tex.release()
        self.program.release()

    def draw(self,parts,profiles,fold_colors):
        ctx=self.r.ctx
        p=self.program
        for name,part in parts.items():
            self.r.sidedness(part)
            self.r.upload(part)
            _,data,idx=self.r.buffers[part]
            info=part.origin or {}
            design=profiles.get(name,{})
            unlit="KHR_materials_unlit" in info.get("_material",{}).get("extensions",{})
            p["diagnostic"].value={"unlit":1,"diffuse":2}.get(design.get("diagnostic"),int(unlit))
            p["checker"].value=(1 if part.has_uv else 2) if design.get("checker") else 0
            cloth=name in CLOTH or (("opacity" in info or "fold_shade" in info)
                                   and info.get("kind") in ("wrap","sewing"))
            family=design.get("type","cloth" if cloth else "paint" if name in PAINT or info.get("_illustrated") else "surface")
            require(family in ("cloth","paint","surface"),"材质类别无效")
            p["kind"].value={"cloth":1,"paint":2,"surface":0}[family]
            p["sheen"].value=float(design.get("sheen",.25))
            p["matte"].value=float(design.get("roughness",-1))
            p["overrideMetal"].value=float(design.get("metallic",-1))
            art=part.art
            if info.get("fold_shade"):
                art=fold_colors[part]
            use_vertex=art is not None and (info.get("kind")!="studio" or info.get("_vertex_colors",False))
            p["painted"].value=use_vertex
            color=(part.style or {}).get("base",part.color)
            base=tuple(part.art[0,2:6]) if part.art is not None and not use_vertex else (*np.power(rgb(color),2.2),1.)
            tint=info.get("_color",base)
            p["base"].value=(*tint[:3],tint[3]*info.get("opacity",1.))
            p["cutoff"].value=info.get("_cutoff",info.get("_material",{}).get("alphaCutoff",.5)) if info.get("alpha")=="MASK" else 0.
            p["factors"].value=(info.get("_metal",0.),info.get("_rough",.75))
            mat=info.get("_material",{})
            effect=info.get("_finish",mat.get("extras",{}).get("form3dFinish",{}))
            p["f3dKind"].value={ "skin":1,"hair":2,"metal":3,"cloth":4 }.get(effect.get("kind"),0)
            p["f3dTint"].value=tuple(effect.get("color",[1,1,1]))
            p["f3dParams"].value=(effect.get("strength",.25),effect.get("width",.12),effect.get("level",.42))
            p["bumpScale"].value=info.get("_normal_scale",mat.get("normalTexture",{}).get("scale",1.))
            p["aoStrength"].value=info.get("_occlusion_strength",mat.get("occlusionTexture",{}).get("strength",1.))
            default_glow=[1.]*3 if "_emissive" in info.get("_maps",{}) else [0.]*3
            p["glowFactor"].value=tuple(info.get("_emissive_factor",mat.get("emissiveFactor",default_glow)))
            for i,(key,slot,on) in enumerate((("_albedo","art","hasArt"),("_mr","orm","hasOrm"),
                                               ("_normal","bump","hasBump"),("_emissive","glow","hasGlow"),
                                               ("_occlusion","ao","hasAO")),2):
                enabled=key in info and not design.get("checker")
                p[on].value=enabled
                p[slot].value=i
                if enabled:
                    texture(ctx,self.textures,info,key).use(i)
            attrs=[(data,"3f 3f","point","normal")]
            uv=vao=None
            try:
                if art is not None:
                    uv=ctx.buffer(np.ascontiguousarray(art,dtype="f4").tobytes())
                    attrs.append((uv,"2f 4f","texcoord","tint"))
                vao=ctx.vertex_array(p,attrs,idx)
                vao.render()
            finally:
                if vao is not None: vao.release()
                if uv is not None: uv.release()

    def image(self,parts,cam,light=-.62,profiles=None,samples=2):
        """Peel transparent layers in depth order. Accumulate in linear light."""
        import moderngl
        ctx=self.r.activate()
        w,h=size=tuple(samples*x for x in cam.size)
        require(w*h<=10_000_000,"材质预览请缩小取景尺寸")
        p=self.program
        profiles=profiles or {}
        require(set(profiles)<=parts.keys(),"材质覆盖包含未选中的部件")
        self.r.camera_uniforms(p,cam)
        direction=np.array([light,.52,.77] if np.isscalar(light) else light,float)
        require(direction.shape==(3,) and np.linalg.norm(direction)>0,"光源方向无效")
        p["lamp"].value=tuple(direction/np.linalg.norm(direction))
        p["solid"].value=0
        p["previous"].value=1
        from ..tailoring import cloth_colors
        fold_colors={}
        for part in parts.values():
            if (part.origin or {}).get("fold_shade"):
                art=np.ones((len(part.v),6),"f4") if part.art is None else part.art.copy()
                art[:,2:]*=cloth_colors(part)
                fold_colors[part]=art
        blend={k:v for k,v in parts.items() if (v.origin or {}).get("alpha",
               "BLEND" if (v.origin or {}).get("opacity",1.)<1 else "OPAQUE")=="BLEND"}
        opaque={k:v for k,v in parts.items() if k not in blend}
        keep=[]
        def track(resource):
            keep.append(resource)
            return resource
        with self.r.batch([parts]):
            try:
                ctx.enable_only(moderngl.DEPTH_TEST)
                color=track(ctx.texture(size,4,dtype="f2"))
                depths=[track(ctx.depth_texture(size)) for _ in range(3 if blend else 1)]
                for tex in depths: tex.compare_func=""
                frames=[track(ctx.framebuffer([color],d)) for d in depths]
                for layer in range(7 if blend else 1):
                    slot=0 if not layer else 2-layer%2
                    fb=frames[slot]
                    fb.use()
                    if layer:
                        depths[0].use(0)
                        depths[3-slot].use(1)
                        fb.clear(0,0,0,0,depth=1)
                    else:
                        fb.clear(.876,.872,.895,1.,depth=1)
                    p["layer"].value=layer
                    self.draw(blend if layer else opaque,profiles,fold_colors)
                    a=np.frombuffer(fb.read(components=4,dtype="f4"),np.float32).reshape(h,w,4)
                    if not layer:
                        background=a[:,:,:3]
                        front=np.zeros_like(background)
                        trans=np.ones((h,w,1),dtype="f4")
                    else:
                        if not np.any(a[:,:,3]): break
                        front+=trans*a[:,:,:3]
                        trans*=1.-a[:,:,3:4]
                linear=(front+background*trans)[::-1]
                if samples!=1:
                    linear=linear.reshape(cam.size[1],samples,cam.size[0],samples,3).mean((1,3))
                return Image.fromarray(np.rint(np.power(np.clip(linear,0,1),1/2.2)*255).astype("uint8"))
            finally:
                for resource in reversed(keep):
                    resource.release()


def reel(db,renderer,q):
    """Static pose and moving light. No rig or animation clip is evaluated."""
    from ..camera import Camera
    from .report import grid
    rev=q.get("rev",db.head)
    parts=db.visual(rev)
    out=Path(q["out"]).resolve()
    ff=settings().get("ffmpeg") or shutil.which("ffmpeg")
    require(ff and out.suffix.lower()==".mp4" and not out.exists(),"需要 FFmpeg 和新 MP4 路径")
    samples=q.get("frames",48)
    require(type(samples) is int and 12<=samples<=240,"请指定 12 到 240 帧")
    panels=[]
    for shot in q["shots"]:
        group={k:parts[k] for k in shot["only"]}
        cam=Camera(shot["camera"],group)
        panels.append((shot["label"],group,cam,shot.get("materials",{})))
    require(1<=len(panels)<=8 and len({cam.size for _,_,cam,_ in panels})==1,"请给出等尺寸的固定机位")
    labels=[r[0] for r in panels]
    title=q.get("title","固定模型 · 灯光检查")
    with renderer.batch([g for _,g,_,_ in panels]):
        return encode_reel(renderer,panels,ff,out,rev,samples,title,labels)


def encode_reel(renderer,panels,ff,out,rev,samples,title,labels):
    from .report import grid
    look=renderer.material()
    proc=None
    stats=[]
    try:
        for i,phase in enumerate(np.linspace(0,2*np.pi,samples,endpoint=False)):
            value=-1.18*np.cos(phase)
            images=[look.image(g,c,value,style,samples=1) for _,g,c,style in panels]
            stats.append([float(np.asarray(im).mean()) for im in images])
            frame=grid([images],labels,[title])
            if not proc:
                w,h=frame.size
                proc=subprocess.Popen([ff,"-v","error","-nostdin","-n","-f","rawvideo","-pix_fmt","rgb24",
                    "-s",f"{w}x{h}","-r","24","-i","-","-an","-vf","pad=ceil(iw/2)*2:ceil(ih/2)*2",
                    "-c:v","libx264","-crf","16","-preset","fast","-pix_fmt","yuv420p","-movflags","+faststart",str(out)],
                    stdin=subprocess.PIPE)
            proc.stdin.write(frame.tobytes())
    finally:
        if proc:
            proc.stdin.close()
            code=proc.wait()
            require(code==0,"FFmpeg 输出失败")
    return dict(rev=rev,path=str(out),frames=samples,panels=labels,
                brightness_range=np.ptp(stats,axis=0).round(3).tolist())
