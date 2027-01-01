"""Independent parametric eye for untextured studies. Nyxie uses real eye meshes."""
import re

from .validation import fields, require, vec


def rgb(value):
    require(isinstance(value,str) and re.fullmatch("#[a-fA-F0-9]{6}",value), "颜色需要 #RRGGBB")
    return tuple(i / 255 for i in bytes.fromhex(value[1:]))


def number(cfg, key, default, lo, hi):
    v = cfg.get(key,default)
    require(type(v) in (int,float) and lo <= v <= hi, f"{key} 范围为 {lo} 到 {hi}")
    return float(v)


def controls(style):
    eyes = style.get("eyes",{})
    lash = style.get("lashes",{})
    fields(eyes,"tilt opening roundness closed iris pupil hue gaze brow brows highlights lids correction")
    fields(lash,"reach_mm thickness drop_mm")
    diam = number(eyes,"iris",1,.2,2)
    return dict(roundness=number(eyes,"roundness",0,-.8,.8),
                arch=(number(eyes,"tilt",0,-30,30),number(eyes,"opening",1,.25,1.6),
                      number(eyes,"closed",0,0,1),number(eyes,"correction",0,0,1)),
                detail=(diam,number(eyes,"pupil",1,.1,2),number(eyes,"highlights",1,0,2)),
                brow=(number(eyes,"brow",0,-12,12),number(eyes,"brows",1,0,1)),
                gaze=tuple(vec(eyes.get("gaze",[0,0]),2)), lids=tuple(vec(eyes.get("lids",[0,0]),2)),
                pigment=rgb(eyes.get("hue","#984353")),
                lashControl=(number(lash,"reach_mm",4,.1,16),number(lash,"thickness",1,.2,3),
                             number(lash,"drop_mm",1.5,-12,12)))


# Work in a local eye coordinate frame. Independent quadratic lid arcs meet
# at two fixed corners, with a separate tapered stroke beyond the outer one.
SHADER = """
uniform vec4 arch;
uniform float roundness;
uniform vec3 detail, pigment, lashControl;
uniform vec2 lids, gaze, brow;
uniform bool hideIris, eyePass;
vec3 eyeCoverage = vec3(0.);
float inside(float d) {
    float w = max(fwidth(d)*.55,.002);
    return 1.-smoothstep(-w,w,d);
}
vec3 paintEye(vec3 skin, vec2 q, float hand, float yaw) {
    float f = (q.x+17.)/36.;
    float u = clamp(f,0.,1.);
    float belly = u*(1.-u)*4.;
    float axis = (u-.5)*36.*tan(radians(arch.x));
    float open = (1.-arch.z)*arch.y;
    float seam = axis - arch.z*belly*5.;
    // Keep both corners and the midline aperture fixed. Only redistribute
    // curvature on either side of the pupil, even during a blink.
    float lidArc = belly*(1.+roundness*(1.-belly));
    float hi = seam + open*(11.+lids.x)*lidArc*(1.26-.52*u);
    float lo = seam - open*(10.+lids.y)*lidArc*(.8+.4*u);
    float span = max(-17.-q.x,q.x-19.);
    float window = inside(max(span,max(lo-q.y,q.y-hi)))*(1.-smoothstep(.94,1.,arch.z));
    float tip = clamp((q.x-19.)/lashControl.x,0.,1.);
    float weight = lashControl.y*(.18+3.5*smoothstep(0.,.8,u))*(1.-tip);
    float path = hi+.35*weight-lashControl.z*tip*tip;
    float stroke = inside(max(abs(q.y-path)-.58*weight,max(-17.-q.x,q.x-19.-lashControl.x)));
    vec2 ray = (vec2(q.x*hand,q.y)-gaze)/vec2(10.,12.)/detail.x;
    float radius = length(ray);
    float lens = inside(radius-1.)*window;
    vec3 sclera = mix(vec3(.99,.98,1.),vec3(.66,.61,.76),smoothstep(-5.,0.,q.y-hi));
    vec3 glass = pigment*(1.05-.48*ray.y);
    glass *= 1.-.72*smoothstep(.76,1.,radius);
    glass = mix(glass,vec3(.075,.04,.105),inside(length(ray*vec2(1.7,1.))-.38*detail.y));
    glass += vec3(.92)*detail.z*inside(length(ray-vec2(-.32,.32))-.16);
    vec3 c = mix(skin,sclera,window);
    if (!hideIris) c = mix(c,glass,lens);
    float low = inside(max(span,abs(q.y-lo)-.23))*belly;
    float browPath = 16.+4.*belly+brow.x;
    float browMask = brow.y*inside(max(span,abs(q.y-browPath)-.9*belly));
    c = mix(c,vec3(.10,.055,.13),max(max(stroke,low*.7),browMask));
    float visibility = 1.-arch.w*smoothstep(.58,.9,-hand*yaw);
    eyeCoverage = vec3(window*(1.-stroke),lens*(1.-stroke),stroke)*visibility;
    return mix(skin,c,visibility);
}
"""
