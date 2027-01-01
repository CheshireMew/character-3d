"""Measure and reproject blade surfaces for both skin and blade fitting."""

import igl
import numpy as np


def norm(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    return x / np.maximum(norm(x)[..., None], 1.0e-12)


def triangles(quad, tri):
    return np.vstack((quad[:, [0, 1, 2]], quad[:, [0, 2, 3]], tri)).astype(np.int64)


def volume(v, f):
    a, b, c = v[f].transpose(1, 0, 2)
    return np.sum((a - v.mean(0)) * np.cross(b - a, c - a)) / 6


def samples(img, tex):
    # Read the original albedo around the nearest valid UV islands, in linear light.
    h, w, _ = img.shape
    x, y = (tex * [w, -h] - 0.5).T
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    u, v = x - i, y - j
    res = 0
    for k, l in ((0, 0), (0, 1), (1, 0), (1, 1)):
        wgt = (u if k else 1 - u) * (v if l else 1 - v)
        col = img[(j + l) % h, (i + k) % w, ::-1] / 255.0
        linear = np.where(col < 0.04045, col / 12.92, ((col + 0.055) / 1.055) ** 2.4)
        res += linear * wgt[:, None]
    return res


def reproject(vertices, faces, blade, layers, images, center):
    """Sample in linear light before interpolation across separate UV islands."""
    v, q, t = blade["v"], blade["quad"], blade["tri"]
    f = triangles(q, t)
    loops = np.r_[q.ravel(), t.ravel()]
    mid = np.vstack([v[q].mean(1), v[t].mean(1)])
    normals = unit(np.nan_to_num(igl.per_vertex_normals(v, f)))
    face_n = unit(np.vstack([normals[q].mean(1), normals[t].mean(1)]))
    tree = igl.AABB()
    tree.init(vertices, faces)

    def closest(points):
        _, near, p = tree.squared_distance(vertices, faces, points)
        x, y, z = vertices[faces[near]].transpose(1, 0, 2)
        n = np.cross(y - x, z - x)
        n /= np.maximum(1.0e-16, np.sum(n * n, axis=1, keepdims=True))
        a = ((p - x) * np.cross(z - x, n)).sum(1)
        b = ((p - x) * np.cross(n, y - x)).sum(1)
        bc = np.clip(np.stack([1 - a - b, a, b], 1), 0, 1)
        return near, bc / np.maximum(bc.sum(1)[:, None], 1.0e-8)

    near, bc = closest(v)
    mid_near, midbc = closest(mid)
    adj = igl.adjacency_matrix(f).astype(float).tocsr()
    adj.data /= np.repeat(np.asarray(adj.sum(1)).ravel(), np.diff(adj.indptr))

    def blur(x, w):
        return x + w * (adj.dot(x) - x)

    data = {"near": near.astype("i"), "weight": bc.astype("f")}
    for i, name in enumerate(("UVMap", "UV_Paint")):
        tex = layers[:, i]
        uv = (tex[near] * bc[:, :, None]).sum(1)
        if name in images:
            value = blur(blur(samples(images[name], uv), 0.45), 0.28)
            data["albedo" + str(i)] = np.c_[value, np.ones(len(v))].astype("f")
        ctr = (tex[mid_near] * midbc[:, :, None]).sum(1)
        ref = np.repeat(ctr, [4] * len(q) + [3] * len(t), axis=0)
        corners = uv[loops]
        seams = norm(ref - corners) > 0.018
        corners[seams] = ref[seams]
        data[name] = corners.astype("f")
    data["inside"] = np.sum(face_n * (mid - center), axis=1) < 0
    cosine = (normals * unit(v - center)).sum(1)
    data["gain"] = (0.72 + 0.28 * np.clip((cosine + 0.72) / 0.9, 0, 1)).astype("f")
    return data
