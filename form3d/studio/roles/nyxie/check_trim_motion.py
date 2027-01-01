"""Measure the Fit02 front, full-body studio shot. Screen-space symptoms only.

python -B -m form3d.studio.roles.nyxie.check_trim_motion Fit02-full.mp4 --frames 23 177

Use the same camera, lighting, 1080x1920 framing and neutral opening pose for
comparisons. Left and right are screen sides. Frame numbers start at one.
"""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.ndimage import label

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from form3d.studio.registry import settings


# All measurements are in pixels within this crop, with no video rescaling.
CROP = (300, 460, 500, 660)
SIDES = ((-1, "left"), (1, "right"))


def decode(path, tools):
    left, top, w, h = CROP
    cmd = [tools.get("ffmpeg") or "ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
           "-map", "0:v:0", "-vf", f"crop={w}:{h}:{left}:{top}", "-vsync", "0",
           "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while data := proc.stdout.read(w*h*3):
            if len(data) != w*h*3:
                raise ValueError("视频解码不完整")
            yield np.frombuffer(data, np.uint8).reshape(h, w, 3)
        if proc.wait():
            raise ValueError("ffmpeg 解码失败")


def brooch(frame):
    r, g, b = frame[15:68, 180:294].astype(np.int16).transpose(2, 0, 1)
    yy, xx = np.where((r > 150) & (r-g > 80) & (r-b > 60))
    if not 100 < len(xx) < 800:
        raise ValueError("未定位胸针红宝石，请核对全身机位")
    return round(xx.mean()) + 180, round(yy.mean()) + 15


def white(patch):
    # The green channel separates neutral white ink from the dark fabric.
    return np.clip((patch[:, :, 1].astype(float)-64)/155, 0, 1)


def collar(frame, x, y, side):
    # Pick the bright island nearest the expected cross, excluding the V border.
    cx = x + 45*side
    ink = white(frame[y-36:y-5, cx-20:cx+20])
    ids, _ = label(ink > .23)
    counts = np.bincount(ids[10:17, 13:26].ravel(), minlength=2)[1:]
    if not counts.max():
        return 0.
    spot = np.where(ids == counts.argmax()+1, ink, 0)
    if np.count_nonzero(spot) > 100:
        raise ValueError("领尖十字与外轮廓粘连，无法分离")
    # Each row contributes at most one pixel, so the horizontal bar cannot
    # hide shortening of the vertical stroke. Count antialiased tips fractionally.
    return np.minimum(spot.sum(axis=1)/1.15, 1).sum()


def stripe(frame, x, y, side):
    # Scan outwards from the torso. As the arm rises the diagonal steepens
    # in x/y and the corner of the cape moves upwards, ending the search sooner.
    ink = white(frame[y+82:y+146, x+side*32:x+side*165:side])
    edge = np.argmax(ink > .35, axis=1)
    slope = (np.median(edge[17:22])-np.median(edge[:5]))/17
    stop = round(143-23*max(0, slope-.3)) - 82
    if not -.1 <= slope <= 1.25 or np.count_nonzero(edge[:20]) < 16:
        raise ValueError("无法跟踪披肩白边")
    window = np.abs(np.arange(ink.shape[1]) - (edge[:, None]+4)) < 9
    widths = (ink*window).sum(axis=1)
    normal = np.median(widths[:20])
    if not 2 < normal < 14:
        raise ValueError("白边参考宽度异常")
    k = 21 + np.argmin(widths[21:stop])
    return widths[k], normal


def ring(frame, side):
    # Measure each ring relative to its own thigh, not the center of the
    # image. The two straps divide the exposed skin into four spans.
    r, g, b = frame[606:655].astype(np.int16).transpose(2, 0, 1)
    # Pink leg shadows can also have high R-B. The ring's yellow
    # midtones have a distinct G-B separation on both stockings.
    gold = (r-b > 32) & (r > 95) & (g-b > 10) & (r-g > 3)
    start = 240 + side*80 - 50
    yy, xx = np.where(gold[:, start:start+100])
    if not len(xx) or not 14 <= np.ptp(xx) <= 40 or not 20 <= np.ptp(yy) <= 42:
        raise ValueError("未定位袜口金扣")
    x = start+(xx.min()+xx.max())/2
    y = int(606+(yy.min()+yy.max())/2)
    strip = frame[y-43:y-30, 90:390]
    skin = np.mean((strip[:, :, 0] > 185) & (strip[:, :, 1] > 145), axis=0) > .66
    cuts = np.flatnonzero(np.r_[True, skin[1:] != skin[:-1], True])
    spans = [(lo+90, hi+89) for lo, hi in zip(cuts, cuts[1:]) if skin[lo] and hi-lo > 3]
    # Only trust a unique pair straddling this strap. A hidden opposite
    # thigh must not suppress the entire frame or swap left and right.
    candidates = [(lo, hi) for (lo, a), (b, hi) in zip(spans, spans[1:])
                  if lo < x < hi and 80 < hi-lo < 140 and 3 <= b-a <= 23 and abs(x-(a+b)/2)<32]
    if len(candidates) != 1:
        raise ValueError("腿部轮廓或吊带被遮挡，无法估计金扣偏移")
    lo, hi = candidates[0]
    return side*(x-(lo+hi)/2)


def measure(frame):
    errors = {}
    try:
        x, y = brooch(frame)
    except ValueError as exc:
        x = y = None
        errors["brooch"] = str(exc)
    row = {"errors": errors}
    for side, name in SIDES:
        part = row[name] = dict(stripePx=None, normalPx=None, crossPx=None, ringOutPx=None)
        try:
            part["ringOutPx"] = ring(frame, side)
        except ValueError as exc:
            errors[name+".ring"] = str(exc)
        if x is None:
            continue
        try:
            part["stripePx"], part["normalPx"] = stripe(frame, x, y, side)
        except ValueError as exc:
            errors[name+".stripe"] = str(exc)
        try:
            part["crossPx"] = collar(frame, x, y, side)
        except ValueError as exc:
            errors[name+".cross"] = str(exc)
    return row


def ranges(hits):
    changes = np.flatnonzero(np.diff(np.r_[False, hits, False]))
    return [[int(a+1), int(b)] for a, b in changes.reshape(-1, 2)]


def reading(value):
    return round(float(value), 2) if value is not None and np.isfinite(value) else None


def summarize(values, fps, threshold, details):
    missing = ~np.isfinite(values)
    hits = ~missing & (values >= threshold)
    result = dict(suspectFrames=int(hits.sum()), ranges=ranges(hits),
                  unmeasuredFrames=int(missing.sum()), unmeasuredRanges=ranges(missing))
    if missing.all():
        return dict(result, frame=None, index0=None, seconds=None)
    worst = int(np.nanargmax(values))
    return dict(result, frame=worst+1, index0=worst, seconds=round(worst/fps, 4),
                **{k: reading(v[worst]) for k, v in details.items()})


def check(path, frames=()):
    tools = settings()
    info = json.loads(subprocess.check_output([
        tools.get("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate,nb_frames", "-of", "json", str(path)
    ]))["streams"]
    if not info or (info[0]["width"], info[0]["height"]) != (1080, 1920):
        raise ValueError("只适用于夜希 Fit02 正面全身机位，画幅 1080×1920")
    fps = float(Fraction(info[0]["avg_frame_rate"]))
    rows = [measure(frame) for frame in decode(path, tools)]
    if not rows or fps <= 0 or int(info[0].get("nb_frames", len(rows))) != len(rows):
        raise ValueError("未读到完整的恒定帧率视频")
    if any(i < 1 or i > len(rows) for i in frames):
        raise ValueError(f"帧号应在 1 到 {len(rows)} 之间")
    # Review thresholds for this camera. These do not diagnose 3D collisions.
    thresholds = dict(stripeLossPct=35, crossLossPct=15, ringDriftPx=10)
    report = dict(video=str(path), frames=len(rows), fps=fps, referenceFrame=1, thresholds=thresholds)
    reasons = sorted({(k,v) for row in rows for k,v in row["errors"].items()})
    report["unmeasured"] = [dict(part=k, reason=v, ranges=ranges([row["errors"].get(k)==v for row in rows]))
                            for k,v in reasons]
    for _, name in SIDES:
        w, n, c, r = (np.array([row[name][key] for row in rows], dtype=float)
                      for key in ("stripePx", "normalPx", "crossPx", "ringOutPx"))
        for key, valid in (("cross", c[0] >= 5), ("ring", np.isfinite(r[0]))):
            if not valid:
                report["unmeasured"].append(dict(part=name+"."+key, reason="首帧无法作为对照", ranges=[[1,len(rows)]]))
        loss, short, drift = 100*(1-w/n), 100*(1-c/(c[0] if c[0]>=5 else np.nan)), r-r[0]
        report[name] = dict(
            stripe=summarize(loss, fps, thresholds["stripeLossPct"], dict(minPx=w, normalPx=n, lossPct=loss)),
            cross=dict(startPx=reading(c[0]), **summarize(
                short, fps, thresholds["crossLossPct"], dict(heightPx=c, lossPct=short))),
            ring=dict(startPx=reading(r[0]), **summarize(
                np.abs(drift), fps, thresholds["ringDriftPx"], dict(outPx=r, driftPx=drift))))
    metrics = [m for _, name in SIDES for m in report[name].values()]
    report["status"] = ("suspect" if any(m["suspectFrames"] for m in metrics)
                        else "incomplete" if any(m["unmeasuredFrames"] for m in metrics) else "clear")
    report["passed"] = report["status"] == "clear"
    if frames:
        report["samples"] = {i: {name: {k: reading(v) for k, v in rows[i-1][name].items()}
                                 for _,name in SIDES} for i in frames}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--strict", action="store_true", help="有疑似异常或无法测量的帧时返回非零状态")
    parser.add_argument("--frames", type=int, nargs="+", default=[], help="另列指定帧的测量值，帧号从 1 起算")
    args = parser.parse_args()
    try:
        report = check(args.video, args.frames)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        if args.strict and not report["passed"]:
            raise SystemExit(1)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
