"""Full WebGL playback, wall-clock timing and deterministic surface checks for Nyxie."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import threading
import numpy as np
from .studio import environment, registry as reg

WORK = reg.ROOT / "artifacts/.temp/form3d/live-fit"
HTML = b"""<!doctype html><meta charset="utf-8"><canvas></canvas>
<script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module" src="/fit-reel.mjs"></script>"""


class Audit:
    def __init__(self):
        self.measures = []

    def setup(self, data):
        self.sizes, self.pairs = data["sizes"], data["pairs"]

    def topology(self, raw):
        self.meshes = []
        offset = 0
        for _, length in self.sizes:
            self.meshes.append(np.frombuffer(raw, "<i4", length, offset).reshape(-1, 3).astype(np.int64))
            offset += length*4
        assert offset == len(raw)

    def frame(self, n, raw):
        from igl.copyleft.cgal import intersect_other
        assert n == len(self.measures)
        verts, offset = [], 0
        for count, _ in self.sizes:
            verts.append(np.frombuffer(raw, "<f8", count*3, offset).reshape(-1, 3))
            offset += count*24
        stats = np.frombuffer(raw, "<f8", offset=offset).reshape(len(self.pairs), 5)
        pairs = []
        for item in self.pairs:
            a, b = item["a"], item["b"]
            hits = intersect_other(verts[a], self.meshes[a], verts[b], self.meshes[b], detect_only=True)[0]
            pairs.append(len(hits))
        self.measures.append(np.column_stack((stats, pairs)))

    def result(self):
        if not self.measures:
            return
        values = np.stack(self.measures)
        for item, (peak, cap, step, accel, reversal, pairs) in zip(self.pairs, values.transpose(1, 2, 0)):
            hit = np.flatnonzero(pairs).tolist()
            print(item["id"], json.dumps(dict(pairs=int(sum(pairs)), frames=len(hit), at=hit[:14],
                  worst=int(pairs.argmax()), peak=round(max(peak), 3), limited=int(sum(cap)),
                  step=round(max(step), 3), acceleration=round(max(accel), 3),
                  spike=int(accel.argmax()), p95=round(np.percentile(accel, 95), 3),
                  reversal=round(max(reversal), 3), reversal95=round(np.percentile(reversal, 95), 3))))
        print("audited", len(values), "frames,", int(values[:, :, -1].sum()), "intersections", flush=True)


