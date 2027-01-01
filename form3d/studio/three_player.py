"""Read the independent Three.js playback result from the Studio subprocess."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from ..runtime_paths import ROOT, settings
from ..validation import require


def read_player(raw,names,clips=None):
    q=dict(names=names,clips=clips or [],python=sys.executable,modules=settings().get("modules",str(ROOT)))
    run=subprocess.run(["node",str(Path(__file__).with_name("inspect.mjs"))],
                       input=json.dumps(q).encode()+b"\n"+raw,capture_output=True,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    require(not run.returncode,"Three.js 播放版读取失败","player",details=run.stderr.decode(errors="replace")[-1600:])
    cut=run.stdout.index(b"\n")
    meta=json.loads(run.stdout[:cut])
    array=np.frombuffer(run.stdout,dtype="<f8",offset=cut+1)
    count=sum(meta["materials"][n]["vertices"] for n in names)
    require(array.size==3*count*len(meta["frames"]) and np.isfinite(array).all(),"播放器返回的坐标不完整")
    return meta,array.reshape(len(meta["frames"]),count,3)
