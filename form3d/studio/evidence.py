"""Inspect saved live and offline measurements without opening or changing the selected model."""
import json
import math
from pathlib import Path

from ..validation import require


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def physics(info, frames, cuts):
    work = {}
    for name in ('mesh', 'rig', 'jobs'):
        layer = info.get(name) or {}
        done, read = layer.get('computed'), layer.get('reused')
        if not all(type(i) is int and i >= 0 for i in (done, read)) or not (done or read):
            continue
        work[name] = dict(computed=done, reused=read, gpu=layer.get('gpu'), cpu=layer.get('cpu'),
                          fallback=layer.get('fallback'))
    computed = any(v['computed'] for v in work.values())
    reused = any(v['reused'] for v in work.values())
    cache = ('mixed' if computed and reused else 'replay' if reused else
             'computed' if computed else 'unknown')
    result = dict(policy=info.get('policy'), cache=cache, stages=work, audit=None)
    audit = info.get('audit')
    if not audit:
        return result

    def locate(row):
        frame = row.get('frame')
        cut = next((c for c in cuts if frame and c['first'] <= frame < c['first']+c['frames']), None)
        if not cut:
            return row
        return dict(row, action=cut['code'], frameInAction=frame-cut['first']+1)

    intervals = sorted(audit.get('intervals', []), key=lambda i: -i['peak'])
    pairs = sorted(audit.get('pairs', []), key=lambda i: -i['peak'])
    result['audit'] = dict({k: audit.get(k) for k in ('mode', 'frames', 'checked', 'continuousFrames',
        'residualFrames', 'before', 'after', 'insideBefore', 'insideAfter', 'seamDriftMM', 'maxChangeMM')},
        allFramesLogged=audit.get('frames') == frames and bool(audit.get('checked')),
        peakIntervals=[locate(x) for x in intervals[:4]], peakPairs=[locate(x) for x in pairs[:5]])
    return result


def slow_frames(profile, count):
    rows = profile.get('rows')
    if rows is None:
        return None
    require(len(rows) == count and all(r.get('frame') == i for i, r in enumerate(rows, 1)),
            '逐帧记录缺失或帧号不连续')
    out = {}
    for key in ('previewGap', 'inputGap', 'encodeGap'):
        if not rows or key not in rows[0]:
            continue
        gaps = [r for r in rows[1:] if r[key] > 25]
        worst = []
        for r in sorted(gaps, key=lambda r: -r[key])[:5]:
            previous = rows[r['frame']-2]
            evidence = {k: r[k] for k in ('frame', 'action', 'seconds', 'sourceSeconds', 'inputGap',
                        'previewGap', 'encodeGap', 'meshContacts', 'pose', 'render', 'backpressure',
                        'write', 'contact', 'lagMs') if k in r}
            worst.append(dict(evidence, previousAction=previous.get('action')))
        out[key] = dict(over25ms=len(gaps), worst=worst)
    return out


