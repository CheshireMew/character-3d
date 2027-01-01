"""Form3D studio colour and independent cel rendering for authored parts."""
from dataclasses import replace

import numpy as np

from .eye import SHADER, controls, rgb
from .validation import fields, require, vec


def check_iris(parts):
    custom = [p.name for p in parts.values() if "face" in (p.style or {})]
    require(custom, "程序眼睛需要 face。夜希的独立虹膜请用 static_review.hide")
    return custom


def parameters(style):
    style = style or {}
    fields(style,"base shade rim threshold face eyes lashes cheek_mm")
    for k in ("base","shade","rim"):
        if k in style:
            rgb(style[k])
    center = vec(style.get("face",[0,0,0,0,1]),5)
    if "face" in style:
        require(center[4]>0 and center[3]>=19*center[4],"眼距或缩放无效")
    else:
        require(not {"eyes","lashes","cheek_mm"}.intersection(style),"需要先设置 face")
    split, cheek = style.get("threshold",.32),style.get("cheek_mm",0.)
    require(0<=split<=1 and 0<=cheek<=20,"明暗阈值或脸颊参数越界")
    return dict(face=tuple(center[:4]),unitSize=center[4],threshold=split,cheek=cheek,**controls(style))


def styled(part, changes):
    if changes is None:
        return replace(part, style=None)
    require(isinstance(changes,dict) and changes,"样式更新不能为空")
    style = dict(part.style or {})
    for k,v in changes.items():
        if v is None:
            style.pop(k,None)
        elif k in ("eyes","lashes"):
            style[k] = {**style.get(k,{}),**v}
        else:
            style[k] = v
    parameters(style)
    return replace(part,style=style or None)


VERTEX = """
#version 330
in vec3 point,normal;
in vec2 uv;
uniform vec3 origin,scale;
uniform mat3 camera;
out vec3 N,at;
out vec2 st;
void main(){
    at=point;
    N=camera*normal;
    st=uv;
    gl_Position=vec4(camera*(point-origin)*scale,1.);
}
"""

FRAGMENT = "#version 330\n"+SHADER+"""
in vec3 N,at;
in vec2 st;
uniform vec3 color,shade,rimLight;
uniform vec4 face;
uniform float threshold,unitSize,cheek,yaw,alphaCutoff;
uniform sampler2D albedo, metalMap;
uniform bool hasBase,hasMetal,flowHair;
uniform vec2 finish;
out vec4 pixel;
void main(){
    vec3 n=N/max(length(N),.0001);
    if(n.z<0.) n=-n;
    float key=dot(n,normalize(vec3(-.45,.72,.6)));
    vec3 c;
    if(hasBase) {
        vec4 texel=texture(albedo,st);
        if(texel.a<alphaCutoff) discard;
        vec3 dyed=texel.rgb*color;
        vec2 mr=finish;
        if(hasMetal) mr*=texture(metalMap,st).bg;
        vec3 r=reflect(vec3(0.,0.,-1.),n);
        float power=mix(98.,7.,mr.y);
        float softbox=pow(max(0.,dot(r,normalize(vec3(-.6,.65,.45)))),power);
        float stripe=exp(-pow(abs(r.x+.35*r.y-.42)/(.08+.31*mr.y),2.));
        vec3 satin=dyed*(.88+.16*key);
        vec3 metal=dyed*(.44+.72*smoothstep(-.5,.55,r.y)+.74*stripe)+.65*softbox;
        c=mix(satin,metal,mr.x);
    } else {
        c=mix(shade,color,smoothstep(threshold-.04,threshold+.04,key));
        c+=rimLight*pow(1.-abs(n.z),4.);
    }
    if(face.w>0. && at.y<face.y){
        float x=at.x-face.x;
        vec2 point=vec2(abs(x)-face.w,at.z-face.z)/unitSize;
        c+=vec3(.018,-.025,-.014)*cheek*.1*exp(-dot(point+vec2(0.,19.),point+vec2(0.,19.))/200.);
        c=paintEye(c,point,sign(x),yaw);
    }
    // The alpha channel tags hair for contact shading in the opaque ink pass.
    pixel=vec4(eyePass ? eyeCoverage : c,flowHair && !eyePass ? .72 : 1.);
}
"""

