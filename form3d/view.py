"""Orthographic inspection. The ray query and the GPU share the same camera."""
from pathlib import Path

import numpy as np

from .geometry import basis, fields, positive, require, vec


class Camera:
    def __init__(self, spec, parts):
        fields(spec, "size view center_mm width_mm")
        w, h = spec.get("size", [960, 720])
        require(all(type(k) is int and 16 <= k <= 8192 for k in (w, h)), "图片边长需在 16 至 8192 之间")
        self.size = (w, h)
        self.view = spec.get("view", "front")
        self.axes = basis(self.view)
        bounds = np.vstack([p.bounds for p in parts.values()])
        low, high = bounds.min(0), bounds.max(0)
        self.center = vec(spec.get("center_mm", (low+high)/2))
        offset = np.maximum(abs(high-self.center), abs(low-self.center))
        x, y, z = abs(self.axes) @ offset
        width = positive(spec.get("width_mm", float(max(x, y*w/h)*2.14)), "width_mm")
        self.half = np.array([width/2, width*h/(2*w), z+1.])

    def as_dict(self):
        return dict(size=list(self.size), view=self.view, center_mm=self.center.tolist(),
                    width_mm=float(self.half[0]*2))

    def probe(self, parts, pixel):
        x, y = pixel
        w, h = self.size
        require(type(x) is int and type(y) is int and 0 <= x < w and 0 <= y < h, "像素越界")
        ndc = np.array([(2*x+1)/w-1, 1-(2*y+1)/h, 1])
        origin = self.center + (ndc*self.half) @ self.axes
        hits = [hit for p in parts.values() for hit in p.hits(origin, -self.axes[2])]
        hits.sort(key=lambda h: h["distance_mm"])
        return dict(camera=self.as_dict(), pixel=pixel, first=hits[0] if hits else None, layers=hits)


VERTEX = """
#version 330
in vec3 point;
in vec3 normal;
uniform mat3 camera;
uniform vec3 origin;
uniform vec3 scale;
out vec3 n;
void main() {
    gl_Position = vec4((camera * (point - origin)) * scale, 1.0);
    n = camera * normal;
}
"""
FRAGMENT = """
#version 330
in vec3 n;
uniform vec3 color;
uniform int mode;
out vec4 pixel;
void main() {
    vec3 N = n / max(length(n), 0.000001);
    if (mode == 1) { pixel = vec4(color,1); return; }
    if (mode == 2) { pixel = vec4(N * 0.5 + 0.5, 1); return; }
    if (N.z < 0) N = -N;
    vec3 light = normalize(vec3(-0.38, 0.60, 0.78));
    float key = max(0.,dot(N,light));
    float rim = pow(1.0-max(0.,N.z),3.);
    vec3 reflected = vec3(0.065,0.045,0.055)*max(-N.y,0.);
    vec3 base = mode == 3 ? vec3(0.81,0.83,0.85) : color;
    if (mode == 4) {
        float gloss = pow(max(dot(N,normalize(vec3(-0.25,0.5,1))),0.),12.);
        pixel = vec4(color*(0.69+0.41*key+reflected)+vec3(0.095,0.087,0.14)*rim
                     + vec3(0.086,0.079,0.105)*gloss,1);
        return;
    }
    pixel = vec4(base * (vec3(0.635,0.60,0.65) + 0.41*key + reflected)
                 + vec3(0.086,0.082,0.123)*rim,1);
}
"""


SCREEN = """
#version 330
out vec2 uv;
void main(){
    uv = vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position = vec4(uv*2.-1.,0.,1.);
}
"""
SHADE = """
#version 330
uniform sampler2D colors;
uniform sampler2D depths;
uniform vec3 extent;
in vec2 uv;
out vec4 pixel;
void main(){
    float z = texture(depths,uv).r;
    vec3 c = texture(colors,uv).rgb;
    if (z>=1.) {pixel=vec4(c,1.); return;}
    // Contact shading in physical units. Opposite samples cancel a locally flat slope.
    float occlusion = 0.;
    for(int i=0;i<20;++i){
        float a = float(i)*2.39996;
        float r = 0.58+float(i*i)*0.034;
        vec2 d = r*vec2(cos(a),sin(a))/extent.xy;
        float x = (z-texture(depths,uv+d).r)*extent.z/r;
        float y = (z-texture(depths,uv-d).r)*extent.z/r;
        float m = x*inversesqrt(1.+x*x)+y*inversesqrt(1.+y*y);
        occlusion += max(0.,m-0.025);
    }
    pixel = vec4(c*max(0.5,1.-occlusion/35.),1.);
}
"""


