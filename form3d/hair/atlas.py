"""Compile annotated line-art views without building geometry or joining hidden runs."""
import json
import math
import os
from pathlib import Path
import re
from urllib.parse import quote

from PIL import Image


def directions(paths):
    """Condense small variations in heading. Never measure across a hidden stretch."""
    result = []
    for run in paths:
        arrows = []
        for (x, y), (a, b) in zip(run, run[1:]):
            angle = math.atan2(b-y, a-x)
            arrow = "→↘↓↙←↖↑↗"[round(angle*4/math.pi) % 8]
            if not arrows or arrows[-1] != arrow:
                arrows.append(arrow)
        result.append(" ".join(arrows))
    return "  ···  ".join(result)


def compile_atlas(source, spec, base):
    w, h = spec["size"]
    def point(p):
        return len(p)==2 and 0<=p[0]<w and 0<=p[1]<h

    data = dict(format="hairlab.atlas.1", title=spec['title'], size=spec['size'],
                state="review", coordinates="image_px", views=[])
    ids = set()
    for item in spec['views']:
        vid = item["id"]
        if not re.fullmatch("[A-Z]+", vid) or vid in ids:
            raise ValueError(f"视角编号无效 {vid}")
        ids.add(vid)
        image = (source/item['image']).resolve(strict=True)
        with Image.open(image) as im:
            if im.size != (w, h):
                raise ValueError(f"线稿尺寸和标注不一致 {image}")
        try:
            href = quote(Path(os.path.relpath(image, base)).as_posix())
        except ValueError:
            href = image.as_uri()
        locks = {}
        for key, lock in item["locks"].items():
            paths = lock['visible']
            if not re.fullmatch(vid+r"[0-9]+", key) or key in ids:
                raise ValueError(f"发束编号无效 {key}")
            ids.add(key)
            if not paths or any(len(run)<2 or not all(map(point,run)) or
                                any(a==b for a,b in zip(run,run[1:])) for run in paths):
                raise ValueError(f"检查可见线段坐标 {key}")
            locks[key] = dict(lock, direction=directions(paths), contacts=[])
        contacts = []
        for i, c in enumerate(item['contacts']):
            a, b = c["pair"]
            if (a==b or a not in locks or b not in locks or
                    c['over'] not in (a,b,None) or not point(c['at'])):
                raise ValueError(f"检查遮挡位置和编号 {c}")
            under = None if not c['over'] else b if c['over']==a else a
            contacts.append(dict(c,under=under))
            for k in (a,b):
                locks[k]['contacts'].append(i)
        data['views'].append(dict(item, image=href, locks=locks, contacts=contacts))
    if not data['views'] or not all(v['locks'] for v in data['views']):
        raise ValueError("需要至少一张带有发束路径的线稿")
    if "matches" in spec:
        # A match is an explicit identity, never inferred from a similar arrow.
        owner = {k: v["id"] for v in data["views"] for k in v["locks"]}
        matches = spec["matches"]
        if not isinstance(matches, dict):
            raise ValueError("matches 需要按视图编号给出同束关系")
        for alias, key in matches.items():
            if (not isinstance(key, str) or alias not in owner or key not in owner
                    or owner[alias] == owner[key] or key in matches):
                raise ValueError(f"{alias} 请直接指向另一视角的主编号，不能串接或成环")
        for view in data["views"]:
            for contact in view["contacts"]:
                a, b = contact["pair"]
                if matches.get(a, a) == matches.get(b, b):
                    raise ValueError(f"{a} 和 {b} 已标成不同束的交点，不能同时归到同一束")
        data["matches"] = dict(matches)
    return data


def render(data):
    template = Path(__file__).with_name("atlas.html").read_text(encoding="utf-8")
    encoded = json.dumps(data, ensure_ascii=False, separators=(",",":"), allow_nan=False)
    return template.replace("@@ATLAS@@", encoded.replace("<",r"\u003c"))
