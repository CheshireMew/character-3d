"""Anime Pilot paint and silhouette passes. Camera-independent art stays with each vertex."""
from functools import lru_cache
import json
from pathlib import Path
import subprocess

import numpy as np

from .geometry import fields, positive, require, vec
from scripts.anime.eyes import SHADER, rgb, uniforms

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"/"anime"


def node(name, job, binary=False):
    proc = subprocess.run(["node", str(SCRIPTS/(name+".mts"))], timeout=300,
                          input=json.dumps(job, allow_nan=False).encode(), capture_output=True)
    require(not proc.returncode, proc.stderr.decode("utf8", "replace")[-1900:], "node")
    return proc.stdout if binary else json.loads(proc.stdout)


def validate(cfg):
    fields(cfg, "role pivot_mm unit axes bands mood closed ink strength tint sheet")
    role = cfg["role"]
    require(role in ("face", "skin", "ear", "hair", "torso", "legs", "coat", "plain"), "未知绘制部位")
    vec(cfg.get("pivot_mm", [0, 6, 1446]))
    positive(cfg.get("unit", 1.), "unit")
    if "axes" in cfg:
        basis = np.array(cfg["axes"], float)
        require(basis.shape == (3,3) and np.allclose(basis.T@basis, np.eye(3), atol=1e-5)
                and np.linalg.det(basis) > 0, "axes 需要正交旋转矩阵")
    for key in ("closed","mood","strength"):
        require(0 <= cfg.get(key, 0.) <= 1, key+" 需要 0 到 1")
    require(0 <= cfg.get("ink", 1.6) <= 8, "ink 范围 0 到 8 像素")
    if "tint" in cfg:
        vec(cfg["tint"])
    bands = cfg.get("bands", {})
    fields(bands, "crown middle low brow lock wedgesBack wedgesFront streaks")
    for name, rows in bands.items():
        short = name in ("wedgesBack","wedgesFront","streaks")
        require(role == "hair" and isinstance(rows,list) and len(rows) <= 256, "亮斑只用于发束")
        for row in rows:
            a = vec(row, 5 if short else 8)
            require((a[1] != a[3] and a[-1] > 0) if short else a[0] < a[1], "检查高光宽度和起止点")


def world(a):
    """Z up mm to Y up mm (the shader measures all its distances in mm)."""
    return np.array(a)[..., [0,2,1]]*[1,1,-1]


def art(part, cfg):
    if part.art is not None:
        return part.art
    role = cfg["role"]
    require(role not in ("hair","legs","torso","coat"), "这种材质需要专用的逐顶点绘制数据")
    p = world(part.v-vec(cfg.get("pivot_mm",[0,6,1446])))@np.array(cfg.get("axes",np.eye(3)))
    x,y,z = (p/cfg.get("unit",1.)).T
    z = z-6.
    h = y+1408.
    uv = np.column_stack((x,np.where(z<0,np.where(h<1450,0,3000),h)))
    if role == "ear":
        center = vec(part.origin["center_mm"])
        across = -(part.v[:,1]-center[1])/cfg.get("unit",1.)
        outer = part.normals[:,0]*np.sign(x)-.55*part.normals[:,1] > 0
        uv[:,0] = 300+np.where(outer,across,-45-across)
    tint = np.array(rgb((part.style or {}).get("base",part.color)))**2.2
    return np.c_[uv,np.broadcast_to([*tint,.20 if role != "plain" else .375],(len(x),4))].astype("f4")


@lru_cache(maxsize=1)
def library():
    return node("materials",{})


