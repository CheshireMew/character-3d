"""Orthographic inspection. The ray query and the GPU share the same camera."""
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from .camera import Camera as Camera
from .camera import shared_cameras as shared_cameras
from .validation import require

MODES = ("shaded", "flat", "normals", "clay", "studio", "anime", "projection", "anime_no_iris", "material", "wireframe", "checker")


VERTEX = """
#version 330
in vec3 point;
in vec3 normal;
uniform int mode;
uniform mat3 camera;
uniform vec3 origin;
uniform vec3 scale;
out vec3 n;
out vec3 cameraPoint;
void main() {
    cameraPoint = camera * (point - origin);
    gl_Position = vec4(cameraPoint * scale, 1.0);
    if(mode==9)gl_Position.z-=.000025;
    n = camera * normal;
}
"""
FRAGMENT = """
#version 330
in vec3 n;
in vec3 cameraPoint;
uniform vec3 color;
uniform int mode;
out vec4 pixel;
void main() {
    if (mode == 6) {
        // Screen-space triangle normal, independent of painted shading normals.
        vec3 face = normalize(cross(dFdx(cameraPoint), dFdy(cameraPoint)));
        pixel = vec4(color.r, cameraPoint.z, face.xy);
        return;
    }
    vec3 N = n / max(length(n), 0.000001);
    if (mode == 1) { pixel = vec4(color,1); return; }
    if (mode == 2) { pixel = vec4(N * 0.5 + 0.5, 1); return; }
    if (N.z < 0) N = -N;
    vec3 light = normalize(vec3(-0.38, 0.60, 0.78));
    float key = max(0.,dot(N,light));
    float rim = pow(1.0-max(0.,N.z),3.);
    vec3 reflected = vec3(0.065,0.045,0.055)*max(-N.y,0.);
    if (mode == 3) {
        // Keep shape inspection neutral, independent of the character palette.
        pixel = vec4(vec3(.48+.42*key+.055*rim),1.);
        return;
    }
    vec3 base = color;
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
        self._look = None
        self.retained = set()

    def activate(self):
        # A second Session or an independent review can create and release
        # another standalone context on this thread. Rebind before using GL
        # handles, keeping this context current until the next pass or close.
        return self.ctx.__enter__()

    def material(self):
        from .fitting.look import Look
        if self._look is None:
            self.activate()
            self._look = Look(self)
        return self._look

    def close(self):
        self.activate()
        if self._look is not None:
            self._look.close()
        if self.anime is not None:
            self.anime.close()
        self.prune(set())
        self.shader.release()
        self.screen.release()
        self.shading.release()
        self.ctx.release()

    def prune(self, keep):
        self.activate()
        for part in set(self.buffers) - set(keep) - self.retained:
            for item in self.buffers.pop(part):
                item.release()

    @contextmanager
    def batch(self, frames):
        """Reuse identical GPU geometry between the full scene and its cutaways."""
        keep = self.retained
        self.retained = keep.union(*(f.values() for f in frames))
        try:
            yield
        finally:
            self.retained = keep
            self.prune(frames[-1].values())

    def upload(self, part):
        if part not in self.buffers:
            data = self.ctx.buffer(np.c_[part.v,part.normals].astype("f4").tobytes())
            idx = self.ctx.buffer(part.f.astype("u4").tobytes())
            vao = self.ctx.vertex_array(self.shader, [(data, "3f 3f", "point", "normal")], idx)
            self.buffers[part] = (vao, data, idx)
        return self.buffers[part][0]

    @staticmethod
    def camera_uniforms(shader, cam):
        shader["camera"].write(cam.axes.T.astype("f4").tobytes())
        shader["origin"].value = tuple(cam.center)
        shader["scale"].value = tuple(np.array([1, 1, -1])/cam.half)

    def surface(self, parts, cam):
        """Visible IDs and camera-space surfaces, using the normal depth test."""
        import moderngl

        from .projection import Surface
        self.prune(parts.values())
        self.camera_uniforms(self.shader, cam)
        self.shader["mode"].value = MODES.index("projection")
        fb = self.ctx.simple_framebuffer(cam.size, components=4, dtype="f4")
        try:
            self.ctx.enable_only(moderngl.DEPTH_TEST)
            fb.use()
            fb.clear(0, 0, 0, 0, depth=1.)
            for number, part in enumerate(parts.values(), 1):
                self.sidedness(part)
                self.shader["color"].value = (float(number), 0., 0.)
                self.upload(part).render()
            raw = fb.read(components=4, dtype="f4", alignment=1)
            data = np.frombuffer(raw, np.float32).reshape(*cam.size[::-1], 4)[::-1]
            return Surface(list(parts), data, 2*cam.half[0]/cam.size[0])
        finally:
            fb.release()

    def sidedness(self, part):
        import moderngl
        if (part.origin or {}).get("single_sided"):
            self.ctx.cull_face = "back"
            self.ctx.enable(moderngl.CULL_FACE)
        else:
            self.ctx.disable(moderngl.CULL_FACE)

    def image(self, parts, cam, mode, *, eye_layers=False, contact=False):
        if mode == "checker":
            from .uv import split_corners
            prepared={n:split_corners(p)[0] for n,p in parts.items()}
            return self.material().image(prepared,cam,profiles={k:dict(checker=True) for k in parts})
        if mode == "material":
            return self.material().image(parts,cam)
        import moderngl
        from PIL import Image
        require(mode in MODES, "支持的模式为 " + "、".join(MODES))
        if mode == "projection":
            return self.surface(parts, cam).lines()
        hide_iris = mode == "anime_no_iris"
        if hide_iris:
            from .anime import check_iris
            check_iris(parts)
            mode = "anime"
        self.prune(parts.values())
        self.shader["mode"].value = MODES.index("clay" if mode=="wireframe" else mode)
        if mode == "anime" and self.anime is None:
            from .anime import Anime
            self.anime = Anime(self.ctx, SCREEN)
        anime = self.anime if mode == "anime" else None
        shader = anime.program if anime else self.shader
        self.camera_uniforms(shader, cam)
        ctx = self.ctx
        studio = (mode in ("studio", "anime") or (mode == "clay" and contact)) and not eye_layers
        size = tuple(2*x for x in cam.size) if (studio or mode=="clay") and max(cam.size) <= 2048 else cam.size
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
            fb.use()
            if eye_layers:
                fb.clear(0, 0, 0, 1, depth=1.)
            elif mode == "clay" and contact:
                fb.clear(0.945, 0.945, 0.945, 1, depth=1.)
            else:
                fb.clear(0.945, 0.943, 0.95, 1, depth=1.)
            for p in parts.values():
                self.sidedness(p)
                vao = self.upload(p)
                if anime:
                    anime.paint(ctx, p, self.buffers[p], cam, hide_iris=hide_iris, eye_layers=eye_layers)
                else:
                    self.shader["color"].value = tuple(t/255 for t in bytes.fromhex(p.color[1:]))
                    vao.render()
            if mode=="wireframe":
                self.shader["mode"].value=MODES.index(mode)
                self.shader["color"].value=(.13,.15,.22)
                ctx.wireframe=True
                try:
                    for p in parts.values():
                        self.sidedness(p)
                        self.upload(p).render()
                finally:
                    ctx.wireframe=False
            if studio:
                output.use()
                ctx.enable_only(0)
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
