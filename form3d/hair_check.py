"""Style and contact differences in material coordinates. Warnings include locations."""
import numpy as np
from .hair.geometry import length, unit
from .contacts import changes, scan
from .validation import positive


def turns(points):
    t = unit(np.diff(points, axis=0))
    return np.degrees(np.arccos(np.clip((t[1:]*t[:-1]).sum(1), -1, 1)))


def reversals(points, coords, threshold=3.):
    """Ignore tiny wiggles and foreshortened segments in a projection."""
    e = np.diff(points, axis=0)
    xy = e[:, coords]
    valid = length(xy) > .12*length(e)
    t = unit(xy)
    theta = np.degrees(np.arctan2(t[:-1, 0]*t[1:, 1]-t[:-1, 1]*t[1:, 0],
                                  (t[1:]*t[:-1]).sum(1)))
    theta[~(valid[1:] & valid[:-1])] = 0.
    runs = np.split(np.arange(len(theta)), np.flatnonzero(np.diff(np.sign(theta)))+1)
    previous = 0
    result = []
    for indices in runs:
        total = theta[indices].sum()
        if abs(total) >= threshold:
            if total*previous < 0:
                result.append(int(indices[0])+1)
            previous = total
    return result


def signature(guide):
    p, widths, roll = guide[:, :3], guide[:, 3:6], guide[:, 6]
    ds = length(np.diff(p, axis=0))
    turn = turns(p)
    return dict(ds=ds, turn=turn, curvature=2*np.sin(np.radians(turn)/2)/(.5*(ds[1:]+ds[:-1])),
                twist=np.degrees(np.diff(np.unwrap(np.radians(roll))))/ds,
                width=widths[:, 0]+widths[:, 1], thickness=widths[:, 2],
                front=reversals(p, [0, 2]), side=reversals(p, [1, 2]))


def review(old, new):
    a, b = signature(old.guide), signature(new.guide)
    alerts = []
    def flag(kind, i, value):
        alerts.append(dict(kind=kind, station=int(i), value=round(float(value), 5),
                           point_mm=new.guide[i, :3].round(4).tolist()))
    def peaks(kind, excess, threshold, offset):
        mask = np.flatnonzero(excess > threshold)
        if mask.size:
            for run in np.split(mask, np.flatnonzero(np.diff(mask) > 1)+1):
                j = run[np.argmax(excess[run])]
                flag(kind, j+offset, excess[j])
    peaks("turn_added_deg", b["turn"]-a["turn"], 3., 1)
    peaks("twist_added_deg_per_mm", abs(b["twist"]-a["twist"]), 1.5, 1)
    surface = {}
    if old.guide.shape[1] > 7 or new.guide.shape[1] > 7:
        from .hair.geometry import as_lock
        def sections(part):
            lock = as_lock(part)
            return lock.sections(*lock.frames())
        p0,d0 = sections(old)
        p1,d1 = sections(new)
        added = turns(p1)-turns(p0)
        peaks("surface_turn_added_deg",added,3.,1)
        a.update(width=d0[:,0]+d0[:,1],thickness=d0[:,2])
        b.update(width=d1[:,0]+d1[:,1],thickness=d1[:,2])
        surface = dict(surface_peak_added_deg=round(float(added.max()),4),
                       surface_center_mm=round(float(length(p1-p0).max()),5))
    for name in ("width", "thickness"):
        start = int(.7*len(old.guide))
        peaks(name+"_flare_mm", np.diff(b[name][start:])-np.maximum(0, np.diff(a[name][start:])), .08, start+1)
    for name in ("front", "side"):
        extra = len(b[name])-len(a[name])
        if extra > 0:
            for i in sorted(b[name], key=lambda x: min([abs(x-y) for y in a[name]] or [999]), reverse=True)[:extra]:
                flag(name+"_inflection", i, extra)
    return dict(part=new.name, length_mm=round(float(b["ds"].sum()), 6),
                max_edge_error_mm=float(abs(a["ds"]-b["ds"]).max()),
                peak_before_deg=round(float(a["turn"].max()), 4),
                peak_after_deg=round(float(b["turn"].max()), 4),
                peak_added_deg=round(float((b["turn"]-a["turn"]).max()), 4),
                curvature_delta_per_mm=round(float(abs(b["curvature"]-a["curvature"]).max()), 6),
                warnings=alerts, **surface)


def sample_deltas(before, after, parts, threshold):
    """A pair can already touch at the crown and acquire a new intersection at the ear."""
    result = []
    for (a, b), (ids, depth) in after.inside.items():
        old = np.zeros(len(parts[a].v))
        if (a, b) in before.inside:
            j, d = before.inside[a, b]
            old[j] = d
        change = depth-old[ids]
        indices = np.flatnonzero(change > threshold)
        if len(indices):
            i = int(indices[np.argmax(change[indices])])
            vertex = int(ids[i])
            part = parts[a]
            station = vertex//part.origin["sides"] if vertex < len(part.v)-2 else (0 if vertex == len(part.v)-2 else len(part.guide)-1)
            result.append(dict(part=a, against=b, vertex=vertex, station=station, samples=len(indices),
                               point_mm=part.v[vertex].round(4).tolist(),
                               increase_mm=round(float(change[i]), 5), depth_mm=round(float(depth[i]), 5)))
    return sorted(result, key=lambda row: -row["increase_mm"])


def audit(before, after, head, threshold, whole, detailed=False, original=None):
    threshold = positive(threshold, "threshold_mm")
    changed = [k for k in before if not np.array_equal(before[k].guide, after[k].guide)]
    curves = [review(before[k], after[k]) for k in changed]
    affected = None if whole else changed
    old = original if original is not None else scan(before, head, affected)
    new = scan(after, head, affected) if changed else old
    result = changes(old, new, threshold)
    for field in ("new", "removed", "deeper", "shallower"):
        scan_data, parts = (old, before) if field == "removed" else (new, after)
        for item in result[field]:
            item["point_mm"] = scan_data.location(parts, tuple(item["parts"])).round(4).tolist()
    spots = sample_deltas(old, new, after, threshold)
    result.update(scope="all" if whole else "changed_vs_all", locks=len(after),
                  worsened_samples=sum(x["samples"] for x in spots),
                  improved_samples=sum(x["samples"] for x in sample_deltas(new, old, before, threshold)),
                  hotspots=spots if detailed else spots[:8])
    if detailed:
        result.update(pairs=[dict(parts=list(k), peak_mm=v, point_mm=new.location(after,k).round(4).tolist(),
                                  branch=any(after[x].origin["parent"] == after[y].origin["lock"]
                                             for x, y in (k, k[::-1])),
                                  edge_only=k in new.edges)
                             for k, v in sorted(new.peaks().items())])
    return dict(contacts=result, curves=curves, warning_count=sum(len(c["warnings"]) for c in curves),
                max_edge_error_mm=max((r["max_edge_error_mm"] for r in curves), default=0.))
