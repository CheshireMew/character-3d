"""Shader shared by Form3D and the independent transparent eye sequence exporter."""
import argparse
import json
from pathlib import Path

SHADER = Path(__file__).with_name("eye.glsl").read_text(encoding="utf-8")
LIMITS = dict(tilt=(0, -25, 25), opening=(1, .35, 1.4), iris=(1, .35, 1.6),
              pupil=(1, .1, 2.2), highlights=(1, 0, 2), brow=(0, -8, 12),
              correction=(0, 0, 1), brows=(1, 0, 1), closed=(0, 0, 1))


def rgb(value):
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        raise ValueError("需要 #RRGGBB 颜色")
    return tuple(i/255 for i in bytes.fromhex(value[1:]))


def pair(values, limit):
    if len(values) != 2 or not all(type(v) in (int, float) and abs(v) <= limit for v in values):
        raise ValueError(f"需要两个绝对值不超过 {limit} 的数")
    return tuple(values)


def uniforms(params):
    if not isinstance(params, dict) or params.keys()-LIMITS.keys()-{"hue", "gaze", "lids"}:
        raise ValueError("检查眼睛参数名")
    values = []
    for name, (default, lo, hi) in LIMITS.items():
        v = params.get(name, default)
        if type(v) not in (float, int) or not lo <= v <= hi:
            raise ValueError(f"{name} 范围 {lo} 至 {hi}")
        values.append(float(v))
    lids = pair(params.get("lids", [0, 0]), 5)
    if lids[1]-lids[0] >= 18*values[1]:
        raise ValueError("上下眼睑可能相交，请降低弧度或增加 opening")
    return dict(eyeShape=tuple(values[:4]), eyeLight=tuple(values[4:8]), shut=values[8], lidBend=lids,
                eyeHue=rgb(params["hue"]) if "hue" in params else (-1., 0., 0.),
                gaze=pair(params.get("gaze", [0, 0]), 12))


VERTEX = """
#version 330
out vec2 uv;
void main() {
    uv = vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position = vec4(uv*2.-1.,0.,1.);
}
"""
FRAGMENT = "#version 330\n"+SHADER+"""
in vec2 uv;
uniform float shut;
uniform vec2 slant;
uniform float spacing;
out vec4 pixel;
void main() {
    vec2 xy=(uv-.5)*vec2(144.,72.);
    float side=xy.x<0.?-1.:1.;
    vec2 p=vec2(abs(xy.x)-spacing,xy.y);
    // Two backgrounds recover exact straight alpha even for overlapping antialiased strokes.
    vec3 dark=drawEye(vec3(0.),p,side,slant,shut);
    vec3 bright=drawEye(vec3(1.),p,side,slant,shut);
    float opacity=clamp(1.-(bright.r-dark.r),0.,1.);
    pixel=vec4(dark/max(opacity,1.e-5),opacity);
}
"""


def sequence(spec, directory):
    import moderngl
    from PIL import Image

    if spec.keys()-{"width", "params", "spacing", "frames"}:
        raise ValueError("可设置 width、params、spacing、frames")
    w = spec.get("width", 1024)
    gap = spec.get("spacing", 34)
    if type(w) is not int or not 64 <= w <= 4096 or w % 2 or not 25 <= gap <= 44:
        raise ValueError("宽度为 64 至 4096 偶数，半眼距 25 至 44")
    frames = spec.get("frames", [{}])
    if not isinstance(frames, list) or not frames:
        raise ValueError("至少一个画面")
    prepared = []
    for row in frames:
        args = {**spec.get("params", {}), **row}
        slant = pair(args.pop("slant", [0, 0]), 1)
        prepared.append(dict(slant=slant, spacing=float(gap), **uniforms(args)))
    directory = Path(directory)
    paths = [directory/f"eyes-{i+1:04}.png" for i in range(len(prepared))]
    if any(p.exists() for p in paths):
        raise FileExistsError("请使用新的序列输出目录")
    ctx = moderngl.create_standalone_context(require=330)
    try:
        shader = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        vao = ctx.vertex_array(shader, [])
        fb = ctx.simple_framebuffer((w, w//2), components=4)
        fb.use()
        directory.mkdir(parents=True, exist_ok=True)
        for path, row in zip(paths, prepared):
            for name, value in row.items():
                shader[name].value = value
            vao.render(vertices=3)
            image = Image.frombytes("RGBA", fb.size, fb.read(components=4), "raw", "RGBA", 0, -1)
            with path.open("xb") as out:
                image.save(out, "PNG")
        return dict(first=str(paths[0].resolve()), frames=len(paths), size=[w, w//2])
    finally:
        ctx.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("out", type=Path)
    arg = parser.parse_args()
    print(json.dumps(sequence(json.loads(arg.file.read_text(encoding="utf-8-sig")), arg.out)))
