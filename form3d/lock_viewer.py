"""Local, reproducible standalone viewer for procedural Form3D locks."""
import argparse
import json
from pathlib import Path
import secrets
from urllib.parse import parse_qsl

import igl
import numpy as np

from .validation import require
from .hair.growth import grow, SEED_MAX, LIMITS


from .hair.preview_page import encoded as pack, page as render_page
from .hair.viewer_server import ViewerHandler, serve


def model(lock):
    v, f = lock.part.v, lock.part.f
    n = igl.per_vertex_normals(v, f)
    c = (v.min(0) + v.max(0)) * .5
    r = np.linalg.norm(v-c, axis=1).max()
    return dict(p=pack(v, "<f4"), n=pack(n, "<f4"), f=pack(f, "<u2"),
                center=c.tolist(), radius=float(r), report=lock.report,
                axes=[a.tolist() for a in lock.axes],
                edges=[a.tolist() for a in lock.edges],
                cuts=[a.tolist() for a in lock.cuts])


def page(seeds):
    locks = [model(grow(seed, forks=n)) for seed, n in zip(seeds, (2, 1, 0, 2, 0, 1))]
    return render_page("lock_viewer.html", locks)


def request_lock(query):
    params = {}
    for k, v in parse_qsl(query, strict_parsing=True, max_num_fields=12):
        require(k in (*LIMITS, "seed") and k not in params, "参数重复或不受支持")
        params[k] = int(v) if k in ("seed", "forks") else float(v)
    require("seed" in params, "需要随机种子")
    return grow(**params)


class LocalViewer(ViewerHandler):
    def handle_request(self, url):
        if url.path == "/api/lock":
            result = model(request_lock(url.query))
            self.send_data(json.dumps(result).encode(), "application/json")
        elif url.path == "/lock.glb":
            from .designer_panel_export import glb

            part = request_lock(url.query).part
            self.send_data(glb({part.name: part}), "model/gltf-binary")
        else:
            self.send_error(404)

    def bad_request(self, exc):
        self.send_data(json.dumps(dict(error=str(exc))).encode(), "application/json", 400)


def cli(argv=None):
    parser = argparse.ArgumentParser(description="Form3D 单束发型生成与旋转预览")
    parser.add_argument("--port", type=int, default=18749)
    parser.add_argument("--seeds", nargs=6, type=int)
    parser.add_argument("--save", type=Path, help="另存可离线旋转的独立网页")
    args = parser.parse_args(argv)
    seeds = args.seeds or [secrets.randbelow(SEED_MAX + 1) for _ in range(6)]
    serve(LocalViewer, args, lambda: page(seeds), f"  seeds={seeds}")


if __name__ == "__main__":
    cli()
