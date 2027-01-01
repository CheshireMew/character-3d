"""Uncoloured review of boundaries, depth and optional structural flow lines."""

import math
from contextlib import ExitStack
from io import BytesIO

import numpy as np
from PIL import Image

from .uv import split_corners

OBJECT = {
    "vertex_shader": """#version 330
in vec3 position, norm;
in vec2 uv;
uniform vec2 center;
uniform vec2 view;
uniform float yaw;
uniform float elev;
out vec3 normal;
out vec2 st;
vec3 transform(vec3 p) {
 vec3 r=vec3(cos(yaw)*p.x+sin(yaw)*p.y,p.z,sin(yaw)*p.x-cos(yaw)*p.y);
 return vec3(r.x, r.y*cos(elev)-r.z*sin(elev), r.z*cos(elev)+r.y*sin(elev));
}
void main(){
 vec3 p=transform(position);
 gl_Position=vec4(2.*(p.xy-center)/view, -p.z/500.,1.);
 normal=transform(norm);st=uv;
}""",
    "fragment_shader": """#version 330
in vec3 normal;
in vec2 st;
uniform float id;
uniform int kind;
uniform sampler2D tex;
out vec4 object;
void main(){
 vec3 n=normalize(normal);
 float diffuse=dot(n,normalize(vec3(-.3,.6,.8)));
 float ink=0.;
 if (kind==1 || kind==5) {
   vec4 a=texture(tex,st);
   if (a.a<.43) discard;
   ink=1.-smoothstep(.05,.88,dot(a.rgb,vec3(.37,.49,.14)));
 }
 float tint=(kind==2 || kind==5) ? .83+.115*diffuse : .91+.079*diffuse;
 if(kind==3)tint=.78+.175*diffuse;
 if(kind==4)tint=.80+.066*diffuse;
 if(kind==1)tint*=1.-.89*ink;
 if(kind==5)tint*=1.-.75*ink;
 object=vec4(id, (0.5-gl_FragCoord.z)*1000.,tint,float(kind));
}
""",
}

OUTLINE = {
    "vertex_shader": """#version 330
void main(){gl_Position=vec4((gl_VertexID==1?3.:-1.),(gl_VertexID==2?3.:-1.),0.,1.);}""",
    "fragment_shader": """#version 330
uniform sampler2D data;
uniform float lens;
uniform float width;
uniform int ss;
out vec4 color;
float at(ivec2 pos){
 vec4 p=texelFetch(data,pos,0);
 float edge=0.,shadow=0.;
 for(int j=0;j<8;j++){
   float t=6.283185*(float(j)/8.);
   vec2 d=vec2(cos(t),sin(t));
   vec4 a=texelFetch(data,clamp(pos+ivec2(round(width*d)),ivec2(0),textureSize(data,0)-1),0);
   if (a.x!=p.x){
     float v=abs(a.y-p.y);
     float change=p.x<.5 || a.x<.5 ? .88 : mix(.53,.82,smoothstep(.0,7.,v));
     edge=max(edge,change);
   }else if(p.w!=1. && p.w!=0. && abs(a.y-p.y)>4.){
     edge=max(edge,.60);
   }
   for(int i=1;i<=2;i++){
    vec4 b=texelFetch(data,clamp(pos+ivec2(round((i==1?1.6:4.8)*lens*d)),ivec2(0),textureSize(data,0)-1),0);
    if(b.x!=p.x && b.x>0.)shadow+=smoothstep(.01,3.,b.y-p.y)*(1.-smoothstep(21.,54.,b.y-p.y)); 
   }
 }
 if(p.x<.5)return 1.-edge;
 return mix(p.z-.026*shadow,.082,edge);
}
void main(){
 ivec2 root=ivec2(gl_FragCoord.xy)*ss;
 float v=0.;
 for(int y=0;y<ss;y++)for(int x=0;x<ss;x++)v+=at(root+ivec2(x,y));
 color=vec4(vec3(v/(ss*ss)),1.);
}
""",
}


def contours(renderer, scene, design, views, center, extent, size):
    import moderngl as gl

    ctx = renderer.ctx
    width = 350.0
    scale = width / (extent * 1.21)
    ss = 2 if size <= 1280 else 1
    dim = (size * ss, size * ss)
    angles = {"front": 0, "three": 45, "side": 90, "back": 180, "left": -90, "crown": 0, "top": 0}
    strip = Image.new("RGB", ((size + 2) * len(views) - 2, size), "white")
    with ExitStack() as resources:

        def use(obj):
            resources.callback(obj.release)
            return obj

        prog = use(ctx.program(**OBJECT))
        post = use(ctx.program(**OUTLINE))
        vao = use(ctx.vertex_array(post, []))
        buf = use(ctx.texture(dim, 4, dtype="f4"))
        depth = use(ctx.depth_renderbuffer(dim))
        stage = use(ctx.framebuffer(color_attachments=[buf], depth_attachment=depth))
        output = use(ctx.simple_framebuffer((size, size)))
        surf = []
        white = use(ctx.texture((1, 1), 4, b"\xff" * 4))
        for i, (name, part) in enumerate(scene.items()):
            if (part.bounds[1, 2] - center[2]) * scale < -width / 2:
                continue
            p, _ = split_corners(part)
            tex = white
            kind = (
                2 if name.startswith("hair.") else 3 if name.startswith("wear.") else 4
            )
            line = (p.origin or {}).get("kind") == "flow_lines"
            if (name in ("head", "face") or line) and p.has_uv:
                file = design.get("materials", {}).get(name, {}).get("base") or (
                    p.origin or {}
                ).get("image")
                if file or p.texture is not None:
                    with Image.open(file or BytesIO(p.texture.tobytes())) as im:
                        tex = use(ctx.texture(im.size, 4, im.convert("RGBA").tobytes()))
                        tex.build_mipmaps()
                    kind = 5 if line else 1
            uv = p.art[:, :2] if kind in (1, 5) else np.zeros((len(p.v), 2))
            vertex = np.c_[(p.v - center) * scale, p.normals, uv]
            vb = use(ctx.buffer(vertex.astype("<f4").tobytes()))
            ix = use(ctx.buffer(p.f.astype("<u4").tobytes()))
            mesh = use(
                ctx.vertex_array(prog, [(vb, "3f 3f 2f", "position", "norm", "uv")], ix)
            )
            surf.append((mesh, tex, i + 1, kind))
        prog["center"].value = (0, 0)
        prog["view"].value = (width, width)
        prog["elev"].value = 0.0
        post["ss"].value = ss
        post["lens"].value = dim[0] / width
        post["width"].value = max(1.0, dim[0] / 1650.0)
        for j, view in enumerate(views):
            stage.use()
            stage.clear()
            ctx.enable_only(gl.DEPTH_TEST)
            prog["yaw"].value = math.radians(angles[view])
            prog["elev"].value = math.radians({"crown": 42, "top": 90}.get(view, 0))
            for obj, tex, identity, kind in surf:
                tex.use(0)
                prog["id"].value = identity
                prog["kind"].value = kind
                obj.render()
            ctx.disable(gl.DEPTH_TEST)
            output.use()
            output.clear()
            buf.use(0)
            vao.render(vertices=3)
            frame = Image.frombytes(
                "L",
                (size, size),
                output.read(components=1, alignment=1),
                "raw",
                "L",
                0,
                -1,
            )
            strip.paste(frame, (j * (size + 2), 0))
    return strip
