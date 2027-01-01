import { guideHit, dist, plus, delta, copy, mirror, moveGuide, shapeGroup, round, combGuide, strokePoints } from './strand_geometry.mjs';

export function bindGestures(ctx, model, { layer, drag, project, world, local, panelView, render }) {
  const { viewport } = ctx;
  const { brush, group, selected, members, save, add } = model;
  function pointer(event) {
    const b = layer.getBoundingClientRect();
    return [event.clientX - b.left, event.clientY - b.top];
  }
  function sample(pos, last) {
    if (brush.drawGuide && group().guide) {
      const hit = guideHit(group().guide, project, pos, viewport.viewDirection());
      if (hit) return hit;
      if (!last) return null;
      return local(viewport.unproject(...pos, world(last)));
    }
    const allowed = ctx.parts().map(o => o.name).filter(n =>
      ['head', 'face', 'scalp'].includes(n) || n.startsWith('hair.'));
    const hit = viewport.hit(...pos, allowed);
    if (!last) return hit && local(hit.point);
    const plane = local(viewport.unproject(...pos, world(last)));
    if (!hit) return plane;
    const actual = local(hit.point);
    // Hold depth when a stroke leaves the silhouette or crosses a distant surface.
    if (dist(plane, actual) > 24.) return plane;
    const raised = plus(actual, hit.normal, 2.5);
    return plus(plane, delta(raised, plane), .68);
  }

  function begin(event) {
    if (event.button !== 0 || drag.gesture || !group() || group().locked || !group().visible) return;
    const pos = pointer(event);
    const active = { id: event.pointerId, pos, before: copy(model.recipe), mode: model.mode };
    if (model.mode === 'guide') {
      if (!event.target.hasAttribute('data-row')) return;
      active.row = +event.target.getAttribute('data-row');
      active.col = +event.target.getAttribute('data-col');
      active.group = active.before.groups.find(g => g.id === model.ownerId);
      active.anchor = active.group.guide[active.row][active.col];
    } else if (model.mode === 'flow' || model.mode === 'outline') {
      if (!event.target.hasAttribute('data-station')) return;
      active.cage = +event.target.getAttribute('data-cage');
      active.station = +event.target.getAttribute('data-station');
      active.kind = event.target.getAttribute('data-handle');
      active.handle = drag.cages[active.cage][active.station];
      active.anchor = active.handle[active.kind];
    } else if (model.mode === 'edit') {
      if (!event.target.hasAttribute('data-knot')) return;
      model.knot = +event.target.getAttribute('data-knot');
      active.flipped = event.target.hasAttribute('data-mirror');
      active.anchor = selected().points[model.knot];
      if (active.flipped) active.anchor = mirror(active.anchor);
      if (!model.knot && !brush.rootFree) { panelView(); ctx.toast('发根已固定，可在形状中开启移动发根'); return; }
    } else if (model.mode === 'draw' || model.mode === 'redraw') {
      let at = sample(pos);
      if (model.mode === 'redraw') {
        const item = selected();
        const root = item.points[0];
        active.flipped = item.mirror && dist(project(mirror(root)), pos) < dist(project(root), pos);
        if (!brush.rootFree) {
          active.anchor = root;
          const pin = active.flipped ? mirror(root) : root;
          // A pinned root may be behind the visible shell or off the grid.
          if (!at || dist(pos, project(pin)) < 12) at = pin;
        }
      }
      if (!at) { ctx.toast(brush.drawGuide && group().guide ? '请从引导网格内起笔' : '请从头皮或发面起笔'); return; }
      active.points = [at];
    } else if (model.mode !== 'comb') return;
    event.preventDefault();
    event.stopPropagation();
    drag.gesture = active;
    layer.setPointerCapture(event.pointerId);
    render();
  }
  function move(event) {
    const pos = pointer(event);
    if (model.mode === 'comb') drag.brushPoint = pos;
    if (!drag.gesture || drag.gesture.id !== event.pointerId) {
      if (model.mode === 'comb') render();
      return;
    }
    const a = drag.gesture;
    if (dist(pos, a.pos) < 2 && !a.moved) return;
    a.moved = true;
    if (a.mode === 'draw' || a.mode === 'redraw') {
      const last = a.points.at(-1);
      if (dist(project(last), pos) < 3) return;
      const next = sample(pos, last);
      if (dist(next, last) > .5) a.points.push(next);
      render();
      return;
    }
    if (a.mode === 'guide') {
      const anchor = world(a.anchor);
      const offset = delta(local(viewport.unproject(...pos, anchor)), local(viewport.unproject(...a.pos, anchor)));
      const result = moveGuide(a.group, a.before.strands, a.row, a.col, offset, brush.guideScope);
      group().guide = result.guide;
      model.recipe.strands = result.strands;
    } else if (a.mode === 'flow' || a.mode === 'outline') {
      const anchor = world(a.anchor);
      a.offset = delta(local(viewport.unproject(...pos, anchor)), local(viewport.unproject(...a.pos, anchor)));
      model.recipe.strands = shapeGroup(a.before.strands, a.handle, a.kind, a.offset, brush.influence, event.shiftKey);
    } else if (a.mode === 'edit') {
      const point = local(viewport.unproject(...pos, world(a.anchor)));
      selected().points[model.knot] = round(a.flipped ? mirror(point) : point);
    } else if (a.mode === 'comb') {
      const anchor = world([0, 0, 0]);
      const d = delta(local(viewport.unproject(...pos, anchor)), local(viewport.unproject(...a.pos, anchor)));
      model.recipe.strands = a.before.strands.map(s => {
        if (s.group !== model.ownerId || !s.visible) return s;
        const near = Math.min(...s.points.map(p => dist(project(p), a.pos)));
        const flip = s.mirror && s.points.some(p => dist(project(mirror(p)), a.pos) < near);
        const points = combGuide(s.points, p => project(flip ? mirror(p) : p), a.pos,
          flip ? mirror(d) : d, brush.radius, brush.strength, event.shiftKey);
        return { ...s, points };
      });
    }
    save(true, false);
  }
  function finish(event) {
    if (!drag.gesture || event.pointerId !== drag.gesture.id) return;
    const a = drag.gesture;
    drag.gesture = null;
    if (layer.hasPointerCapture(a.id)) layer.releasePointerCapture(a.id);
    if (event.type === 'pointercancel') {
      model.recipe = a.before;
      if (a.moved && a.mode !== 'draw' && a.mode !== 'redraw') save();
      else render();
      return;
    }
    if (!a.moved) { panelView(); return; }
    if (a.mode === 'draw' || a.mode === 'redraw') {
      const points = strokePoints(a.points, a.anchor, a.flipped);
      if (!points) { ctx.toast('请从发根到发尾画一条稍长的曲线'); render(); return; }
      if (a.mode === 'redraw') {
        selected().points = points;
        model.mode = 'edit';
        model.knot = 1;
        save();
        return;
      }
      add({ name: '手绘 ' + (members().length + 1), points, mirror: brush.mirrorDraw, layer: 3 });
      model.mode = 'draw';
      panelView();
    } else save();
  }

  layer.addEventListener('pointerdown', begin);
  layer.addEventListener('pointermove', move);
  layer.addEventListener('pointerup', finish);
  layer.addEventListener('pointercancel', finish);
  layer.addEventListener('pointerleave', () => { if (!drag.gesture) { drag.brushPoint = null; render(); } });
}
