// World coordinates are Form3D millimetres. A saved guide is relative to the
// head, so that the same recipe can be used on portraits of different sizes.
export const copy = value => structuredClone(value);
export const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
export const delta = (p, q) => p.map((x, i) => x - q[i]);
export const plus = (p, d, k = 1) => p.map((x, i) => x + d[i] * k);
export const dist = (p, q) => Math.hypot(...delta(p, q));
export const round = p => p.map(x => Math.round(x * 100) / 100);
export const mirror = ([x, y, z]) => [-x, y, z];
const easing = x => x * x * (3 - 2 * x);
const stationCount = 6;

export function cumulative(points) {
  const lengths = [0];
  for (let i = 1; i < points.length; i++) lengths.push(lengths[i - 1] + dist(points[i], points[i - 1]));
  return lengths;
}

export function reflectLock(item) {
  const q = copy(item);
  q.mirror = false;
  q.points = q.points.map(mirror);
  if (q.roll != null) q.roll *= -1;
  if (q.twist != null) q.twist *= -1;
  if (q.sections) q.sections = q.sections.map(([at,l,r,d,a,h]) => [at,r,l,d,-a,h]);
  if (q.spans) q.spans = q.spans.map(([at,x,y,z]) => [at,x,-y,-z]);
  if (q.division != null) q.division = 100 - q.division;
  if (q.stagger != null) q.stagger *= -1;
  if (q.lift != null) q.lift *= -1;
  return q;
}

export function addSection(data, current) {
  if (data.length >= 32) return current;
  let index = Math.min(current, data.length - 2);
  if (data[index + 1][0] - data[index][0] < .21) {
    index = data.findIndex((v,i) => i < data.length - 1 && data[i+1][0] - v[0] >= .21);
  }
  const next = round(data[index].map((v,j) => (v + data[index+1][j]) * .5));
  data.splice(index + 1, 0, next);
  return index + 1;
}

export function evenPoints(points, count) {
  const length = cumulative(points);
  let j = 1;
  return Array.from({ length: count }, (_, i) => {
    const target = length.at(-1) * i / (count - 1);
    while (j < points.length - 1 && length[j] < target) j++;
    return round(plus(points[j - 1], delta(points[j], points[j - 1]),
      (target - length[j - 1]) / Math.max(1e-8, length[j] - length[j - 1])));
  });
}

export function strokePoints(stroke, anchor = null, flipped = false) {
  const source = flipped ? stroke.map(mirror) : stroke;
  const size = cumulative(source).at(-1);
  if (size < 5.) return null;
  const points = evenPoints(source, clamp(Math.round(size / 30.) + 2, 4, 15));
  if (anchor) {
    const shift = delta(anchor, points[0]);
    // Ease out the root correction to keep the first segment continuous.
    for (let i = 1; i < points.length; i++) {
      const weight = 1 - easing(clamp(i / ((points.length - 1) * .42), 0, 1));
      points[i] = round(plus(points[i], shift, weight));
    }
    points[0] = anchor;
  }
  return points.every((p, i) => !i || dist(p, points[i - 1]) > .05) ? points : null;
}

export function guideHit(grid, project, pos, direction) {
  // Orthographic projection preserves barycentric coordinates on each facet.
  // Where the surface folds in view, take the frontmost hit.
  const uv = grid.map(strip => strip.map(project));
  const side = (a, b) => a[0] * b[1] - a[1] * b[0];
  let best = null, front = -Infinity;
  for (let i = 0; i < 6; i++) for (let j = 0; j < 6; j++) {
    for (const [u, v] of [[i, j + 1], [i + 1, j]]) {
      const a = uv[i][j], b = delta(uv[i + 1][j + 1], a), c = delta(uv[u][v], a);
      const det = side(b, c);
      if (Math.abs(det) < 1e-6) continue;
      const p = delta(pos, a);
      const s = side(p, c) / det, t = side(b, p) / det;
      if (s < -1e-6 || t < -1e-6 || s + t > 1.000001) continue;
      const origin = grid[i][j];
      const xyz = plus(plus(origin, delta(grid[i + 1][j + 1], origin), s), delta(grid[u][v], origin), t);
      const depth = xyz.reduce((sum, x, k) => sum + x * direction[k], 0);
      if (depth > front) { front = depth; best = xyz; }
    }
  }
  return best;
}

export function guideLines(grid, count) {
  // Bias alternate tips a little across the grid to avoid a comb-shaped hem.
  return Array.from({length: count}, (_, i) => grid.map((strip, j) => {
    const x = clamp((i + .5 + .20 * (i % 2 ? -1 : 1) * (j / 6) ** 3) * 6 / count, 0, 6);
    const k = Math.min(5, Math.floor(x));
    return round(plus(strip[k], delta(strip[k + 1], strip[k]), x - k));
  }));
}

