import { same, materialPatch, makeSnapshot, unsavedProject } from './drafts.mjs';

export const recipeKeys = ['sculpt', 'strands', 'wardrobe', 'materials', 'motion'];
export const toolKeys = [...recipeKeys, 'structure'];

// Each project keeps its own history. Saving a revision keeps the undo stack,
// while switching to another project replaces it along with the baseline.
export function createSession() {
  let base = null, draft;
  const undo = [], redo = [];
  function open(data) {
    base = data;
    draft = makeSnapshot(base);
    undo.length = redo.length = 0;
  }
  function commit(data) {
    Object.assign(base, data);
    resetDraft();
  }
  function resetDraft() {
    draft = makeSnapshot(base);
  }
  function travel(backwards) {
    const [from, to] = backwards ? [undo, redo] : [redo, undo];
    if (!from.length) return false;
    to.push(makeSnapshot(draft));
    draft = from.pop();
    return true;
  }
  function touched() {
    return recipeKeys.filter((k) => !same(base.recipe?.[k], draft.recipe[k]));
  }

  function changed() {
    return (
      base &&
      (!!draft.structure || !same(draft.frozen, base.frozen) ||
        touched().length > 0 ||
        !same(draft.values, base.values) ||
        !same(draft.locks, base.locks))
    );
  }
  function isLocked(c) {
    return draft.locks.includes(c.id) || draft.locks.includes(c.group);
  }
  function hasGroup(g) {
    return (
      g === 'structure' ||
      base.controls.some((c) => c.group === g) ||
      (toolKeys.includes(g) && base.catalog?.[g] && base.catalog[g].enabled !== false)
    );
  }
  function diff() {
    const sections = touched();
    return {
      ...(draft.openGroups.length && sections.includes('strands')
        ? { unlock_strand_groups: draft.openGroups }
        : {}),
      values: draft.values,
      recipe: Object.fromEntries(sections.filter(k => k !== 'materials').map((k) => [k, draft.recipe[k] ?? {}])),
      ...(sections.includes('materials') ? {material_patch:materialPatch(base.recipe.materials,draft.recipe.materials)} : {}),
      refreeze: draft.released.filter((n) => base.frozen.includes(n) && draft.frozen.includes(n)),
      relock: draft.unlocked.filter((n) => base.locks.includes(n) && draft.locks.includes(n)),
      freeze: draft.frozen.filter((n) => !base.frozen.includes(n)),
      release: base.frozen.filter((n) => !draft.frozen.includes(n)),
      lock: draft.locks.filter((k) => !base.locks.includes(k)),
      unlock: base.locks.filter((k) => !draft.locks.includes(k)),
    };
  }
  function remember(before) {
    if (!same(before, draft)) {
      undo.push(before);
      if (undo.length > 100) undo.shift();
      redo.length = 0;
    }
  }

  return {
    open, commit, resetDraft, travel, remember, changed, diff, touched, isLocked, hasGroup,
    busy: false, group: 'face',
    get base() { return base; },
    get draft() { return draft; },
    get canUndo() { return undo.length > 0; },
    get canRedo() { return redo.length > 0; },
    unsaved: (pending) => unsavedProject(base, changed() || pending),
  };
}