INK = """
#version 330
uniform sampler2D colors, depths;
uniform vec3 extent;
in vec2 uv;
out vec4 pixel;
void main() {
    vec4 sampleColor=texture(colors,uv);
    vec3 c=sampleColor.rgb;
    bool fiber=sampleColor.a>.7 && sampleColor.a<.74;
    float z=texture(depths,uv).r;
    vec2 unit=1./vec2(textureSize(depths,0));
    float edge=0.;
    for(int i=0;i<8;++i) {
        float a=float(i)*.78539816;
        vec2 offset=unit*vec2(cos(a),sin(a))*2.;
        float next=texture(depths,uv+offset).r;
        float previous=texture(depths,uv-offset).r;
        float threshold=max(2.5,5.*extent.x*unit.x);
        // A steep, smooth surface changes depth in both directions. Only ink
        // the excess over that slope, keeping real foreground silhouettes.
        float gap=(next-z-max(z-previous,0.))*extent.z;
        edge=max(edge,next>=1. && z<1.?1.:smoothstep(threshold,threshold*2.,gap));
    }
    if(fiber){
        float occlusion=0.;
        for(int i=0;i<16;++i){
            float angle=float(i)*2.39996;
            float r=.7+float(i*i)*.052;
            vec2 d=r*vec2(cos(angle),sin(angle))/extent.xy;
            vec2 slope=(z-vec2(texture(depths,uv+d).r,texture(depths,uv-d).r))*extent.z/r;
            vec2 side=slope*inversesqrt(1.+slope*slope);
            occlusion+=max(0.,side.x+side.y-.045);
        }
        c*=max(.61,1.-occlusion/34.);
    }
    pixel=vec4(mix(c,c*vec3(.17,.11,.15)+vec3(.04,.023,.04),edge*sampleColor.a),1.);
}
"""


class Anime:
    def __init__(self, ctx, screen):
        self.textures = {}
        self.program = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.ink = ctx.program(vertex_shader=screen, fragment_shader=INK)
        self.quad = ctx.vertex_array(self.ink, [])

    def paint(self, ctx, part, buffers, cam, hide_iris=False, eye_layers=False):
        from .texture_cache import texture
        style, info = part.style or {}, part.origin or {}
        if part.texture is not None and info.get("_baked") and "_png" not in info:
            info = dict(info, _png=part.texture, _albedo=True)
        base = rgb(style.get("base",part.color))
        props = parameters(style)
        props.update(color=base,shade=rgb(style["shade"]) if "shade" in style else tuple(np.array(base)*[.71,.66,.78]),
                     rimLight=rgb(style.get("rim","#231e2d")),yaw=float(cam.axes[2,0]),
                     hideIris=hide_iris,eyePass=eye_layers,hasBase="_albedo" in info,
                     flowHair=info.get("kind") in ("hair_wall","hair_sweep"),
                     hasMetal="_mr" in info,albedo=2,metalMap=3,
                     alphaCutoff=info.get("_cutoff",.5) if info.get("alpha")=="MASK" else 0.,
                     finish=(info.get("_metal",0.),info.get("_rough",1.)))
        p = self.program
        for name,value in props.items():
            p[name].value=value
        for i,key in enumerate(("_albedo","_mr"),2):
            if key in info:
                texture(ctx,self.textures,info,key).use(i)
        _,data,idx = buffers
        attrs=[(data,"3f 3f","point","normal")]
        coords = None
        vao = None
        try:
            if part.has_uv:
                coords = ctx.buffer(np.ascontiguousarray(part.art[:,:2],dtype="f4").tobytes())
                attrs.append((coords,"2f","uv"))
            vao=ctx.vertex_array(p,attrs,idx)
            vao.render()
        finally:
            if vao is not None:
                vao.release()
            if coords is not None:
                coords.release()

    def close(self):
        for tex in self.textures.values():
            tex.release()
        self.quad.release()
        self.ink.release()
        self.program.release()
