"""Measure shape, seams, contacts and visibility on a sampled pose."""

import igl
import numpy as np

from .camera import Camera
from .character_regions import group
from .validation import require


def surface(parts, d, key):
    mapping = group(parts, d, key)
    xyz = []
    faces = []
    ranges = []
    count = 0
    for n, ids in mapping.items():
        x, inv = np.unique(parts[n].f[ids], return_inverse=True)
        xyz.append(parts[n].v[x])
        faces.append(count + inv.reshape(-1, 3))
        ranges.append((n, ids))
        count += len(x)
    return np.vstack(xyz), np.vstack(faces), ranges


def address(ranges, i):
    for n, ids in ranges:
        if i < len(ids):
            return dict(part=n, triangle=int(ids[i]))
        i -= len(ids)
    raise ValueError("无对应接触三角面")


def proximity(a, f, b, g, threshold):
    """Exact triangle threshold query. Never pass when a search is incomplete."""
    from scipy.spatial import cKDTree

    candidates = []
    for x, faces, y, t in ((a, f, b, g), (b, g, a, f)):
        distances, ids, points = igl.point_mesh_squared_distance(x, y, t)
        v = int(distances.argmin())
        candidates.append((float(distances[v]) ** 0.5, v, int(ids[v])))
    upper = min(c[0] for c in candidates)
    if upper < threshold or not threshold:
        out = dict(below=upper < threshold, vertex_surface_mm=upper)
        if upper < threshold:
            side = int(candidates[1][0] < candidates[0][0])
            _, v, j = candidates[side]
            i = int(np.flatnonzero(((g if side else f) == v).any(axis=1))[0])
            out["near_pair"] = (j, i) if side else (i, j)
        return out
    ta, tb = a[f], b[g]
    ca, cb = ta.mean(1), tb.mean(1)
    ra = np.linalg.norm(ta - ca[:, None], axis=2).max(1)
    rb = np.linalg.norm(tb - cb[:, None], axis=2).max(1)
    tree = cKDTree(cb)
    for first in range(0, len(f), 128):
        sel = slice(first, first + 128)
        near = tree.query_ball_point(ca[sel], ra[sel] + rb.max() + threshold)
        for i, js in enumerate(near, first):
            if not js:
                continue
            js = np.asarray(js)
            keep = np.linalg.norm(cb[js] - ca[i], axis=1) < ra[i] + rb[js] + threshold
            for j in js[keep]:
                if np.any(np.maximum(ta[i].min(0) - tb[j].max(0), tb[j].min(0) - ta[i].max(0)) >= threshold):
                    continue
                if igl.simplex_simplex_squared_distance(ta[i], tb[j])[0] < threshold**2:
                    return dict(below=True, vertex_surface_mm=upper, near_pair=(i, int(j)))
    return dict(below=False, vertex_surface_mm=upper)


def contacts(parts, d, renderer):
    from igl.copyleft import cgal

    results = {}
    depths = {}
    for name, rule in d.get("contacts", {}).items():
        mode = rule["mode"]
        a, f, ar = surface(parts, d, rule["a"])
        b, g, br = surface(parts, d, rule["b"])
        gap = rule.get("gap_mm", 0)
        separation = np.maximum(a.min(0) - b.max(0), b.min(0) - a.max(0))
        if mode == "clear" and max(separation) > gap:
            results[name] = dict(
                mode=mode,
                parts=[rule["a"], rule["b"]],
                state="pass",
                triangle_pairs=0,
                gap_mm=gap,
                lower_bound_mm=float(max(separation)),
                below=False,
                enclosed=False,
            )
            continue
        hits = cgal.intersect_other(a, f, b, g, detect_only=True)[0]
        out = results[name] = dict(
            mode=mode, parts=[rule["a"], rule["b"]], triangle_pairs=len(hits), state="measured", gap_mm=gap
        )
        if len(hits):
            i, j = hits[0]
            out["example"] = [address(ar, i), address(br, j)]
        if mode == "allow":
            out["state"] = "allowed"
        elif mode == "clear":
            if len(hits):
                out["state"] = "fail"
            else:
                out.update(proximity(a, f, b, g, gap) if gap else dict(below=False))
                if "near_pair" in out:
                    i, j = out.pop("near_pair")
                    out["example"] = [address(ar, i), address(br, j)]
                # A fully enclosed component has no crossing triangles.
                inside = False
                for x, t, y, h in ((a, f, b, g), (b, g, a, f)):
                    if not len(igl.boundary_facets(h)[0]):
                        _, labels, _ = igl.connected_components(igl.adjacency_matrix(t))
                        seeds = np.unique(labels, return_index=True)[1]
                        inside |= bool(np.any(np.abs(igl.winding_number(y, h, x[seeds])) > 0.5))
                out.update(enclosed=inside, state="fail" if out["below"] or inside else "pass")
        elif mode == "fit":
            samples = np.sqrt(igl.point_mesh_squared_distance(a, b, g)[0])
            out.update(
                peak_mm=float(samples.max()),
                median_mm=float(np.median(samples)),
                state="review" if samples.max() > gap + 1e-5 else "pass",
            )
        elif mode == "internal":
            if not len(hits):
                out["state"] = "pass"
                continue
            # Triangle overlap alone does not say whether a mark is visible.
            views = rule.get("views", ["front", "three", "side", "back", "left", "top"])
            exposed = []
            points = []
            for i, j in hits:
                A, B = a[f[i]], b[g[j]]
                _, w, _ = igl.simplex_simplex_squared_distance(A, B)
                points.append(w @ A)
            points = np.asarray(points)
            from .camera import project

            for view in views:
                if view not in depths:
                    cam = Camera({"view": view, "size": [768, 768]}, parts)
                    depths[view] = cam, renderer.surface(parts, cam)
                cam, s = depths[view]
                x, y = np.rint(project(cam, points)).astype(int).T
                valid = (x >= 0) & (x < cam.size[0]) & (y >= 0) & (y < cam.size[1])
                visible = valid & (
                    ((points - cam.center) @ cam.axes[2])
                    >= s.depth[y.clip(0, cam.size[1] - 1), x.clip(0, cam.size[0] - 1)] - s.pitch
                )
                if visible.any():
                    i = int(np.flatnonzero(visible)[0])
                    exposed.append(dict(view=view, pixel=[int(x[i]), int(y[i])], point_mm=points[i].tolist()))
            out.update(
                visible=exposed, state=("review" if exposed else "hidden_samples") if views else "not_run"
            )
    return results