def run(kind, args):
    config = reg.settings()
    env = environment(dict(character="nyxie", version="Fusion10-Lite-R1"))
    exe = env.get("FORM3D_WEBGL") or env.get("NYXIE_WEBGL") or config["headless"]
    env.update(TEMP=str(WORK), TMP=str(WORK), TMPDIR=str(WORK))
    modules = Path(config["modules"]) / "node_modules"
    recipe = json.loads((reg.CODE.parent / "examples" / f"nyxie-playback-{kind}.json").read_text("utf8"))
    model = (reg.ROOT / recipe["source"]).resolve(strict=True)
    spec = dict(size=[1280, 720], follow=recipe["follow"], fps=args.fps, time=not args.audit_only,
                stills=args.stills, video=args.video)
    tag = kind
    if args.layers:
        tag += "-layers"
        mapping = reg.CODE.parent / "examples" / f"nyxie-layers-{kind}.json"
        spec.update(layers=True, seconds=args.seconds, **json.loads(mapping.read_text("utf8")))
    if args.take:
        tag += "-" + args.take
    audit = Audit()
    finished = threading.Event()
    errors = []
    vid = None
    rendered = 0
    frame_lock = threading.Lock()
    if args.video:
        path = WORK / (f"{tag}.mp4" if args.layers else f"{tag}-reel.mp4")
        if path.exists():
            raise FileExistsError(path)
        vid = subprocess.Popen([config["ffmpeg"], "-n", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "mjpeg",
              "-framerate", str(args.fps), "-i", "-", "-an", "-vcodec", "libx264", "-crf", "16", "-pix_fmt",
              "yuv420p", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE,
              env=env, creationflags=subprocess.CREATE_NO_WINDOW)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def handle(self):
            try:
                super().handle()
            except (ConnectionResetError, ConnectionAbortedError):
                # Terminating the renderer also closes idle keep-alive sockets.
                if not finished.is_set():
                    raise

        def log_message(self, *a):
            pass

        def reply(self, content, mime, length=None):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content) if length is None else length))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if length is None:
                self.wfile.write(content)
            else:
                shutil.copyfileobj(content, self.wfile, 1024*1024)

        def do_GET(self):
            path = self.path[1:]
            if not path:
                return self.reply(HTML, "text/html")
            if path == "spec":
                return self.reply(json.dumps(spec).encode(), "application/json")
            if path == "actor.glb":
                with model.open("rb") as fp:
                    return self.reply(fp, "model/gltf-binary", model.stat().st_size)
            if path == "three-vrm.mjs":
                file = modules / "@pixiv/three-vrm/lib/three-vrm.module.js"
            else:
                root = modules if path.startswith("three/") else reg.CODE
                file = (root / path).resolve()
                if not file.is_relative_to(root.resolve()) or file.suffix not in {".js", ".mjs", ".wasm"} or not file.is_file():
                    return self.send_error(404)
            self.reply(file.read_bytes(), "application/wasm" if file.suffix == ".wasm" else "text/javascript")

        def do_POST(self):
            nonlocal rendered
            name, _, arg = self.path[1:].partition("/")
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            try:
                if name == "frame":
                    audit.frame(int(arg), raw)
                elif name == "faces":
                    audit.topology(raw)
                elif name == "topology":
                    audit.setup(json.loads(raw))
                elif name == "render":
                    if vid:
                        with frame_lock:
                            if int(arg) > rendered or not raw or len(raw) != int(self.headers["Content-Length"]):
                                raise ValueError("Missing or incomplete video frame " + arg)
                            if int(arg) == rendered:
                                vid.stdin.write(raw)
                                rendered += 1
                    if int(arg) in args.stills:
                        (WORK / f"{tag}-{int(arg)}.jpg").write_bytes(raw)
                elif name == "fail":
                    errors.append(json.loads(raw))
                elif name in ("timing", "info", "sample", "crossings", "bind", "motion"):
                    print(kind, name, raw.decode(), flush=True)
                try:
                    self.reply(b"ok", "text/plain")
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    if name != "render":
                        raise
            except Exception as exc:
                errors.append(repr(exc))
                self.send_error(500)
            if name in ("fail", "done") or errors:
                finished.set()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        process = subprocess.Popen([exe, "--headless", "--no-first-run", "--disable-background-networking",
            "--disable-extensions", "--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=d3d11",
            "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
            "--window-size=1280,720", "--user-data-dir="+str(WORK / "reel-profile"),
            "--disk-cache-dir="+str(WORK / "reel-cache"), "--disk-cache-size=1048576",
            "--disable-gpu-shader-disk-cache", "http://127.0.0.1:"+str(server.server_port)+"/"],
            env=env, creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.PIPE)
        def messages():
            for line in process.stderr:
                if b"Uncaught" in line or b"THREE.WebGLProgram" in line or b"Failed to load module" in line:
                    errors.append(line.decode(errors="replace")[:500])
                    finished.set()
            if not finished.is_set():
                errors.append("WebGL process stopped")
                finished.set()
        threading.Thread(target=messages, daemon=True).start()
        try:
            if not finished.wait(300 + (args.seconds if args.layers else 0)):
                raise TimeoutError("WebGL playback timed out")
        finally:
            process.terminate()
            process.wait(timeout=10)
            server.shutdown()
            if vid:
                vid.stdin.close()
                if vid.wait():
                    errors.append("Video encoding failed")
        if errors:
            raise RuntimeError(errors)
        if vid and rendered != (12 if args.layers else 6) * args.fps:
            raise RuntimeError(f"Incomplete video, received {rendered} frames")
        if args.layers:
            return
        if len(audit.measures) != 6*args.fps:
            raise RuntimeError("Incomplete geometry readback")
        audit.result()
        if any(np.any(frame[:, [1, -1]] > 0) for frame in audit.measures):
            raise RuntimeError("Contact check found residual intersections or clipped displacements")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=["glb", "vrm", "both"])
    cli.add_argument("--fps", type=int, default=30, choices=range(61))
    cli.add_argument("--stills", type=int, nargs="+", default=[])
    cli.add_argument("--video", action="store_true", help="Also save the deterministic pass as a silent MP4")
    cli.add_argument("--audit-only", action="store_true")
    cli.add_argument("--layers", action="store_true", help="Extreme motion, real-time cloth and full triangle probes")
    cli.add_argument("--take", help="Distinct output suffix to keep earlier videos and stills intact")
    cli.add_argument("--seconds", type=int, default=180, help="Wall-clock seconds per model with --layers")
    args = cli.parse_args()
    if args.take and not args.take.replace("-", "").isalnum():
        cli.error("--take accepts letters, numbers and hyphens")
    if args.seconds < 1:
        cli.error("--seconds must be positive")
    if not args.fps and (args.video or args.audit_only or args.stills):
        cli.error("Geometry and rendering outputs require a positive fps")
    WORK.mkdir(parents=True, exist_ok=True)
    for kind in (["glb", "vrm"] if args.kind == "both" else [args.kind]):
        run(kind, args)