class Renderer:
    def __init__(self):
        import moderngl
        self.ctx = moderngl.create_standalone_context(require=330)
        self.shader = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.shading = self.ctx.program(vertex_shader=SCREEN, fragment_shader=SHADE)
        self.screen = self.ctx.vertex_array(self.shading, [])
        self.buffers = {}
        self.anime = None

    def close(self):
        if self.anime is not None:
            self.anime.close()
        self.prune(set())
        self.shader.release()
        self.screen.release()
        self.shading.release()
        self.ctx.release()

    def prune(self, keep):
        for part in set(self.buffers) - set(keep):
            for item in self.buffers.pop(part):
                item.release()

    def upload(self, part):
        if part not in self.buffers:
            data = self.ctx.buffer(np.c_[part.v,part.normals].astype("f4").tobytes())
            idx = self.ctx.buffer(part.f.astype("u4").tobytes())
            vao = self.ctx.vertex_array(self.shader, [(data, "3f 3f", "point", "normal")], idx)
            self.buffers[part] = (vao, data, idx)
        return self.buffers[part][0]

    def image(self, parts, cam, mode):
        import moderngl
        from PIL import Image
        styles = ("shaded", "flat", "normals", "clay", "studio", "anime")
        require(mode in styles, "模式应为 shaded、flat、normals、clay、studio 或 anime")
        self.prune(parts.values())
        self.shader["mode"].value = styles.index(mode)
        if mode == "anime" and self.anime is None:
            from .anime import Anime
            self.anime = Anime(self.ctx, SCREEN)
        anime = self.anime if mode == "anime" else None
        shader = anime.program if anime else self.shader
        shader["camera"].write(cam.axes.T.astype("f4").tobytes())
        shader["origin"].value = tuple(cam.center)
        shader["scale"].value = tuple(np.array([1, 1, -1])/cam.half)
        ctx = self.ctx
        studio = mode in ("studio", "anime")
        size = tuple(2*x for x in cam.size) if studio and max(cam.size) <= 2048 else cam.size
        if studio:
            color, depth = ctx.texture(size, 4), ctx.depth_texture(size)
            depth.compare_func = ""
            depth.repeat_x = depth.repeat_y = False
            fb = ctx.framebuffer([color], depth)
            output = ctx.simple_framebuffer(size)
        else:
            fb = output = ctx.simple_framebuffer(size, components=4)
        try:
            ctx.enable_only(moderngl.DEPTH_TEST)
            if anime and any("pilot" in (p.style or {}) for p in parts.values()):
                if anime.pilot is None:
                    from .portrait import Portrait
                    anime.pilot = Portrait(ctx)
                def upload(part):
                    self.upload(part)
                    return self.buffers[part]
                anime.pilot.prepare(parts, upload)
            fb.use()
            fb.clear(0.945, 0.943, 0.95, 1, depth=1.)
            for p in parts.values():
                vao = self.upload(p)
                if anime:
                    anime.paint(ctx, p, self.buffers[p], cam)
                else:
                    self.shader["color"].value = tuple(t/255 for t in bytes.fromhex(p.color[1:]))
                    vao.render()
            if studio:
                output.use()
                ctx.disable(moderngl.DEPTH_TEST)
                color.use(0)
                depth.use(1)
                post = anime.ink if anime else self.shading
                post["colors"].value = 0
                post["depths"].value = 1
                post["extent"].value = tuple(cam.half*2)
                (anime.quad if anime else self.screen).render(vertices=3)
            raw = output.read(components=3, alignment=1)
            image = Image.frombytes("RGB", size, raw, "raw", "RGB", 0, -1)
            return image if size == cam.size else image.resize(cam.size, Image.Resampling.LANCZOS)
        finally:
            fb.release()
            if studio:
                output.release()
                color.release()
                depth.release()

    def render(self, parts, cam, mode, out, previous=None, markers=None, middle=None):
        target = Path(out)
        require(target.suffix.lower() == ".png", "预览路径需使用 .png")
        if previous is None:
            result = self.image(parts, cam, mode)
        else:
            from PIL import Image
            w, h = cam.size
            panes = (previous,parts) if middle is None else (previous,middle,parts)
            result = Image.new("RGB", (len(panes)*(w+4)-4, h), "#ffffff")
            for col,scene in enumerate(panes):
                result.paste(self.image(scene, cam, mode), (col*(w+4), 0))
            if markers:
                from PIL import ImageDraw
                draw = ImageDraw.Draw(result)
                for row in markers:
                    u, v, _ = (cam.axes @ (np.asarray(row["point_mm"])-cam.center))/cam.half
                    if abs(u) > 1 or abs(v) > 1:
                        continue
                    x, y = round((1+u)*w/2), round((1-v)*h/2)
                    row["pixel"] = [x, y]
                    x += w+4
                    box = (max(w+4, x-11), y-11, x+11, y+11)
                    draw.ellipse(box, outline="#ffffff", width=4)
                    draw.ellipse(box, outline="#de3647", width=2)
        with target.open("xb") as stream:
            result.save(stream, format="PNG")
        return dict(path=str(target.resolve()), camera=cam.as_dict(), mode=mode)
