import { element } from './strand_widgets.mjs';
import { createStrandModel } from './strand_model.mjs';
import { createStrandPanel } from './strand_panel.mjs';
import { createOverlay } from './strand_overlay.mjs';

export { readStyle, protectGroups } from './strand_styles.mjs';
export {
  reflectLock, addSection, evenPoints, strokePoints, guideHit, guideLines,
  moveGuide, groupCage, shapeGroup, combGuide,
} from './strand_geometry.mjs';

export function mount(ctx) {
  const { panel, catalog } = ctx;
  if (!catalog?.enabled) {
    panel.replaceChildren(element('p', 'empty', '请先打开带头部或头皮的模型'));
    return { refresh() {}, dispose() {} };
  }
  const model = createStrandModel(ctx, {
    panelView: () => panelView(),
    render: () => overlay.render(),
  });
  const overlay = createOverlay(ctx, model, () => panelView());
  const panelView = createStrandPanel(ctx, model, overlay.render);

  function refresh() {
    model.stop();
    overlay.reset();
    model.load(ctx.get());
    panelView();
  }
  refresh();
  return {
    refresh, render: overlay.render,
    pick(name) {
      const match = /^hair\.strand\.([\w-]+)(?:\.mirror)?$/.exec(name);
      if (!match) return false;
      model.choose(match[1], true);
      return true;
    },
    dispose() {
      model.disposed = true;
      model.stop();
      overlay.dispose();
    },
  };
}
