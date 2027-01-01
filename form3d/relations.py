"""Material-space contact rules. A root allowance never exempts an entire pair."""
from collections import Counter, defaultdict

import numpy as np

from .hair.geometry import arc, length, unit
from .validation import fields, require

MERGE, FIT, SPACE = range(3)
LABELS = ("merge", "fit", "separate")


def stations(p, ids):
    return np.where(ids==len(p.v)-2, 0, np.where(ids==len(p.v)-1, len(p.guide)-1, ids//p.origin["sides"]))


class Relations:
    def __init__(self, parts, spec, rules=()):
        self.parts = parts
        self.names = list(parts)
        self.parent = {k: "hair."+p.origin["parent"] if p.origin["parent"] else "" for k, p in parts.items()}
        self.group = {k: p.origin["group"] for k,p in parts.items()}
        self.arc = {k:arc(p.guide[:, :3]) for k,p in parts.items()}
        self.tangent = {k:unit(np.gradient(p.guide[:, :3], axis=0)) for k,p in parts.items()}
        self.rows = defaultdict(list)
        self.crossings = defaultdict(list)
        dress = spec["recipe"].get("dress") or {}
        for r in dress.get("crossings", []):
            over = "hair."+r["over"]
            for k in parts:
                if k == "hair."+r.get("under","") or self.group[k] == r.get("under_group"):
                    self.crossings[over,k].append(r)
        for r in rules:
            fields(r, "part other mode range")
            a,b = r["part"], r["other"]
            require(a in parts and b in parts and a != b, "请指定同一个发型中的两束不同头发")
            require(r["mode"] in LABELS, "mode 需要 merge、fit 或 separate")
            start, end = r.get("range", [0.,1.])
            require(0 <= start < end <= 1, "range 是作用在 part 上的弧长范围")
            self.rows[a,b].append((start, end, LABELS.index(r["mode"])))

    def classify(self, a, i, b, j):
        """Vectorized per-station decisions. Authored weave order overrides heuristics."""
        sa, sb = self.arc[a][i], self.arc[b][j]
        t = (self.tangent[a][i]*self.tangent[b][j]).sum(-1)
        related = self.parent[a] == b or self.parent[b] == a
        compatible = self.group[a] == self.group[b] or related
        # Parallel laminations can touch. A transverse crossing needs air.
        mode = np.where((t > .83) & compatible & (np.maximum(sa, sb) < .9), FIT, SPACE)
        if self.parent[a] == b:
            join = (sa < .18) & (abs(sb-self.parts[a].origin["at"]) < .24)
        elif self.parent[b] == a:
            join = (sb < .18) & (abs(sa-self.parts[b].origin["at"]) < .24)
        else:
            close = length(self.parts[a].guide[0,:3]-self.parts[b].guide[0,:3]) < 12.
            join = close & (sa < .115) & (sb < .115)
        mode = np.where(join, MERGE, mode)
        for x,y,u in ((a,b,sa),(b,a,sb)):
            for row in self.crossings.get((x,y),()):
                mode = np.where(u >= row.get("start", .6), SPACE, mode)
        for x,y,u in ((a,b,sa),(b,a,sb)):
            for start,end,kind in self.rows.get((x,y),()):
                mode = np.where((u>=start) & (u<=end), kind, mode)
        return mode

    def table(self, a, b):
        return self.classify(a, np.arange(len(self.arc[a]))[:,None], b, np.arange(len(self.arc[b]))[None,:])

    def secondary(self, parts, pair, boxes):
        """Shared roots can hide an edge-only crossing on a different segment of the same pair."""
        from .contact_scan import edges, EPS
        a,b = pair
        p,q = parts[a],parts[b]
        x,y = boxes[a]
        l,h = boxes[b]
        i,j = np.nonzero((x[:,2,None]<=h[:,2]) & (y[:,2,None]>=l[:,2]))
        ok = ((x[i]<=h[j]) & (y[i]>=l[j])).all(1)
        i,j = i[ok],j[ok]
        if not len(i):
            return
        table = self.table(a,b)
        s = np.minimum(i,len(p.guide)-1)
        t = np.minimum(j,len(q.guide)-1)
        check = table[s,t]!=MERGE
        # Include both sides of a material-policy transition.
        check |= table[np.maximum(0,i-1),np.maximum(0,j-1)]!=MERGE
        for k,u,other,v,ids in ((a,p,b,q,i[check]),(b,q,a,p,j[check])):
            if not len(ids):
                continue
            m,n = edges(u,np.unique(ids),True)
            delta = u.v[n]-u.v[m]
            hits = v.tree.intersect_ray(v.v,v.f,u.v[m],delta)
            valid = [(edge,f,d,r,s) for edge,row in enumerate(hits) for f,d,r,s in row if EPS<d<1-EPS]
            if not valid:
                continue
            e,face,d,r,s = np.array(valid).T
            e = e.astype(int)
            si = np.rint((1-d)*stations(u,m[e])+d*stations(u,n[e])).astype(int)
            sj = np.rint((np.c_[1-r-s,r,s]*stations(v,v.f[face.astype(int)])).sum(1)).astype(int)
            bad = np.flatnonzero(self.classify(k,si,other,sj)!=MERGE)
            if len(bad):
                z = bad[0]
                pos = u.v[m[e[z]]]+d[z]*delta[e[z]]
                return k,other,si[z:z+1],sj[z:z+1],np.zeros(1),pos[None]

    def stats(self, data, parts, details=False, verify_edges=True):
        """Classify actual penetrating vertices by both material stations, including cap fans."""
        counts = Counter()
        by_pair = defaultdict(dict)
        def record(a,b,i,j,depth,points):
            mode = self.classify(a,i,b,j)
            pair = tuple(sorted((a,b)))
            for label, name in enumerate(LABELS):
                ids = np.flatnonzero(mode == label)
                if not len(ids):
                    continue
                counts[name] += len(ids)
                index = ids[depth[ids].argmax()]
                hit = dict(part=a, against=b, station=int(i[index]), other_station=int(j[index]),
                           peak_mm=float(depth[index]), point_mm=points[index].round(5).tolist())
                if by_pair[pair].get(name,{}).get("peak_mm",-1) < hit["peak_mm"]:
                    by_pair[pair][name] = hit
        for (a,b),(indices,depth) in data.inside.items():
            p,q = parts[a],parts[b]
            xyz = p.v[indices]
            _,tri,_ = q.tree.squared_distance(q.v,q.f,xyz)
            other = np.rint(stations(q,q.f[tri]).mean(1)).astype(int)
            record(a,b,stations(p,indices),other,depth,xyz)
        for (a,b),x in data.edges.items():
            i,j = (np.array([length(parts[k].guide[:,:3]-x).argmin()]) for k in (a,b))
            record(a,b,i,j,np.array([0.]),x[None])
        if verify_edges:
            from .contact_scan import cells
            boxes = {k:cells(v) for k,v in parts.items()}
            for pair, kinds in by_pair.items():
                if set(kinds)=={"merge"}:
                    hit = self.secondary(parts,pair,boxes)
                    if hit:
                        record(*hit)
        groups = {}
        for key in LABELS:
            hits = sorted((m[key] for m in by_pair.values() if key in m), key=lambda r:-r["peak_mm"])
            groups[key] = dict(pairs=len(hits), samples=counts[key], peak_mm=hits[0]["peak_mm"] if hits else 0.,
                               locations=hits if details else hits[:3])
        conflicts = {k for k,m in by_pair.items() if m.keys()-{"merge"}}
        return dict(total_pairs=len(by_pair), conflicts=len(conflicts), merge_only=len(by_pair)-len(conflicts),
                    forbidden_samples=counts["fit"]+counts["separate"], groups=groups), conflicts


def inspect(db, rev, q):
    from .hair.collections import collection
    from .contact_scan import scan
    parts,spec = collection(db.scene(rev),q.get("collection"))
    policy = Relations(parts, spec, q.get("rules", []))
    details = q.get("details",False)
    require(type(details) is bool, "details 需要布尔值")
    if "only" not in q:
        return dict(locks=len(parts),**policy.stats(scan(parts,spec["head"]),parts,details)[0])
    pair = q["only"]
    require(isinstance(pair,list) and len(pair)==2 and pair[0]!=pair[1], "only 需要两束不同的头发")
    a,b = pair
    summary,_ = policy.stats(scan({k:parts[k] for k in pair},spec["head"]),parts,True)
    # Follow the nearest material point on the other rod for the per-station map.
    distance = length(parts[a].guide[:,None,:3]-parts[b].guide[None,:,:3])
    i = np.arange(len(distance))
    j = distance.argmin(1)
    mode = policy.classify(a,i,b,j)
    spans = [dict(mode=LABELS[mode[g[0]]], stations=[int(g[0]),int(g[-1])],
                  other_stations=[int(j[g[0]]),int(j[g[-1]])])
             for g in np.split(i,1+np.flatnonzero(np.diff(mode)))]
    return dict(only=pair, nearest_spans=spans, **summary)
