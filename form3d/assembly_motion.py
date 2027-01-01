"""World-space assembly probes shared by embedded clips and Blender's dependency graph."""
import json
import numpy as np


def distances(a, b):
    return np.linalg.norm(a.astype(float) - b, axis=1)


def anchors(a, b):
    # Establish correspondences once. Searching again in each pose conceals sliding.
    ix = np.linspace(0, len(a)-1, min(4096, len(a)), dtype=int)
    try:
        from mathutils.kdtree import KDTree
    except ImportError:
        from scipy.spatial import cKDTree
        d, j = cKDTree(b).query(a[ix])
    else:
        tree = KDTree(len(b))
        for i, v in enumerate(b):
            tree.insert(v, i)
        tree.balance()
        found = [tree.find(v) for v in a[ix]]
        d, j = np.array([r[2] for r in found]), np.array([r[1] for r in found])
    order = np.argsort(d)[:16]
    return ix[order], j[order]


class Assembly:
    def __init__(self, links, tolerance, max_bind):
        self.links, self.tolerance = links, tolerance
        self.max_bind = max_bind
        self.initial, self.motion, self.bindings = {}, {}, []
        self.frames = 0

    def visit(self, frame, points, supports=None):
        if not points or self.frames and self.initial.keys() != points.keys():
            raise ValueError(f"装配部件集为空或发生变化，帧 {frame}")
        for name, v in points.items():
            if not len(v) or not np.isfinite(v).all():
                raise ValueError(f"空网格或坐标异常 {name} / {frame}")
            if not self.frames:
                self.initial[name] = v.copy()
                self.motion[name] = dict(travel_mm=0., frame=frame)
                continue
            base = self.initial[name]
            if v.shape != base.shape:
                raise ValueError(f"顶点数量变化，无法跟踪 {name} / {frame}")
            delta = v - base
            travel = float(np.sqrt(np.einsum('ij,ij->i', delta, delta).max()))
            if travel > self.motion[name]["travel_mm"]:
                self.motion[name] = dict(travel_mm=travel, frame=frame)
        if not self.frames:
            for a, b in self.links:
                i, j = anchors(points[a], points[b])
                d = distances(points[a][i], points[b][j])
                valid = d <= self.max_bind
                if not valid.any():
                    raise ValueError(f"首帧没有足够接近的连接点 {a} / {b}，最近采样距离 {d.min():.3f} 毫米")
                i, j, d = i[valid], j[valid], d[valid]
                self.bindings.append((i, j, d, dict(part=a, against=b, anchors=len(i),
                    initial_mm=round(float(d.max()), 4), opening_mm=0., frame=frame, over_frames=0)))
        for (a, b), (i, j, d, row) in zip(self.links, self.bindings):
            growth = distances(points[a][i], points[b][j]) - d
            k = int(growth.argmax())
            if growth[k] > self.tolerance:
                row["over_frames"] += 1
                if supports is not None and b in supports:
                    # A sliding mount may move away from its original vertex
                    # while remaining against another part of the same surface.
                    from mathutils.bvhtree import BVHTree
                    v, faces, *_ = supports[b]
                    tree = BVHTree.FromPolygons(v.tolist(), faces.tolist(), all_triangles=True)
                    gap = max(tree.find_nearest(x)[3] for x in points[a][i[growth>self.tolerance]])
                    if gap > row.get("surface_gap_mm", -1):
                        row.update(surface_gap_mm=round(gap, 4), surface_frame=frame)
            if growth[k] > row["opening_mm"]:
                row.update(opening_mm=float(growth[k]), frame=frame, vertices=[int(i[k]), int(j[k])])
        self.frames += 1

    def result(self):
        links = [dict(r, opening_mm=round(r["opening_mm"], 4)) for *_, r in self.bindings]
        return dict(frames=self.frames, parts=len(self.initial), vertices=sum(map(len, self.initial.values())),
                    travel={k:dict(r, travel_mm=round(r["travel_mm"], 4)) for k,r in self.motion.items()},
                    links=links, tolerance_mm=self.tolerance, needs_review=any(r["over_frames"] for r in links))