def seams(parts, d, mapping=None):
    result = {}
    rules = dict(d.get("seams", {}))
    for n, p in parts.items():
        for row in (p.origin or {}).get("_shared", []):
            rules["shared/" + n + "/" + row["part"]] = dict(a=n, b=row["part"], pairs=row["pairs"])
        row = (p.origin or {}).get("_shared_next")
        if row:
            rules["shared/" + n + "/" + row["part"]] = dict(a=n, b=row["part"], pairs=row["pairs"])
    inverse = {}
    for n, r in rules.items():
        p, q = parts[r["a"]], parts[r["b"]]
        a, b = np.array(r["pairs"]).T

        def remap(name, indices):
            if not mapping or name not in mapping:
                return indices
            if name not in inverse:
                inverse[name] = {int(v): i for i, v in enumerate(mapping[name])}
            require(all(i in inverse[name] for i in indices), "减面丢失接缝顶点", "roundtrip")
            return [inverse[name][i] for i in indices]

        a, b = remap(r["a"], a), remap(r["b"], b)
        dist = np.linalg.norm(p.v[a] - q.v[b], axis=1)
        peak = float(dist.max())
        item = result[n] = dict(
            peak_mm=peak,
            at=int(dist.argmax()),
            pairs=len(dist),
            state="pass" if peak <= r.get("tolerance_mm", 0.01) else "fail",
        )
        if p.skin is not None and q.skin is not None:

            def weights(row):
                return {int(i): float(w) for i, w in zip(row[:4], row[4:]) if w > 0}

            item["weight_mismatches"] = sum(weights(x) != weights(y) for x, y in zip(p.skin[a], q.skin[b]))
    return result


def shape(parts, base):
    result = {}
    for n, p in parts.items():
        q = base[n]

        def areas(x):
            a, b, c = x.v[x.f].transpose(1, 0, 2)
            return np.linalg.norm(np.cross(b - a, c - a), axis=1)

        before = areas(q)
        after = areas(p) if p is not q else before
        valid = before > 1e-10
        ratio = after[valid] / before[valid]
        worst = int(np.flatnonzero(valid)[ratio.argmin()]) if len(ratio) else None
        result[n] = dict(
            degenerate=int((after <= 1e-10).sum()),
            min_area_ratio=float(ratio.min()) if len(ratio) else None,
            most_compressed=worst,
            collapsed=int((ratio < 0.15).sum()),
            peak_mm=float(np.linalg.norm(p.v - q.v, axis=1).max()),
        )
        if (p.origin or {}).get("kind") == "body":
            from .body import joint_review

            result[n].update(joint_review(q, p))
        if (p.origin or {}).get("kind") == "limb":
            rings = np.asarray(p.origin["rings"])

            def section_area(v):
                x = v[rings]
                x = x - x.mean(axis=1, keepdims=True)
                return 0.5 * np.linalg.norm(np.cross(x, np.roll(x, -1, axis=1)).sum(axis=1), axis=1)

            sizes = section_area(p.v) / np.maximum(section_area(q.v), 1e-10)
            result[n].update(
                section_ratios=sizes.tolist(),
                joint_rows=p.origin["joint_rows"],
                worst_ring=int(sizes.argmin()),
                pinched=int((sizes < 0.6).sum()),
            )
        if (p.origin or {}).get("kind") == "hand":
            from igl.copyleft import cgal

            result[n]["self_intersections"] = len(
                cgal.remesh_self_intersections(p.v, p.f, detect_only=True)[2]
            )
            result[n]["tips_mm"] = {
                k: p.v[max(v[-1]) + 1].tolist() for k, v in p.origin["rings"].items() if k != "wrist"
            }
    return result