VERTEX = """
#version 330
uniform mat3 camera;
uniform vec3 origin,scale,cameraPosition;
uniform float uFace,uTurned,uInkWidth,pixelWidth,perspective;
in vec3 point,normal;
in vec2 uv;
in vec4 color;
out vec3 vN,vWorld;
out vec2 vArt;
out vec4 vPaint;
out float vShown;
{CHEEK}
void main(){
    vec4 at=vec4(point.x,point.z,-point.y,1.);
    vec3 n=normalize(vec3(normal.x,normal.z,-normal.y));
    vArt=uv; vPaint=color; vShown=1.;
    {BEND}
    if(uInkWidth>0.) {
        {OUTLINE}
        at.xyz+=n*clamp(pixelWidth*uInkWidth,.4,6.)*vShown;
    } else if (uFace>.5) {
        at.xyz-=uAhead*cheek(at.xyz,uv);
        at.xyz=mix(at.xyz,uMiddle,tuck(at.xyz,uv));
    }
    vN=n; vWorld=at.xyz;
    vec3 p=camera*(vec3(at.x,-at.z,at.y)-origin);
    gl_Position=vec4(p*scale,1.-p.z*perspective);
}
"""
FRAGMENT = """
#version 330
in vec3 vN,vWorld;
in vec2 vArt;
in vec4 vPaint;
in float vShown;
out vec4 pixel;
uniform vec3 cameraPosition,tint;
uniform float uInkWidth;
uniform sampler2D uMap;
uniform sampler2DShadow shadowMap;
uniform mat3 sunMatrix;
uniform vec3 sunCenter;
const vec3 uKey=normalize(vec3(.34,.86,.46)), uKeyTint=vec3(1.,.985,.97);
const vec3 uAir=vec3(1.),uDusk=vec3(1.),uAura=vec3(0.),vLamp=vec3(0.);
float gBright;
float sun(){
    vec3 p=.5+.5*(sunMatrix*(vWorld-sunCenter));
    if(any(greaterThan(abs(p-.5),vec3(.5)))) return 1.;
    vec2 d=1./vec2(textureSize(shadowMap,0)); float r=0.;
    p.z-=.0005+.0006*(1.-abs(dot(normalize(vN),uKey)));
    for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)r+=texture(shadowMap,p+vec3(vec2(x,y)*d,0.));
    return r/9.;
}
#define getShadowMask sun
{PAINT}
vec3 display(vec3 c) {
    return mix(c*12.92,1.055*pow(max(c,vec3(0.)),vec3(1./2.4))-.055,step(.0031308,c));
}
void main(){
    if(uInkWidth>0.){
        if(vShown<.30 || (vPaint.a>.845/4. && vPaint.a<.90/4.)) discard;
        vec3 ink=mix(vPaint.rgb*.06+vec3(.004,.0045,.0085),
            vPaint.rgb*vec3(.16,.07,.06)+vec3(.030,.012,.012),step(vPaint.a,.2499));
        pixel=vec4(display(ink),0.);
        return;
    }
    {LIGHT}
    pixel=vec4(display(c*tint),0.);
}
"""
PLAIN = """
vec3 decorate(vec3 base,float kind,out float drawn){ drawn=0.; return base; }
vec3 finish(vec3 c,vec3 base,float kind,float lit,vec3 n,vec3 v){return c;}
"""


def customize(src):
    # Retain nose, ear and lip curves, replacing only the eye region when requested.
    first, last = src.index("    float aside = max(0.0, uSide * side)"), src.index("vec3 drawFace(")
    return SHADER.replace("oval(", "eyeOval(")+"\nuniform float halfSpacing;\n"+src[:first]+"""
    vec3 eye = drawEye(c,vec2(half_.x-halfSpacing,at.y-1489.2),side,uSlant,uClosed);
    drawn=max(mouth,clamp(length(eye-c)*12.,0.,1.));
    return pow(eye,vec3(2.2))/mix(LIFT,LESS,drawn);
}
""" + src[last:]


