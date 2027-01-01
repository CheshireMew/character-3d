"""Local multi-view inspection of finished hair and its pre-mesh guides."""
import argparse
import secrets
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qsl

from . import bob_preview
from .bob_preview import packet, surface as surface
from .hair.preview_page import encoded as encoded, page
from .hair.viewer_server import ViewerHandler, serve
from .validation import require
from .designer_growth import reference, grow_bob
from .hair.bob import CONTROLS, SEED_MAX, CUTS


def panel_page(model,guides,info,nets,low,head=True):
    return bob_preview.panel_page(model,guides,info,nets,low,head,reference=reference)


def head_data():
    return bob_preview.head_data(reference())


def request(query):
    args = {}
    for k,v in parse_qsl(query,strict_parsing=True,max_num_fields=9):
        require(k in (*CONTROLS,"seed","fringe","cut") and k not in args,"参数无效")
        args[k] = int(v) if k=="seed" else v if k in ("cut","fringe") else float(v)
    require("seed" in args, "需要种子")
    return grow_bob(**args)


class Viewer(ViewerHandler):
    generation = Lock()

    def handle_request(self, url):
        if url.path != "/api/bob":
            return self.send_error(404)
        with self.generation:
            data = packet(*request(url.query))
        self.send_data(data.encode(), "text/plain")


def batch(seeds, cuts=None):
    data = []
    for seed, cut in zip(seeds, cuts or ["bob"]*len(seeds), strict=True):
        model,axes,report = grow_bob(seed, cut=cut)
        data.append(packet(model,axes,report))
        print(seed,cut,report["parameters"]["fringe"],report["locks"],report["branches"],
              report["coverage"]["escaped"],flush=True)
    return dict(head=head_data(),items=data)


def cli(argv=None):
    args = argparse.ArgumentParser(description="Form3D · 分层发型")
    args.add_argument("--port",type=int,default=18751)
    args.add_argument("--seeds",nargs="+",type=int)
    args.add_argument("--cuts",nargs="+",choices=(*CUTS,"bob","auto"),help="各样本轮廓。仅给旧种子时复现原短发。")
    args.add_argument("--save",type=Path,help="另存离线版网页")
    opts = args.parse_args(argv)
    seeds = opts.seeds or [secrets.randbelow(SEED_MAX+1) for _ in (opts.cuts or CUTS)]
    if opts.cuts and len(seeds)!=len(opts.cuts):
        args.error("--seeds 与 --cuts 数量要一致")
    def render():
        data = batch(seeds, opts.cuts or (None if opts.seeds else CUTS))
        return page("bob_viewer.html", data)

    serve(Viewer, opts, render)
