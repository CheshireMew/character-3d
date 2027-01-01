import { plus, delta, groupCage, dist, mirror } from './strand_geometry.mjs';
import { svg } from './strand_widgets.mjs';
import { bindGestures } from './strand_gestures.mjs';

export function createOverlay(ctx, model, panelView) {
  const { catalog, viewport, overlay } = ctx;
  const { group, selected, members, brush } = model;
  const drag = { gesture: null, cages: [], brushPoint: null };
  const meshCache = new WeakMap();
  const layer = svg('svg', { class: 'strand-layer', width: '100%', height: '100%' });
  overlay.append(layer);
  const world = p => plus(catalog.origin, p, catalog.scale);
  const local = p => delta(p, catalog.origin).map(x => x / catalog.scale);
  const project = p => viewport.project(world(p));

  function gridView(content) {
    const points = group().guide.map(strip => strip.map(project));
    const path = samples => content.append(svg('polyline', {
      points:samples.map(p => p.join(',')).join(' '), fill:'none', stroke:'#30cddd',
      'stroke-width':1.5, opacity:model.mode === 'guide' ? .82 : .61, 'pointer-events':'none',
    }));
    for (let i = 0; i < 7; i++) {
      path(points[i]);
      path(points.map(strip => strip[i]));
    }
    if (model.mode !== 'guide') return;
    points.forEach((strip, i) => strip.forEach(([cx, cy], j) => {
      const active = drag.gesture?.mode === 'guide' && (drag.gesture.row === i || brush.guideScope === 'column') &&
        (drag.gesture.col === j || brush.guideScope === 'row');
      content.append(svg('circle', { cx, cy, r: active ? 6 : 4.5, fill:active ? '#df8a2c' : '#078598',
        stroke:'#fff', 'stroke-width':1.6, 'pointer-events':'all', cursor:'move', 'data-row':i, 'data-col':j }));
    }));
  }
  function sections() {
    const byName = new Map(ctx.parts().map(p => [p.name, p]));
    const { sides, samples } = catalog.mesh;
    return (id, t) => {
      const row = byName.get('hair.strand.' + id);
      if (!row?.positions) return null;
      if (!meshCache.has(row)) {
        const floats = raw => raw instanceof Float32Array ? raw :
          new Float32Array(Uint8Array.from(atob(raw), c => c.charCodeAt(0)).buffer);
        const data = floats(row.positions);
        const buckets = Array.from({length:samples},() => []);
        const uv = row.uv && floats(row.uv);
        for (let i = 0; i < row.vertices; i++) {
          const sample = row.vertices === samples * sides + 2 ? Math.floor(i / sides) :
            uv ? Math.round(uv[i * 2 + 1] * (samples - 1)) : samples;
          if (buckets[sample]) buckets[sample].push(i * 3);
        }
        meshCache.set(row, {data,buckets});
      }
      const {data,buckets} = meshCache.get(row);
      const at = Math.round(t * (samples - 1));
      const indices = buckets[at].length ? buckets[at] : buckets[at - 1] || [];
      return indices.length ? indices.map(j => local([data[j], data[j + 1], data[j + 2]])) : null;
    };
  }
  function drawGroup(content) {
    const locks = members();
    const section = sections();
    drag.cages = [groupCage(locks, project, section), groupCage(locks, project, section, true)];
    const rendered = [];
    for (const [index, cage] of drag.cages.entries()) {
      if (!cage.length) continue;
      const color = index ? '#008f98' : '#7946e3';
      const visible = (kind, i) => {
        const item = cage[i];
        if (drag.gesture?.offset && drag.gesture.cage === index && drag.gesture.station === i && drag.gesture.kind === kind)
          return plus(drag.gesture.anchor, drag.gesture.offset);
        return item[kind];
      };
      for (const kind of ['left', 'right', 'flow']) {
        const active = model.mode === 'flow' ? kind === 'flow' : kind !== 'flow';
        const pts = cage.map((_, i) => project(visible(kind, i)));
        const points = pts.map(p => p.join(',')).join(' ');
        content.append(svg('polyline', { points, fill: 'none', stroke: '#fff',
          'stroke-width': active ? 4 : 2, opacity: active ? .84 : .3, 'pointer-events': 'none' }));
        content.append(svg('polyline', { points, fill: 'none', stroke: color, 'stroke-width': active ? 2 : 1.3,
          'stroke-linejoin': 'round', 'stroke-dasharray': active ? 'none' : '4 4', opacity: active ? 1 : .7,
          'pointer-events': 'none' }));
        if (!active) continue;
        for (let i = 0; i < pts.length; i++) {
          const [cx, cy] = pts[i];
          if (rendered.some(p => dist(p, pts[i]) < 10)) continue;
          rendered.push(pts[i]);
          const attrs = { fill: i ? color : '#d98a29', stroke: '#fff', 'stroke-width': 2,
            'pointer-events': i ? 'all' : 'none', cursor: i ? 'move' : 'default',
            'data-station': i, 'data-cage': index, 'data-handle': kind };
          const point = model.mode === 'flow'
            ? svg('circle', { ...attrs, cx, cy, r: i ? 6.5 : 4 })
            : svg('rect', { ...attrs, x: cx - 5, y: cy - 5, width: 10, height: 10,
              transform: 'rotate(45 ' + cx + ' ' + cy + ')' });
          content.append(point);
        }
      }
    }
  }

  function render() {
    if (model.disposed) return;
    if (model.recipe.parametric) { layer.replaceChildren(); return; }
    const content = document.createDocumentFragment();
    if (model.mode === 'comb' || model.mode === 'draw' || model.mode === 'redraw') {
      content.append(svg('rect', { width: '100%', height: '100%', fill: 'transparent',
        'pointer-events': 'auto', cursor: 'crosshair' }));
    }
    const trace = (points, opacity, editable, flipped = false) => {
      const pts = points.map(p => project(flipped ? mirror(p) : p));
      content.append(svg('polyline', { points: pts.map(p => p.join(',')).join(' '), fill: 'none',
        stroke: flipped ? '#51dcde' : '#cfbcff', 'stroke-width': editable ? 2.5 : 1.6,
        'stroke-linejoin': 'round', opacity, 'pointer-events': 'none' }));
      if (editable) pts.forEach(([cx, cy], i) => {
        const circle = svg('circle', { cx, cy, r: model.knot === i ? 6.5 : 5,
          fill: !i && !brush.rootFree ? '#e29835' : model.knot === i ? '#734ada' : '#fff',
          stroke: model.knot === i ? '#fff' : '#6942c6', 'stroke-width': 2,
          'pointer-events': 'all', cursor: i || brush.rootFree ? 'move' : 'pointer', 'data-knot': i });
        if (flipped) circle.setAttribute('data-mirror', 'true');
        content.append(circle);
      });
    };
    if (group()?.guide && (model.mode === 'guide' || (['draw','redraw'].includes(model.mode) && brush.drawGuide))) gridView(content);
    if (model.mode === 'redraw' && selected()?.visible && group()?.visible) {
      const item = selected();
      for (const flip of item.mirror ? [false, true] : [false]) {
        trace(item.points, .75, false, flip);
        const [cx, cy] = project(flip ? mirror(item.points[0]) : item.points[0]);
        content.append(svg('circle', {cx, cy, r:6, fill:'#e29835', stroke:'#fff', 'stroke-width':2,
          'pointer-events':'none', 'data-pin':flip ? 'mirror' : 'root'}));
      }
    }
    if (model.mode === 'comb' && group()?.visible) {
      for (const s of members().filter(q => q.visible)) {
        trace(s.points, .48, false);
        if (s.mirror) trace(s.points, .48, false, true);
      }
      if (drag.brushPoint) content.append(svg('circle', { cx: drag.brushPoint[0], cy: drag.brushPoint[1],
        r: brush.radius, fill: '#7753dc15', stroke: '#8156dd', 'pointer-events': 'none' }));
    }
    if (['flow', 'outline'].includes(model.mode) && group()?.visible) drawGroup(content);
    if (model.mode === 'edit' && selected()?.visible && group()?.visible) {
      const item = selected();
      if (item.mirror) trace(item.points, .85, true, true);
      trace(item.points, 1., true);
    }
    if (drag.gesture?.points) trace(drag.gesture.points, 1., false);
    layer.replaceChildren(content);
  }

  bindGestures(ctx, model, { layer, drag, project, world, local, panelView, render });
  return {
    render,
    reset() { drag.gesture = null; },
    dispose() { layer.remove(); },
  };
}
