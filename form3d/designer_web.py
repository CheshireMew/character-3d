"""HTTP transport and launcher for the local Designer workspace."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import webbrowser

from .designer_export import build_glb as build_glb
from .designer_packets import MeshPack as MeshPack, buffer as buffer, texture_png as texture_png
from .designer_workspace import HOME as HOME, Workspace
from .project_storage import project_file as project_file
from .serialization import encode
from .validation import require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def libraries():
    from .runtime_paths import settings

    config = settings()
    paths = [Path(config["three"]).parent.parent] if config.get("three") else []
    paths += [ROOT / "node_modules/three", Path(config.get("modules", ROOT)) / "node_modules/three"]
    for path in paths:
        if (path / "build/three.module.js").is_file() and (
            path / "examples/jsm/controls/OrbitControls.js"
        ).is_file():
            return path.resolve()
    raise ValueError("请先在 local.json 的 three 指向本机 three/build/three.cjs")


def serve(workspace, port):
    assets, three = HERE / "designer", libraries()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Form3D")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_data(self, data, mime="application/json; charset=utf-8", status=200):
            if not isinstance(data, bytes):
                data = encode(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Cache-Control", "no-store" if not mime.startswith("image/") else "private,max-age=3600"
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def dispatch(self):
            route = urlsplit(self.path).path
            host = self.headers.get("Host", "")
            allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            require(host in allowed, "仅支持本机连接")
            if self.command == "GET":
                if route in ("/", "/index.html") or re.fullmatch(r"/[a-z_]+\.(?:css|mjs)", route):
                    file = assets / ("index.html" if route == "/" else route[1:])
                    mime = {".html": "text/html", ".css": "text/css", ".mjs": "text/javascript"}[
                        file.suffix
                    ]
                    return self.send_data(file.read_bytes(), mime + "; charset=utf-8")
                if route.startswith("/three/") and route.endswith(".js"):
                    file = (three / route[7:]).resolve()
                    require(three in file.parents and file.is_file(), "库文件不存在", "not_found")
                    return self.send_data(file.read_bytes(), "text/javascript")
                require(route.startswith(("/api/", "/texture/")), "页面不存在", "not_found")
                data = None
            else:
                origin = self.headers.get("Origin")
                require(not origin or origin == "http://" + host, "仅支持本机工作台")
                size = int(self.headers.get("Content-Length", 0))
                require(
                    0 < size <= 28 * 1024 * 1024 and self.headers.get_content_type() == "application/json",
                    "参数必须为 JSON 对象",
                )
                data = json.loads(self.rfile.read(size))
                require(isinstance(data, dict), "参数必须为 JSON 对象")
            result = pool.submit(workspace.handle, route, data).result()
            if isinstance(result, bytes):
                return self.send_data(
                    result, "image/png" if route.startswith("/texture/") else "model/gltf-binary"
                )
            self.send_data(result)

        def do_GET(self):
            try:
                self.dispatch()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass
            except Exception as exc:
                code = getattr(exc, "code", "invalid")
                self.send_data(
                    dict(error=str(exc), code=code, session=workspace.session),
                    status={"not_found": 404, "stale": 409}.get(code, 400),
                )

        do_POST = do_GET

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.executor = pool
    return server


def cli(argv):
    parser = argparse.ArgumentParser(prog="form3d designer", description="本地可视化人物编辑器")
    parser.add_argument("--db", type=Path, help="打开 .f3d 文件，路径不存在时创建新工程")
    parser.add_argument("--template", choices=["native", "sick", "full"], default="sick")
    parser.add_argument("--port", type=int, default=0, help="本机端口，默认自动选择")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if args.db and args.db.suffix.lower() != ".f3d":
        parser.error("工程文件扩展名应为 .f3d")
    workspace = Workspace(args.db.resolve() if args.db else None, args.template)
    with serve(workspace, args.port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("Form3D Designer  " + url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.executor.submit(workspace.close).result()
            server.executor.shutdown()
    return 0
