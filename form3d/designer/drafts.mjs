// Draft sections are immutable between edits, including undo snapshots.
export function makeSnapshot(source) {
  return {
    structure: source.structure ?? null,
    unlocked: [...(source.unlocked ?? [])],
    openGroups: [...(source.openGroups ?? [])],
    released: [...(source.released ?? [])],
    frozen: [...(source.frozen ?? [])],
    recipe: { ...source.recipe },
    values: { ...source.values },
    locks: [...source.locks].sort(),
  };
}

export function structureRequest(structure, method, {name, format, meta} = {}) {
  switch (method) {
    case 'copy': return ['save', {name,structure}];
    case 'export': return ['export', {format,meta,structure}];
    case 'save':
    case 'apply': return ['structure', {action:'apply', ...structure}];
    case 'preview': return ['structure', {action:'preview', ...structure}];
    default: throw Error('未知的结构操作');
  }
}

export function meshPatch(rows, data, shown, original) {
  const positions = {}, normals = {...data.normals};
  for (const row of rows) {
    const name = row.name;
    if (data.positions?.[name]) positions[name] = data.positions[name];
    else if (shown[name] && original[name] === row.positions) {
      positions[name] = original[name];
      normals[name] = row.normals;
    }
  }
  return {positions,normals};
}

export function materialPatch(saved, current) {
  const before = saved?.parts ?? {}, after = current?.parts ?? {}, patch = {};
  for (const name of new Set([...Object.keys(before), ...Object.keys(after)])) {
    const source = before[name], spec = after[name];
    if (same(source, spec)) continue;
    if (!spec) { patch[name] = null; continue; }
    const part = patch[name] = {...spec};
    if (spec.layers) {
      const old = source?.layers ?? [];
      const ids = new Map(old.map((layer,i) => [layer.id,i]));
      part.layers = spec.layers.map((layer,i) => {
        const j = layer.id == null ? i : ids.get(layer.id);
        return same(layer,old[j]) ? j : layer;
      });
    }
  }
  return patch;
}

export async function transferImages(recipe, compact, request) {
  const result = structuredClone(recipe);
  const mapped = new Map();
  for (const spec of Object.values(result?.materials?.parts ?? {})) {
    for (const layer of spec.layers ?? []) {
      const value = layer.image;
      if (!value) continue;
      if (compact && !value.startsWith('data:')) throw Error('预设缺少内嵌贴图，请重新导出参数');
      if (!compact && value.startsWith('data:')) continue;
      if (!mapped.has(value)) {
        const row = await request('image', compact ? {image:value} : {ref:value});
        mapped.set(value, compact ? row.ref : row.image);
      }
      layer.image = mapped.get(value);
    }
  }
  return result;
}

export function unsavedProject(base, changed) {
  return !!base && (changed || (!base.path && (base.rev > 0 || base.axes_rev > 0)));
}

export function same(a, b) {
  return a === b || JSON.stringify(a) === JSON.stringify(b);
}
