"""Cel preview with an optional view-dependent face. Geometric queries always use the unmodified mesh."""
from dataclasses import replace

import numpy as np

from scripts.anime.eyes import SHADER, rgb, uniforms
from .geometry import fields, require, vec


def parameters(style):
    style = style or {}
    fields(style, "base shade rim threshold face eyes cheek_mm pilot")
    if "pilot" in style:
        from .portrait import validate
        validate(style["pilot"])
    for key in ("base", "shade", "rim"):
        if key in style:
            rgb(style[key])
    face = vec(style.get("face", [0, 0, 0, 0, 1]), 5)
    if "face" in style:
        require(face[4] > 0 and face[3] >= 20*face[4],
                "face 依次为中线 X、面部界限 Y、眼高 Z、半眼距与缩放")
    require(not {"cheek_mm", "eyes"}.intersection(style) or "face" in style, "请先指定 face")
    threshold = style.get("threshold", .35)
    cheek = style.get("cheek_mm", 0.)
    require(0 <= threshold <= 1 and 0 <= cheek <= 20, "请检查明暗分界和脸颊收缩距离")
    return dict(face=tuple(face[:4]), unitSize=face[4], threshold=threshold,
                cheek=cheek, **uniforms(style.get("eyes", {})))


def styled(part, changes):
    if changes is None:
        return replace(part, style=None)
    require(isinstance(changes, dict) and changes, "set 需要样式字段，null 清空")
    style = dict(part.style or {})
    for k, v in changes.items():
        if v is None:
            style.pop(k, None)
        elif k in ("eyes","pilot"):
            current=style.get(k, {})
            style[k] = {**current, **v}
            if k=="pilot" and "bands" in v:
                if v["bands"] is None:
                    style[k].pop("bands")
                else:
                    style[k]["bands"]={**current.get("bands",{}),**v["bands"]}
        else:
            style[k] = v
    parameters(style)
    return replace(part, style=style or None)


VERTEX = """
#version 330
in vec3 point, normal;
uniform mat3 camera;
uniform vec3 origin, scale;
uniform vec4 face;
uniform float cheek, unitSize;
uniform vec2 slant;
out vec3 n, localPoint;
void main(){
    vec3 at=point;
    if (face.w>0. && cheek>0.) {
        float x=(point.x-face.x)*sign(slant.x)/unitSize;
        float h=(point.z-face.z)/unitSize;
        float mask=smoothstep(5.,26.,x)*(1.-smoothstep(45.,76.,x))
          *(1.-smoothstep(12.,43.,abs(h)))*smoothstep(0.,15.,(face.y-point.y)/unitSize);
        at.y+=cheek*mask*smoothstep(.31,1.,abs(slant.x));
    }
    gl_Position = vec4((camera*(at-origin))*scale,1.);
    n=camera*normal;
    localPoint=point;
}
"""
FRAGMENT = "#version 330\n"+SHADER+"""
in vec3 n, localPoint;
uniform vec3 color, shade, rimLight;
uniform vec4 face;
uniform vec2 slant;
uniform float shut, unitSize, threshold;
out vec4 pixel;
void main(){
    vec3 normal=n/max(length(n),.00001);
    float l=dot(normal,normalize(vec3(-.46,.67,.63)));
    float width=max(fwidth(l),.006);
    float bright=smoothstep(threshold-width,threshold+width,l);
    vec3 base=mix(shade,color,bright);
    vec3 c=base+rimLight*smoothstep(.78,.97,1.-abs(normal.z));
    if(face.w>0. && localPoint.y<face.y) {
        float x=localPoint.x-face.x, side=x<0.?-1.:1.;
        vec2 p=vec2(abs(x)-face.w,localPoint.z-face.z)/unitSize;
        vec3 skin=mix(color,c,smoothstep(25.,57.,abs(p.y)));
        c=drawEye(skin,p,side,slant,shut);
    }
    pixel=vec4(c,1.);
}
"""

INK = """
#version 330
uniform sampler2D colors, depths;
uniform vec3 extent;
in vec2 uv;
out vec4 pixel;
void main() {
    vec3 c=texture(colors,uv).rgb;
    float z=texture(depths,uv).r;
    vec2 unit=1./vec2(textureSize(depths,0));
    float edge=0.;
    for(int i=0;i<8;++i) {
        float a=float(i)*.78539816;
        float next=texture(depths,uv+unit*vec2(cos(a),sin(a))*2.).r;
        float threshold=max(2.5,5.*extent.x*unit.x);
        float gap=(next-z)*extent.z;
        edge=max(edge,next>=1. && z<1.?1.:smoothstep(threshold,threshold*2.,gap));
    }
    pixel=vec4(mix(c,c*vec3(.17,.11,.15)+vec3(.04,.023,.04),edge*texture(colors,uv).a),1.);
}
"""


class Anime:
    def __init__(self, ctx, screen):
        self.pilot = None
        self.program = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.ink = ctx.program(vertex_shader=screen, fragment_shader=INK)
        self.quad = ctx.vertex_array(self.ink, [])

    def paint(self, ctx, part, buffers, cam):
        style = part.style or {}
        if "pilot" in style:
            if self.pilot is None:
                from .portrait import Portrait
                self.pilot = Portrait(ctx)
            return self.pilot.draw(part, buffers, cam)
        base = rgb(style.get("base", part.color))
        shade = rgb(style["shade"]) if "shade" in style else tuple(np.array(base)*[.72, .64, .82])
        p = self.program
        for k, v in parameters(style).items():
            p[k].value = v
        p["color"].value = base
        p["shade"].value = shade
        p["rimLight"].value = rgb(style.get("rim", "#1c1924"))
        p["slant"].value = tuple(cam.axes[2, [0, 2]])
        _, data, idx = buffers
        vao = ctx.vertex_array(p, [(data, "3f 3f", "point", "normal")], idx)
        try:
            vao.render()
        finally:
            vao.release()

    def close(self):
        if self.pilot:
            self.pilot.close()
        self.quad.release()
        self.ink.release()
        self.program.release()