class Portrait:
    def __init__(self,ctx):
        self.ctx, self.programs, self.samples, self.maps = ctx, {}, {}, {}
        self.depth = ctx.depth_texture((2048,2048))
        self.depth.repeat_x = self.depth.repeat_y = False
        self.light = ctx.framebuffer(depth_attachment=self.depth)
        self.sun = ctx.program(vertex_shader="""#version 330
        in vec3 point; uniform mat3 sunMatrix; uniform vec3 sunCenter;
        void main(){gl_Position=vec4(sunMatrix*(vec3(point.x,point.z,-point.y)-sunCenter),1.);}
        """, fragment_shader="#version 330\nvoid main(){}")

    def prepare(self, parts, upload):
        bounds=np.vstack([p.bounds for p in parts.values()])
        self.center=world((bounds.min(0)+bounds.max(0))/2)
        key=np.array([.34,.86,.46])
        key/=np.linalg.norm(key)
        u=np.cross([0,1,0],key)
        u/=np.linalg.norm(u)
        self.matrix=np.array([u,np.cross(key,u),-key])/max(1.,np.linalg.norm(np.ptp(bounds,axis=0))*.51)
        self.light.use()
        self.light.clear(depth=1)
        self.sun["sunCenter"].value=tuple(self.center)
        self.sun["sunMatrix"].write(self.matrix.T.astype("f4").tobytes())
        for part in parts.values():
            _,data,idx=upload(part)
            vao=self.ctx.vertex_array(self.sun,[(data,"3f 12x","point")],idx)
            try:
                vao.render()
            finally:
                vao.release()

    def shader(self, cfg, custom):
        role=cfg["role"]
        if role=="ear":
            role="face"
        key=(role,custom,json.dumps(cfg.get("bands",{}),sort_keys=True))
        if key not in self.programs:
            lib=library()
            vertex=VERTEX.replace("{CHEEK}",lib["CHEEK"]).replace("{OUTLINE}",lib["OUTLINE"])
            vertex=vertex.replace("{BEND}",lib["BEND"] if role=="hair" else "")
            paint=lib.get(role,PLAIN)
            if cfg.get("bands"):
                paint=node("materials",dict(bands=cfg["bands"]))
            if custom:
                paint=customize(paint)
            frag=FRAGMENT.replace("{PAINT}",paint).replace("{LIGHT}",lib["LIGHT"])
            self.programs[key]=self.ctx.program(vertex_shader=vertex,fragment_shader=frag)
        return self.programs[key]

    def sample(self, views, closed, mood):
        missing = [(v,closed,mood) for v in views if (v,closed,mood) not in self.samples]
        if missing:
            data=node("materials",dict(views=[k[0] for k in missing],closed=closed,mood=mood))
            self.samples.update(zip(missing,data))
        return self.samples[(views[0],closed,mood)]

    def draw(self,part,buffers,cam):
        import moderngl
        ctx=self.ctx
        cfg=part.style["pilot"]
        validate(cfg)
        custom=cfg["role"]=="face" and "eyes" in part.style
        p=self.shader(cfg,custom)
        _,data,idx=buffers
        axis=world(cam.axes[2])
        orient=np.asarray(cfg.get("axes",np.eye(3)))
        distance=getattr(cam,"distance",0.)
        eye=world(cam.center)+axis*(distance or 1.e6)
        pivot=world(cfg.get("pivot_mm",[0,6,1446]))
        view=(eye-pivot) if distance else axis
        view=tuple(np.round((view/np.linalg.norm(view))@orient,7))
        closed=part.style.get("eyes",{}).get("closed",cfg.get("closed",0))
        sample=self.sample([view],closed,cfg.get("mood",0))
        strength=cfg.get("strength",1.)
        params=dict(origin=tuple(cam.center), scale=tuple(np.array([1,1,-1])/cam.half),
                    cameraPosition=tuple(eye), uMiddle=tuple(pivot),
                    uAhead=tuple(orient[:,2]*cfg.get("unit",1.)),uSide=sample["side"]*strength,
                    uTurned=sample["turned"],uClosed=closed,uBehind=sample["behind"],
                    uFace=float(cfg["role"] in ("face","skin","ear")),uSlant=tuple(sample["slant"]),
                    tint=tuple(cfg.get("tint",[1,1,1])),pixelWidth=2*cam.half[0]/cam.size[0],
                    perspective=1./distance if distance else 0.,sunCenter=tuple(self.center),
                    shadowMap=3,uMap=2)
        if custom:
            params.update(uniforms(part.style["eyes"]))
            params["halfSpacing"]=part.style.get("face",[0,0,0,36.8])[3]/cfg.get("unit",1.)
        for name,value in params.items():
            if name in p:
                p[name].value=value
        p["camera"].write(cam.axes.T.astype("f4").tobytes())
        if "sunMatrix" in p:
            p["sunMatrix"].write(self.matrix.T.astype("f4").tobytes())
        if "uCurve" in p:
            p["uCurve"].write(np.array(sample["curves"][:p["uCurve"].array_length],"f4").tobytes())
        if "uMap" in p:
            from PIL import Image
            path=cfg["sheet"]
            if path not in self.maps:
                source=path
                if path.startswith("data:image/png;base64,"):
                    import base64, io
                    source=io.BytesIO(base64.b64decode(path.split(",",1)[1],validate=True))
                with Image.open(source) as im:
                    tex=ctx.texture(im.size,4,im.convert("RGBA").tobytes(),internal_format=0x8C43)
                tex.repeat_x=tex.repeat_y=False
                tex.build_mipmaps()
                self.maps[path]=tex
            self.maps[path].use(2)
        self.depth.use(3)
        packed=ctx.buffer(art(part,cfg).astype("f4",copy=False).tobytes())
        vao=None
        try:
            vao=ctx.vertex_array(p,[(data,"3f 3f","point","normal"),(packed,"2f 4f","uv","color")],idx)
            ctx.enable(moderngl.CULL_FACE)
            ctx.cull_face="back"
            p["uInkWidth"].value=0.
            vao.render()
            if cfg.get("ink",1.6)>0:
                p["uInkWidth"].value=cfg.get("ink",1.6)
                ctx.cull_face="front"
                vao.render()
        finally:
            ctx.cull_face="back"
            ctx.disable(moderngl.CULL_FACE)
            if vao is not None:
                vao.release()
            packed.release()

    def close(self):
        for ob in [*self.programs.values(),*self.maps.values(),self.sun,self.light,self.depth]:
            ob.release()