export function moveGuide(g, locks, row, col, offset, scope) {
  // The drawing surface is serialized independently. Edit the existing
  // control points once per gesture so they can still be individually combed.
  const pins = [];
  const guide = g.guide.map((strip, i) => strip.map((p, j) => {
    if ((scope !== 'column' && i !== row) || (scope !== 'row' && j !== col)) return p;
    pins.push(p);
    return round(plus(p, offset).map(v => clamp(v, -1800, 1800)));
  }));
  const strands = !g.guideFollow ? locks : locks.map(s => {
    if (s.group !== g.id || !s.visible) return s;
    const points = s.points.map((p, index) => {
      if (!index) return p;
      const near = point => Math.min(...pins.map(anchor => dist(point, anchor)));
      const distance = near(p), flipped = s.mirror ? near(mirror(p)) : Infinity;
      const weight = easing(clamp(1 - Math.min(distance, flipped) / g.guideRadius, 0, 1));
      return !weight ? p : round(plus(p, flipped < distance ? mirror(offset) : offset, weight)
        .map(v => clamp(v, -1800, 1800)));
    });
    return { ...s, points };
  });
  return { guide, strands };
}

const mean = pts => pts.reduce((sum, p) => plus(sum, p, 1 / pts.length), [0, 0, 0]);

// Measure the rendered cross sections in the current view. A linked pair has
// two cages so its handles never cancel one another at the symmetry plane.
export function groupCage(items, project, section, flipped = false) {
  const locks = items.filter(s => s.visible && (!flipped || s.mirror));
  if (!locks.length) return [];
  const samples = locks.map(s => ({ id: s.id, points: evenPoints(s.points, stationCount) }));
  return Array.from({ length: stationCount }, (_, i) => {
    const t = i / (stationCount - 1);
    const rings = samples.map(s => {
      const ring = section(s.id, t) || [s.points[i]];
      return flipped ? ring.map(mirror) : ring;
    });
    const centers = rings.map(mean);
    const xs = centers.map(c => project(c)[0]);
    const lo = Math.min(...xs), span = Math.max(...xs) - lo;
    const edges = rings.flat().map(p => ({ p, x: project(p)[0] }));
    const left = edges.reduce((a, b) => a.x < b.x ? a : b);
    const right = edges.reduce((a, b) => a.x > b.x ? a : b);
    const weights = new Map();
    for (let j = 0; j < locks.length; j++) {
      const u = span < 1. ? .5 : clamp((xs[j] - lo) / span, 0, 1);
      weights.set(locks[j].id, { flow: 1, left: span < 1. ? 1 : 1 - easing(u), right: span < 1. ? 1 : easing(u) });
    }
    return { t, left: left.p, right: right.p, flow: mean(centers), weights, flipped };
  });
}

// Bake each multi-lock gesture into the editable guides, preserving every root
// and using the pointer-down state throughout a drag, including mirrored views.
export function shapeGroup(items, handle, kind, offset, radius, all = false) {
  const movement = handle.flipped ? mirror(offset) : offset;
  return items.map(row => {
    const amount = handle.weights.get(row.id)?.[kind];
    if (!row.visible || !amount || Math.hypot(...movement) < .005) return row;
    const source = row.points.length < 5 ? evenPoints(row.points, stationCount) : row.points;
    const lengths = cumulative(source);
    const points = source.map((p, i) => {
      if (!i) return row.points[0];
      const u = lengths[i] / Math.max(.01, lengths.at(-1));
      const pin = easing(clamp(u / .2, 0, 1));
      const influence = all ? 1 : easing(clamp(1 - Math.abs(u - handle.t) / radius, 0, 1));
      const weight = pin * influence * amount;
      return weight ? round(plus(p, movement, weight).map(x => clamp(x, -1800, 1800))) : p;
    });
    return { ...row, points };
  });
}

export function combGuide(points, project, center, motion, radius, strength, smooth) {
  const edited = [points[0]];
  for (let i = 1; i < points.length; i++) {
    const p = points[i];
    const q = clamp(1 - dist(project(p), center) / radius, 0, 1);
    const weight = q * q * (3 - 2 * q) * strength * Math.min(1, i * 2 / points.length);
    const d = smooth && i < points.length - 1
      ? delta(plus(points[i - 1], delta(points[i + 1], points[i - 1]), .5), p)
      : smooth ? [0, 0, 0] : motion;
    const toward = delta(plus(p, d, weight), edited[i - 1]);
    const size = Math.hypot(...toward);
    const rest = dist(p, points[i - 1]);
    edited.push(size < 1e-5 ? plus(edited[i - 1], delta(p, points[i - 1]))
      : plus(edited[i - 1], toward, rest / size));
  }
  return edited.map(round);
}
