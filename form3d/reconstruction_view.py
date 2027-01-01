"""Render the same static mesh set from each atlas camera, on a standalone GL context."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import moderngl as gl
import numpy as np
from PIL import Image

from .geometry import basis
from .glb_accessors import BufferData
from .glb_space import from_world, millimeters


@dataclass
class Mesh:
    key: str
    v: np.ndarray
    f: np.ndarray
    normal: np.ndarray
    uv: np.ndarray
    color: np.ndarray
    kind: int = 0
    texture: int = -1
    phase: float = 0.0


def studio(filename):
    """Select bind-pose facial parts, cat ears, neck and collar. Never load NX_Hair."""
    parts = []
    textures = {}
    with Path(filename).open("rb") as src:
        reader = BufferData.from_stream(src)
        doc, view, read = reader.d, reader.bytes, reader.array

        for m in doc["meshes"]:
            name = m.get("name")
            if name not in (
                "NX_Face",
                "NX_Eyes",
                "NX_Lids",
                "NX_Mouth",
                "NX_Ears",
                "NX_Body",
                "NX_Coat",
            ):
                continue
            prim = m["primitives"][0]
            attr = prim["attributes"]
            v = millimeters(read(attr['POSITION']))
            if name == "NX_Ears":
                v[:, 0] = 0.90 * v[:, 0] - np.sign(v[:, 0]) * 5.5
                v[:, 2] -= 22.0
            normal = from_world(read(attr['NORMAL']))
            uv = read(attr["TEXCOORD_0"])
            faces = read(prim["indices"]).reshape(-1, 3)
            # Keep the part of the wardrobe visible below the chin.
            faces = faces[v[faces, 2].max(1) > 1290]
            if not len(faces):
                continue
            ids, remap = np.unique(faces.ravel(), return_inverse=True)
            mat = doc["materials"][prim["material"]]["pbrMetallicRoughness"]
            tex = doc["textures"][mat["baseColorTexture"]["index"]]["source"]
            if tex not in textures:
                entry = doc["images"][tex]
                textures[tex] = (entry["mimeType"], view(entry["bufferView"]))
            group = 2 if name == "NX_Face" else 3 if name in ("NX_Lids", "NX_Mouth", "NX_Eyes") else 4
            parts.append(
                Mesh(
                    name,
                    v[ids],
                    remap.reshape(-1, 3),
                    normal[ids],
                    uv[ids],
                    np.ones((len(ids), 3)),
                    group,
                    tex,
                )
            )
    return parts, textures


VERT = """#version 330
in vec3 position,normal,color;
in vec2 coord;
uniform mat3 eye;
uniform vec3 center;
uniform vec3 framing;
out vec3 N,C,W;
out vec2 st;
void main(){
    W=position-center;
    vec3 q=eye*W;
    gl_Position=vec4(q.xy*framing.z+framing.xy,-q.z/410.,1.);
    N=eye*normal; C=color; st=coord;
}"""
FRAG = """#version 330
in vec3 N,C,W;
in vec2 st;
uniform float seed,number;
uniform int kind;
uniform sampler2D albedo;
layout(location=0)out vec4 rgba;
layout(location=1)out float id;
void main(){
 vec3 n=normalize(N);
 if(n.z<0.) n=-n;
 float key=dot(n,normalize(vec3(-.46,.79,.50)));
 float edge=pow(1.-clamp(n.z,0.,1.),3.);
 float hemi=clamp(.5+.5*n.y,0.,1.);
 vec3 c;
 if(kind==7){
    // Depth-only fitting head for the empty face in hairstyle studies.
    rgba=vec4(1.);id=-1.;return;
 }else if(kind>=2 && kind<=4){
    c=texture(albedo,st).rgb;
    float power=kind==4?.73+.19*hemi+.16*max(key,0.):.94+.075*key+.048*hemi;
    c*=power;
    if(kind==2) c+=vec3(.026,.008,.003)*edge;
    if(kind==3)c=texture(albedo,st).rgb*1.035;
 }else if(kind==6){
    float u=st.x,v=st.y;
    float t=u+.022*sin(seed+6.*v)+.011*cos(12.*v+seed);
    float line=.5+.5*cos(34.*t+seed+sin(9.*v));
    float fine=sin(t*148.+seed)*.013+sin(t*87.-seed)*.013;
    float plume=pow(1.-min(1.,abs(u)),.38);
    float keylit=clamp(.54+.27*hemi+.30*key+.12*plume+.06*line+fine,.35,1.35);
    c=C*keylit+vec3(.045,.04,.08)*edge;
    float band=(W.z-54.)/18.-.55*sin(4.*t+seed)-.24*sin(t*13.+seed)+.56*n.y;
    float shine=exp(-band*band)*(.48+.52*plume);
    float ink=smoothstep(.935,.999,abs(u));
    c+=vec3(.31,.25,.36)*shine*(.30+.62*key+.26*line+.35*pow(line,7.));
    c+=vec3(.16,.12,.23)*pow(max(0.,dot(n,normalize(vec3(-.33,.69,.65)))),18.)*(.70+.3*line);
    c+=vec3(.13,.14,.21)*smoothstep(.74,.99,v)*(.52+.48*line);
    c*=1.-.35*ink;
 }else if(kind==1){
    float u=st.x,v=st.y;
    float t=u+.019*sin(5.*v+seed)+.014*cos(v*6.1+3.*seed);
    float fine=sin(93.*t+seed)*.012+sin(49.*t)*.011+sin(155.*t)*.008;
    float line=smoothstep(.68,.95,sin(18.*t+sin(seed)*3.3));
    float sweep=.6+.4*cos(5.*t+seed);
    float raised=(W.z-60.)/21.+n.y*.70-.37*sweep+.10*sin(11.*u+seed);
    float hi=exp(-pow(abs(raised),2.));
    float lit=pow(max(0.,dot(n,normalize(vec3(-.4,.3,1.)))),4.);
    float sheen=1.-smoothstep(.0,.50,abs(raised));
    float streak=pow(max(0.,cos(t*14.+seed)),14.);
    float band=smoothstep(.32,.47,key);
    float ink=pow(clamp(abs(u),0.,1.),6.);
    float root=smoothstep(.0,.25,v);
    float tint=.84+.13*root+.16*hemi+.12*key+.055*band+fine+.016*line-.085*ink;
    c=C*tint*vec3(.88,.91,.94)+vec3(.145,.127,.21)*edge;
    c+=vec3(.158,.134,.21)*(.08+.72*lit)*sheen*(.45+.52*streak+.23*line);
    c+=vec3(.14,.096,.16)*streak*(.25+.70*hi)*smoothstep(.10,.33,v)*(1.-smoothstep(.74,1.,v));
    c+=vec3(.25,.217,.31)*hi*(.21+.40*sweep+.28*line)*(.3+.7*max(0.,key));
    c+=vec3(.12,.095,.17)*pow(max(0.,dot(n,normalize(vec3(-.38,.45,1.)))),10.)*(.4+.6*line);
    c+=smoothstep(.54,.99,v)*vec3(.10,.068,.15);
    c+=vec3(.144,.117,.19)*smoothstep(.77,.85,u)*(1.-smoothstep(.87,.94,u))*sin(v*3.14);
 }else{
    c=C*(.79+.23*hemi+.13*key)+.043*edge;
    if(kind==5)c+=.34*pow(max(0.,dot(n,normalize(vec3(-.4,.42,1.)))),12.);
 }
 rgba=vec4(c,1.);id=number;
}"""
QUAD = """#version 330
out vec2 uv;
void main(){
 uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
 gl_Position=vec4(uv*2.-1.,0.,1.);
}"""
SCREEN = """#version 330
uniform sampler2D colors,depths,ids;
uniform float ppm;
uniform bool matte;
uniform bool inkStudy;
in vec2 uv;
out vec4 color;
void main(){
 vec3 c=texture(colors,uv).rgb;
 float depth=texture(depths,uv).r;
 vec2 pixel=1./vec2(textureSize(colors,0));
 float own=texture(ids,uv).r;
 if(own<0.){color=vec4(1.);return;}
 if(inkStudy){
    float ink=0.;
    for(int i=0;i<12;i++){
       float a=float(i)*2.39996;
       vec2 dir=vec2(cos(a),sin(a));
       vec2 s=uv+dir*pixel*max(1.,ppm*.72);
       float other=texture(ids,s).r;
       if(own>0. && other<=0.) ink=1.;
       if(own>0. && other>0. && other!=own){
          float dz=(texture(depths,s).r-depth)*820.;
          if(dz>=0.) ink=max(ink,.65+.35*smoothstep(.0,2.,dz));
       }
    }
    color=vec4(vec3(1.-.96*ink),1.);
    return;
 }
 float outline=0.,occl=0.;
 for(int i=0;i<12;i++){
    float angle=float(i)*2.39996;
    vec2 dir=vec2(cos(angle),sin(angle));
    vec2 s=uv+dir*pixel*ppm*.46;
    float other=texture(ids,s).r;
    float dz=(depth-texture(depths,s).r)*820.;
    if(other>=0. && other!=own && dz>.09) outline=max(outline,smoothstep(.10,2.4,dz));
    float r=.75+float(i*i)*.086;
    float zA=(depth-texture(depths,uv+dir*r*ppm*pixel).r)*820./r;
    float zB=(depth-texture(depths,uv-dir*r*ppm*pixel).r)*820./r;
    occl+=max(0.,zA*inversesqrt(1.+zA*zA)+zB*inversesqrt(1.+zB*zB)-.06);
 }
 if(depth>=1.) c=matte ? vec3(1.) : vec3(.996,.993,.999)-.028*length(uv-.5);
 else c*=1.-min(.48,occl*.040);
 vec3 ink=own==0.?vec3(.26,.193,.34):vec3(.126,.076,.197);
 c=mix(c,ink,(own==0.?.83:.62)*outline);
 color=vec4(c,1.);
}"""


class Painter:
    def __init__(self, parts, textures, center, n):
        self.ctx = ctx = gl.create_standalone_context(require=330)
        self.n = n
        self.center = center
        self.records = []
        self.images = {}
        self.prog = g = ctx.program(vertex_shader=VERT, fragment_shader=FRAG)
        self.screen = h = ctx.program(vertex_shader=QUAD, fragment_shader=SCREEN)
        self.blit = ctx.vertex_array(h, [])
        self.rgb = ctx.texture((n, n), 4)
        self.idx = ctx.texture((n, n), 1, dtype="f4")
        self.depth = ctx.depth_texture((n, n))
        self.depth.compare_func = ""
        for tex in (self.idx, self.depth, self.rgb):
            tex.filter = (gl.NEAREST, gl.NEAREST)
            tex.repeat_x = tex.repeat_y = False
        self.zbuf = ctx.framebuffer([self.rgb, self.idx], self.depth)
        self.result = ctx.simple_framebuffer((n, n))
        for k, (mime, data) in textures.items():
            image = Image.open(BytesIO(data)).convert("RGB")
            tex = ctx.texture(image.size, 3, image.tobytes(), alignment=1)
            tex.build_mipmaps()
            self.images[k] = tex
        for m in parts:
            buf = ctx.buffer(np.c_[m.v, m.normal, m.color, m.uv].astype("f4").tobytes())
            idx = ctx.buffer(np.asarray(m.f, dtype="u4").tobytes())
            vao = ctx.vertex_array(g, [(buf, "3f 3f 3f 2f", "position", "normal", "color", "coord")], idx)
            self.records.append((m, vao))
        h["colors"] = 0
        h["depths"] = 1
        h["ids"] = 2
        h["matte"] = any(m.kind == 7 for m in parts)

    def draw(self, cam, *, ink=False):
        self.screen["inkStudy"] = ink
        angle, cx, cy, scale = cam
        self.zbuf.use()
        self.zbuf.clear()
        self.ctx.enable_only(gl.DEPTH_TEST)
        g = self.prog
        g["eye"].write(basis(angle).T.astype("f4").tobytes())
        g["center"] = tuple(self.center)
        g["framing"] = (cx / 627.0 - 1, 1 - cy / 627.0, scale / 627.0)
        for i, (m, vao) in enumerate(self.records):
            if m.texture >= 0:
                self.images[m.texture].use(0)
            g["kind"] = m.kind
            g["number"] = float(i + 1)
            g["seed"] = m.phase
            if m.key == "NX_Face":
                self.ctx.enable(gl.CULL_FACE)
            vao.render()
            self.ctx.disable(gl.CULL_FACE)
        self.result.use()
        self.ctx.disable(gl.DEPTH_TEST)
        self.rgb.use(0)
        self.depth.use(1)
        self.idx.use(2)
        self.screen["ppm"] = scale * self.n / 1254
        self.blit.render(vertices=3)
        return Image.frombytes("RGB", (self.n, self.n), self.result.read(alignment=1)).transpose(
            Image.Transpose.FLIP_TOP_BOTTOM
        )

    def close(self):
        self.ctx.release()