class Contact:
    """Keep exact hits, including the first pose. A face swap near a seam is not a new region."""
    def __init__(self, a, b):
        self.a, self.b = a, b
        self.region = None
        self.row = dict(part=a, against=b, intersections=0, hit_frames=0, new_area_frames=0,
                        peak=0, peak_new_area=0)

    def visit(self, frame, meshes, trees):
        from mathutils.bvhtree import BVHTree
        def tree(name):
            if name not in trees:
                v, f, *_ = meshes[name]
                trees[name] = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
            return trees[name]
        a, b = self.a, self.b
        _, fa, la, ha = meshes[a]
        _, fb, lb, hb = meshes[b]
        hits = [] if (ha < lb).any() or (hb < la).any() else tree(a).overlap(tree(b))
        ids = np.asarray(hits, dtype=int).reshape(-1, 2)
        row = self.row
        if self.region is None:
            row.update(initial=len(hits), peak_frame=frame)
            self.region = [np.unique(f[ids[:, k]]) for k, f in enumerate((fa, fb))]
        if not hits:
            return
        row["intersections"] += len(hits)
        row["hit_frames"] += 1
        if len(hits) > row["peak"]:
            row.update(peak=len(hits), peak_frame=frame, faces=hits[0])
        local = [np.isin(f[ids[:, k]], self.region[k]).any(1) for k, f in enumerate((fa, fb))]
        new = np.flatnonzero(~(local[0] & local[1]))
        if len(new):
            row["new_area_frames"] += 1
            if len(new) > row["peak_new_area"]:
                row.update(peak_new_area=len(new), new_area_frame=frame, new_faces=hits[new[0]])


def basis(tri):
    x = tri[:, 1] - tri[:, 0]
    z = np.cross(x, tri[:, 2] - tri[:, 0])
    for axis in (x, z):
        length = np.linalg.norm(axis, axis=1)
        if np.any(length < 1e-8):
            raise ValueError("随动承托面出现退化三角形")
        axis /= length[:, None]
    return np.stack((x, np.cross(z, x), z), axis=1)


def orientation(source, posed):
    """Least-squares rotation, excluding reflections. Points are row vectors."""
    u, _, vt = np.linalg.svd(source.T @ posed)
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    return u @ vt