def summarize(stats):
    require(isinstance(stats, dict) and stats.get('ok') is not False, '未成功完成的演播室记录')
    params = stats.get('workload') or {}
    live, enc = stats.get('playback'), stats.get('encode')
    require(bool(live) != bool(enc), '需要一份独立的实时播放或导出记录')
    body = live or enc
    n = body['frames']
    require(type(n) is int and n >= 0, '帧数无效')
    capture = body.get('capture') or {}
    profile = live or capture.get('profile') or {}
    meter = live or profile.get('preview') or {}
    mode = 'live' if live else 'capture60' if capture else params.get('kind', 'export')
    require(params.get('kind', mode) == mode, '工作负载与实测模式不符')
    selection = stats.get('selection') or {}
    size = params.get('size')
    if enc and enc.get('width') and enc.get('height'):
        actual = [enc['width'], enc['height']]
        require(not size or size == actual, '请求与实际输出尺寸不同，不能按同一负载比较')
        size = actual
    info = dict(mode=mode, character=selection.get('character'), version=selection.get('version'),
                size=size, frames=n, wallSeconds=stats.get('wallSeconds'),
                meshContacts=stats.get('meshContacts'), requestedBackend=stats.get('requestedBackend'),
                slow=slow_frames(profile, n))
    if meter:
        info['cadence'] = {k: meter.get(k) for k in
                           ('fps','measuredMs','p95GapMs','maxGapMs','long')}
    if live:
        info['live'] = {k: live.get(k) for k in ('seconds','samples','backend','contacts',
                                               'lagP95Ms','lagMaxMs','warmupSeconds')}
    else:
        seconds = enc.get('seconds')
        info.update(exportSeconds=seconds, throughputFps=round(n/seconds, 3) if number(seconds) else None,
                    duration=enc.get('duration'), physics=physics(enc.get('physics') or {}, n, enc.get('cuts') or []))
        if capture:
            counts = {k: capture.get(k) for k in ('submitted','presented','encoded','sent')}
            info['capture'] = dict(counts=counts, complete=n > 0 and all(v == n for v in counts.values()),
                                   inputLong=capture.get('captureLong'), underflow=capture.get('underflow'),
                                   prefillMs=capture.get('prefillMs'), finalizeMs=capture.get('finalizeMs'))
            stages = profile.get('stagesMs', {})
            info['stagesMs'] = {k: stages[k] for k in ('meshContacts','pose','render','copy','backpressure',
                                                       'write','encodeLatency') if k in stages}
    return info


def signature(stats, summary):
    selection = stats.get('selection') or {}
    params = stats.get('workload') or {}
    base = {k:summary[k] for k in ('mode','character','version','size','meshContacts')}
    base.update({k:stats.get(k) for k in ('gpu','contactProfile','collision','cloth','triangles')})
    base.update({k:selection.get(k) for k in ('adapter','quality','revision')})
    if summary['mode'] != 'live':
        base.update(frames=summary['frames'], duration=summary['duration'], cuts=stats['encode'].get('cuts'))
    else:
        base.update(solver=sorted(k for k,v in (summary['live']['contacts'] or {}).items() if v))
    return dict(base, **{'workload.'+k:v for k,v in params.items()})


def comparison(before, after):
    a, x = before
    b, y = after
    changes = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
    unknown = [k for k in ('character','version','size','workload.kind') if not a.get(k) or not b.get(k)]
    if a.get('workload.customInteraction') or b.get('workload.customInteraction'):
        unknown.append('customInteraction')
    if any(row.get('capture') and not row['capture']['complete'] for row in (x,y)):
        unknown.append('incompleteCapture')
    if a.get('mode') == 'live' and (not a.get('solver') or not b.get('solver')):
        unknown.append('solver')
    cache = [r.get('physics',{}).get('cache') for r in (x,y)]
    result = dict(differences=changes, unverified=unknown, cache=cache,
                  sameRecordedLoad=not changes and not unknown)
    if result['sameRecordedLoad']:
        if x['mode'] == 'live':
            fps = [r['cadence']['fps'] for r in (x,y)]
            if all(number(v) for v in fps):
                result['liveFpsDelta'] = round(fps[1]-fps[0],3)
        elif all(number(r['exportSeconds']) for r in (x,y)) and cache[0] == cache[1] and cache[0] in ('computed','replay'):
            result['exportTimeRatio'] = round(x['exportSeconds']/y['exportSeconds'],3)
    return result


def diagnose(traces):
    require(isinstance(traces, list) and traces and all(isinstance(p, str) and p for p in traces),
            'traces 需要一个或多个演播室 JSON 记录路径')
    results, pairs = [], []
    for path in traces:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        info = summarize(data)
        results.append(dict(path=path, **info))
        current = signature(data, info), info
        if len(results) == 1:
            base = current
        else:
            pairs.append(dict(against=traces[0], trace=path, **comparison(base, current)))
    return dict(measurements=results, comparisons=pairs)