def face_gaps(parts):
    """Measure attachments in 3D, independent of the angle, hair and other occluders."""
    by_feature = {}
    for n, p in parts.items():
        o = p.origin or {}
        if o.get("kind") in ("eye", "mouth"):
            by_feature.setdefault((o["parent"], o.get("side", "mouth")), {})[o["region"]] = p
    results = {}
    for (owner, side), layers in by_feature.items():
        key = owner + "/" + side
        if side == "mouth":
            if "mouth" in layers and "columns" in layers["mouth"].origin:
                from igl.copyleft import cgal

                m = layers["mouth"]
                cols = m.origin["columns"]
                a = m.v[:cols]
                b = m.v[cols : 2 * cols][::-1]
                gap = np.linalg.norm(a - b, axis=1)
                expected = {"lip", "teeth", "lowerTeeth", "tongue"}
                missing = sorted(expected - layers.keys())
                hits = {}
                clearance = {}
                for name in ("teeth", "lowerTeeth", "tongue"):
                    if name not in layers:
                        continue
                    p = layers[name]
                    for n in ("mouth", "lip", "teeth", "lowerTeeth"):
                        if n not in layers or n == name:
                            continue
                        t = layers[n]
                        hit = cgal.intersect_other(p.v, p.f, t.v, t.f, detect_only=True)[0]
                        if len(hit):
                            hits[name + "/" + n] = len(hit)
                    clearance[name] = float(np.sqrt(igl.point_mesh_squared_distance(p.v, m.v, m.f)[0].min()))
                edge = (
                    float(np.linalg.norm(a - layers["lip"].v[-cols:], axis=1).max())
                    if "lip" in layers
                    else None
                )
                head = parts[owner]
                rim = np.r_[head.origin["rings"]["mouthLower"], head.origin["rings"]["mouthUpper"][::-1]]
                leak = float(np.linalg.norm(m.v[: 2 * cols] - head.v[rim], axis=1).max())
                results[key] = dict(
                    lip_edge_peak_mm=edge,
                    opening_mm=float(gap[cols // 2]),
                    skin_gap_mm=leak,
                    missing=missing,
                    crossings=hits,
                    wall_clearance_mm=clearance,
                    state="fail" if hits or missing or leak > 0.01 or edge > 0.01 else "pass",
                )
            elif {"mouth", "lip"} <= layers.keys():
                lower = layers["mouth"].v[:33]
                lip = layers["lip"].v[-33:]
                results[key] = dict(
                    lip_edge_peak_mm=float(np.linalg.norm(lower - lip, axis=1).max()),
                    opening_mm=float(np.linalg.norm(lower[16] - layers["mouth"].v[-17])),
                )
        elif {"sclera", "lashes"} <= layers.keys():
            p = layers["sclera"]
            cols = p.origin["columns"]
            edge = p.v[-cols:]
            lash = layers["lashes"]
            distances = np.sqrt(igl.point_mesh_squared_distance(edge, lash.v, lash.f)[0])
            results[key] = dict(
                lash_gap_mm=float(distances.max()),
                worst_column=int(distances.argmax()),
                center_height_mm=float(np.linalg.norm(p.v[cols // 2] - edge[cols // 2])),
            )
    return results


def visibility(parts, d, renderer, views):
    from .reference_metrics import region

    result = {}
    for key, role in d.get("roles", {}).items():
        if not role.get("hidden"):
            continue
        values = []
        for view in views:
            cam = Camera(dict(view=view, size=[512, 512]), parts)
            seen, hidden, _, _ = region(renderer, parts, d, dict(role=key), cam)
            values.append(dict(view=view, visible_px=int(seen.sum()), hidden_px=int(hidden.sum())))
        result[key] = dict(
            views=values,
            state="review"
            if any(x["visible_px"] for x in values)
            else "hidden_samples"
            if any(x["hidden_px"] for x in values)
            else "not_run",
        )
    return result