class RingFit:
    """Fit an inner panel into the current polar envelope of a surrounding band."""
    def __init__(self, r, support):
        self.center = (support.min(0)+support.max(0))*.5
        self.mean = support.mean(0, dtype=float)
        self.source = support-self.mean
        z = np.asarray(r.get("axis", [0, 0, 1]), dtype=float)
        z /= np.linalg.norm(z)
        x = np.cross(np.eye(3)[np.argmin(abs(z))], z)
        x /= np.linalg.norm(x)
        self.axes = np.stack([x, np.cross(z, x), z], axis=1)
        local = (support-self.center) @ self.axes
        radius = np.median(np.linalg.norm(local[:, :2],axis=1))
        self.limit, self.margin = r["limit_mm"], r["clearance_mm"]
        self.inner = r.get("inner")
        self.inner_gap = r.get("inner_gap_mm", .35)
        self.step = max(r.get("cell_mm", 1.5), radius*.01,
                        (np.ptp(local[:, 2])+3*self.limit)/1024)
        self.width = max(16, int(np.ceil(2*np.pi*radius/self.step)))
        self.low = local[:, 2].min()-self.limit*1.5
        self.height = int(np.ceil((np.ptp(local[:, 2])+3*self.limit)/self.step))+2

    def chart(self, v):
        return (np.arctan2(v[:, 1], v[:, 0])*(self.width/(2*np.pi)) % self.width,
                (v[:, 2]-self.low)/self.step, np.linalg.norm(v[:, :2], axis=1))

    def spread(self, field, slope):
        # Separable distance transform, wrapping the angular coordinate.
        h = min(self.width//2, int(np.ceil(self.limit*2/(slope*self.step))))
        a = np.concatenate((field[-h:],field,field[:h]))
        for dim in (0, 1):
            d = np.arange(a.shape[dim])*self.step*slope
            if not dim:
                d = d[:, None]
            a = np.minimum.accumulate(a-d, axis=dim)+d
            a = np.flip(np.minimum.accumulate(np.flip(a+d, axis=dim), axis=dim), axis=dim)-d
        return a[h:-h]

    def fit(self, v, support, faces, meshes):
        mean = support.mean(0, dtype=float)
        rot = orientation(self.source, support-mean)
        axes = rot.T @ self.axes
        origin = (self.center-self.mean) @ rot + mean
        q, x = (support-origin) @ axes, (v-origin) @ axes
        n, m = self.width, self.height
        field = np.full((n, m), np.inf)
        tri = q[faces]
        edges = tri-np.roll(tri, 1, axis=1)
        wide = tri[(edges**2).sum(2).max(1)>4*self.step**2]
        samples = np.concatenate([q, wide.mean(1), ((wide+np.roll(wide,1,axis=1))*.5).reshape(-1,3)])
        u, h, radius = self.chart(samples)
        valid = (h>=0)&(h<m-1)
        np.minimum.at(field,(u[valid].round().astype(int)%n,h[valid].round().astype(int)),radius[valid])
        field = self.spread(field, 1.05)
        # Spread a common radial displacement across neighbouring folds instead
        # of flattening individual peaks against the inside of the band.
        u, h, radius = self.chart(x)
        valid = (h>=0)&(h<m-1)
        i, j = u[valid].round().astype(int)%n, h[valid].round().astype(int)
        amount = np.zeros_like(field)
        np.maximum.at(amount, (i, j), np.minimum(self.limit, radius[valid]-field[i,j]+self.margin))
        amount = -self.spread(-amount, .62)
        for _ in range(3):
            padded = np.pad(amount, ((0,0),(1,1)), mode="edge")
            amount = (4*amount+np.roll(amount,1,0)+np.roll(amount,-1,0)+padded[:,:-2]+padded[:,2:])/8
        i, j = u.astype(int)%n, h.astype(int).clip(0,m-2)
        f, g = u-i, h-j
        delta = ((1-f)*((1-g)*amount[i,j]+g*amount[i,j+1])+
                 f*((1-g)*amount[(i+1)%n,j]+g*amount[(i+1)%n,j+1]))
        delta[~valid] = 0
        if self.inner:
            from mathutils.bvhtree import BVHTree
            body, triangles, *_ = meshes[self.inner]
            tree = BVHTree.FromPolygons(body.tolist(), triangles.tolist(), all_triangles=True)
            ids = np.flatnonzero((delta>1e-6)&(radius>1e-6))
            axis = axes[:,2]
            starts = origin+x[ids,2:3]*axis
            rays = (v[ids]-starts)/radius[ids,None]
            depth = np.array([tree.ray_cast(o,d,float(r))[3] or 0.
                              for o,d,r in zip(starts,rays,radius[ids])])
            # The projection must be monotone in radius. Preserve a small
            # thickness for folds sharing a ray instead of clamping them flat.
            room = np.maximum(0.,(radius[ids]-depth)*.965-self.inner_gap)
            delta[ids] = np.minimum(delta[ids],room)
        shift = np.zeros_like(x)
        shift[:,:2] = -x[:,:2]*np.minimum(.9,delta/np.maximum(1e-6,radius))[:,None]
        return shift @ axes.T


class Follow:
    """Carry a contact band in the local frames of its original support triangles."""
    def __init__(self, rule, meshes):
        from mathutils.bvhtree import BVHTree
        self.a, self.b = rule["part"], rule["against"]
        self.limit = rule["limit_mm"]
        self.method = rule.get("method", "surface")
        v, f, *_ = meshes[self.a]
        p, g, *_ = meshes[self.b]
        self.row = dict(part=self.a, against=self.b, method=self.method, vertices=len(v),
                        max_mm=0., limited_frames=0, rejected_frames=0)
        if self.method == "tuck":
            self.ring = RingFit(rule, p)
            self.ids = np.arange(len(v))
            self.faces = f
            return
        tree = BVHTree.FromPolygons(p.tolist(), g.tolist(), all_triangles=True)
        radius, fade = rule["radius_mm"], rule["fade_mm"]
        rows = []
        for i, x in enumerate(v):
            _, _, face, d = tree.find_nearest(x, radius + fade)
            if face is not None:
                rows.append((i, face, min(1., (radius+fade-d)/fade)))
        if not rows:
            raise ValueError(f"随动范围内没有顶点 {self.a} / {self.b}")
        ids, faces, t = map(np.array, zip(*rows))
        self.ids, self.tri = ids, g[faces]
        self.weight = (t*t*(3-2*t))[:, None]
        rest = p[self.tri].astype(float)
        self.local = np.einsum("nij,nj->ni", basis(rest), v[ids]-rest[:, 0])
        self.row["vertices"] = len(ids)
        self.faces = f[np.isin(f, self.ids).any(1)]
        if self.method in ("rigid", "socket"):
            # Fit each disconnected island independently in the posed frame.
            groups = np.arange(len(v))
            for _ in range(len(v)):
                roots = groups[f]
                low = roots.min(1)
                if (low == roots.max(1)).all():
                    break
                for column in f.T:
                    np.minimum.at(groups, column, low)
                groups = groups[groups]
            _, self.groups = np.unique(groups, return_inverse=True)
            self.group_ids = self.groups[ids]
            # Favour the actual seat of a fitting over the opposite side.
            self.votes = self.weight[:, 0] / (.1 + np.linalg.norm(self.local, axis=1))**2
            self.sums = np.bincount(self.group_ids, weights=self.votes, minlength=self.groups.max()+1)
            self.row["islands"] = int((self.sums > 0).sum())
            if self.method=="socket":
                from mathutils.kdtree import KDTree
                tree = KDTree(len(p))
                for i, point in enumerate(p):
                    tree.insert(point, i)
                tree.balance()
                # Freeze one opposed vertex pair per rigid island. Do not
                # reselect the seat when a neighbouring joint bends past it.
                match = np.array([tree.find(x)[1] for x in v[ids]])
                gap = distances(v[ids], p[match])
                order = np.argsort(gap, kind="stable")
                unique, first = np.unique(self.group_ids[order], return_index=True)
                keep = order[first]
                self.mounts = unique, ids[keep], match[keep]
                self.stiffness = rule.get("stiffness", .5)
                self.mount_weights = self.weight[keep]
                self.offset = np.einsum("nij,nj->ni", basis(rest[keep]), v[ids[keep]]-p[match[keep]])
                self.mount_faces = self.tri[keep]

    def socket(self, v, support):
        groups, child, parent = self.mounts
        goal = support[parent]+np.einsum("ni,nij->nj",self.offset,basis(support[self.mount_faces].astype(float)))
        move = (goal-v[child])*self.stiffness*self.mount_weights
        move *= np.minimum(1.,self.limit/np.maximum(1e-10,np.linalg.norm(move,axis=1)))[:,None]
        shifts = np.zeros((len(self.sums),3))
        shifts[groups] = move
        return (v+shifts[self.groups]).astype(v.dtype)

    def rigid(self, v, delta):
        shift = np.column_stack([np.bincount(self.group_ids, weights=d*self.votes, minlength=len(self.sums))
                                 for d in delta.T]) / np.maximum(self.sums[:,None], 1e-12)
        shift *= np.minimum(1., self.limit/np.maximum(1e-10, np.linalg.norm(shift, axis=1)))[:,None]
        return (v+shift[self.groups]).astype(v.dtype)

    def apply(self, meshes, frame):
        v, f, *_ = meshes[self.a]
        support, faces, *_ = meshes[self.b]
        if self.method == "socket":
            return self.update(meshes, frame, v, self.socket(v, support))
        if self.method == "tuck":
            delta = self.ring.fit(v, support, faces, meshes)
        else:
            base = support[self.tri].astype(float)
            target = base[:, 0] + np.einsum("ni,nij->nj", self.local, basis(base))
            delta = self.weight * (target - v[self.ids])
        if self.method == "rigid":
            return self.update(meshes, frame, v, self.rigid(v, delta))
        length = np.linalg.norm(delta, axis=1)
        delta *= np.minimum(1., self.limit/np.maximum(1e-10, length))[:, None]
        # Attaching a flexible section cannot flip the neighbouring trim.
        faces = self.faces
        def normals(p):
            a, b, c = p[faces].transpose(1, 0, 2)
            return np.cross(b-a, c-a)
        old = normals(v)
        updated = v.copy()
        updated[self.ids] += delta
        area = np.einsum('ij,ij->i', old, old)
        if self.method=="tuck":
            # A compressed two-sided fold may have almost no projected area.
            # Project only those triangles along the signed area gradient.
            active = np.arange(len(faces))
            incident = np.empty(len(v), dtype=bool)
            for _ in range(24):
                tri = updated[faces[active]]
                n = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
                dot = np.einsum('ij,ij->i', n,old[active])
                bad = (dot<area[active]*.115)&(area[active]>1e-10)
                if not bad.any():
                    break
                ids = active[bad]
                patch = tri[bad]
                grad = np.cross(np.roll(patch,-1,axis=1)-np.roll(patch,1,axis=1),old[ids,None])
                amount = (.135*area[ids]-dot[bad])/np.maximum(1e-10,(grad**2).sum((1,2)))
                np.add.at(updated,faces[ids],grad*(.75*amount[:,None,None]))
                incident.fill(False)
                incident[faces[ids]] = True
                active = np.flatnonzero(incident[faces].any(1))
            disp = updated-v
            updated = v+disp*np.minimum(1.,self.limit/np.maximum(1e-10,np.linalg.norm(disp,axis=1)))[:,None]
        allowed = np.zeros(len(v), dtype=bool)
        allowed[self.ids] = True
        for step in range(48):
            new = normals(updated)
            bad = (area > 1e-10) & ((np.einsum('ij,ij->i', old, new) < .1 * area) |
                                   (np.einsum('ij,ij->i', new, new) > 9 * area))
            if not bad.any():
                break
            if not step:
                self.row["limited_frames"] += 1
            # Smooth the displacement of a risky face towards a common
            # translation. Scaling all offsets to zero can tear its neighbours.
            if step < 40:
                # Relax the full one-ring of each risky patch. Leaving a sharp
                # discontinuity at its boundary simply moves the fold one face.
                adjacent = np.zeros(len(v), dtype=bool)
                adjacent[faces[bad]] = True
                tri = faces[adjacent[faces].any(1)]
                ids, inverse = np.unique(tri.ravel(), return_inverse=True)
                avg = (updated[tri]-v[tri]).mean(1).repeat(3, axis=0)
                common = np.column_stack([np.bincount(inverse, weights=d) for d in avg.T])
                common /= np.bincount(inverse)[:, None]
                common[~allowed[ids]] = 0.
                updated[ids] = v[ids] + common
            else:
                updated = v + (updated-v)*.75
        else:
            updated = v
            self.row["rejected_frames"] += 1
        return self.update(meshes, frame, v, updated)

    def update(self, meshes, frame, v, updated):
        peak = float(distances(updated[self.ids], v[self.ids]).max())
        if peak > self.row["max_mm"]:
            self.row.update(max_mm=peak, frame=frame)
        meshes[self.a] = (updated, meshes[self.a][1], updated.min(0), updated.max(0))
        return updated


def native(q, *, consume=None):
    """Evaluate the open Blender scene. Stream solved world-space meshes in mm.

    consume(frame, points) receives just the parts with follow rules, in
    evaluated vertex order. Do not retain or edit the source scene here.
    """
    import bpy
    scene = bpy.context.scene
    names = q.get("parts") or [o.name for o in scene.objects if o.type == "MESH"
                              and o.visible_get() and not o.hide_render]
    if set(q.get("exclude", [])) - set(names):
        raise ValueError("排除项必须是场景中的可见网格")
    names = [k for k in names if k not in q.get("exclude", [])]
    objects = [scene.objects[k] for k in names]
    if not objects or any(o.type != "MESH" for o in objects):
        raise ValueError("请指定非空网格列表")
    contacts = [Contact(*pair) for pair in q.get("pairs", [])]
    relevant = {name for pair in q.get("pairs", []) for name in pair}
    rules = q.get("follow", [])
    affected = {r["part"] for r in rules}
    raw = [Contact(c.a,c.b) for c in contacts if affected.intersection((c.a,c.b))]
    for r in rules:
        relevant.update([r["part"], r["against"]])
        if "inner" in r:
            relevant.add(r["inner"])
    if relevant-set(names):
        raise ValueError(f"检查范围缺少部件 {sorted(relevant-set(names))}")
    for a, b in q.get("links", []) + q.get("pairs", []) + [(r["part"],r["against"]) for r in rules]:
        if a not in names or b not in names:
            raise ValueError(f"部件不在检查范围内 {a} / {b}")
    assembly = Assembly(q.get("links", []), q.get("tolerance_mm", 2), q.get("max_bind_mm", 5))
    raw_links = [link for link in assembly.links if affected.intersection(link)]
    before = Assembly(raw_links, assembly.tolerance, assembly.max_bind)
    tracked = {name for pair in raw_links for name in pair}
    follow = []
    scale = 1000 * scene.unit_settings.scale_length
    topology = {}
    for frame in range(scene.frame_start, scene.frame_end+1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        points, meshes, trees = {}, {}, {}
        for obj in objects:
            o = obj.evaluated_get(graph)
            data = o.data
            v = np.empty((len(data.vertices), 3), dtype='f')
            data.vertices.foreach_get("co", v.ravel())
            w = np.asarray(o.matrix_world, dtype='f') * scale
            v = points[obj.name] = v @ w[:3, :3].T + w[:3, 3]
            if obj.name in relevant:
                f = np.empty((len(data.loop_triangles), 3), dtype='i')
                data.loop_triangles.foreach_get('vertices', f.ravel())
                if not len(f):
                    raise ValueError(f"部件缺少三角面 {obj.name}")
                # Quads can change diagonal on deformation. Check polygon loops instead.
                indices = np.empty(len(data.loops), dtype='i')
                data.loops.foreach_get('vertex_index', indices)
                if not np.array_equal(indices, topology.setdefault(obj.name, indices)):
                    raise ValueError(f"碰撞网格拓扑发生变化 {obj.name} / {frame}")
                meshes[obj.name] = (v, f, v.min(0), v.max(0))
        if frame == scene.frame_start:
            follow = [Follow(r, meshes) for r in rules]
        for c in raw:
            c.visit(frame, meshes, trees)
        if tracked:
            before.visit(frame, {k:points[k] for k in tracked})
        for binding in follow:
            if frame != scene.frame_start or binding.method=="tuck":
                points[binding.a] = binding.apply(meshes, frame)
                trees.pop(binding.a, None)
        assembly.visit(frame, points, meshes)
        for c in contacts:
            c.visit(frame, meshes, trees)
        if consume is not None:
            consume(frame, {b.a: points[b.a] for b in follow})
    result = assembly.result()
    return dict(source=bpy.data.filepath, start=scene.frame_start, end=scene.frame_end,
                fps=scene.render.fps/scene.render.fps_base, assembly=result, contacts=[c.row for c in contacts],
                follow=[b.row for b in follow], raw_contacts=[c.row for c in raw],
                raw_links=before.result()["links"] if tracked else [],
                needs_review=result["needs_review"] or any(c.row["hit_frames"] for c in contacts)
                             or any(b.row["rejected_frames"] for b in follow))


if __name__ == "__main__":
    import sys
    print("FORM3D " + json.dumps(native(json.load(sys.stdin)), allow_nan=False))
