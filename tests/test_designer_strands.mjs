import assert from 'node:assert/strict';
import test from 'node:test';
import { addSection, reflectLock, combGuide, evenPoints, groupCage, guideHit, guideLines, moveGuide, protectGroups,
  readStyle, shapeGroup, strokePoints } from '../form3d/designer/strands.mjs';

const locks = [12, 34, 58].map((x, i) => ({
  id: 'piece' + i, group: 'bob', visible: true, mirror: true,
  points: Array.from({length: 6}, (_, j) => [x, i * 14, 100 - j * 26]),
}));
const front = ([x, y, z]) => [x, -z];
const side = ([x, y, z]) => [y, -z];
const back = ([x, y, z]) => [-x, -z];

test('paint on a folded surface from either side and generate editable guides', () => {
  const grid = Array.from({length:7}, (_, i) => Array.from({length:7}, (_, j) =>
    [Math.abs(j - 3) * 12, (j - 3) * 4, 100 - i * 20]));
  assert.deepEqual(guideHit(grid, front, [18, -50], [0, -1, 0]), [18, -6, 50]);
  assert.deepEqual(guideHit(grid, back, [-18, -50], [0, 1, 0]), [18, 6, 50]);
  assert.equal(guideHit(grid, front, [44, -50], [0, -1, 0]), null);
  const paths = guideLines(grid, 3);
  assert.deepEqual(paths.map(p => p[0]), [grid[0][1], grid[0][3], grid[0][5]]);
  assert.ok(paths.every(p => p.length === 7 && p.at(-1)[2] === -20));
});

test('grid edits move nearby guides without moving roots, hidden locks or unrelated groups', () => {
  const guide = Array.from({length:7}, (_, i) => Array.from({length:7}, (_, j) =>
    [12 * j, 0, 100 - i * 26]));
  const g = {id:'bob', guide, guideRadius:36, guideFollow:true};
  const source = [...locks, {...locks[0], visible:false}, {...locks[0], group:'other'}];
  for (const [scope, count] of [['point', 1], ['row', 7], ['column', 7]]) {
    const result = moveGuide(g, source, 3, 1, [6, 0, -2], scope);
    assert.equal(result.guide.flat().filter((p, i) => p !== guide.flat()[i]).length, count);
    assert.deepEqual(result.strands[0].points[3], [18, 0, 20]);
    assert.deepEqual(result.strands[0].points[0], locks[0].points[0]);
    assert.deepEqual(result.strands.slice(-2), source.slice(-2));
  }
  assert.equal(moveGuide({...g, guideFollow:false}, source, 3, 1, [2, 0, 4], 'row').strands, source);
  assert.deepEqual(guide[3][1], [12, 0, 22]);
});

test('preset, reset and JSON merges cannot replace a locked group or move its locks', () => {
  const original = {preset:'original', groups:[], strands:[], base:{front:true,back:true}, protectEyes:true};
  const saved = {...original, groups:[{id:'bob', locked:true, region:'front', width:100}], strands:locks};
  const incoming = {...original, preset:'new', groups:[{id:'bob', width:123},{id:'free'}],
    strands:[{...locks[0], group:'free'}, {...locks[1], id:'newItem', group:'free'}]};
  const catalog = {enabled:true, presets:[{id:'original',config:original},{id:'new',config:incoming}]};
  for (const target of [undefined, {}, {preset:'new'}, incoming]) {
    const result = protectGroups(saved, target, catalog);
    assert.deepEqual(result.groups[0], saved.groups[0]);
    assert.deepEqual(result.strands.slice(0,3), locks);
    assert.equal(result.strands.filter(s=>s.id === locks[0].id).length, 1);
    if (!target?.preset) assert.equal(result.base.front, false);
  }
  assert.deepEqual(protectGroups({}, {}, catalog), {});
  assert.equal(original.base.front, true);
});

test('parametric styles contain independent locks without guide arrays', () => {
  const cfg = {preset:'original', groups:[{id:'front',region:'front'}],
    strands:[{id:'F0',group:'front',length:97,bend:-12,split:68}],
    base:{front:false,back:false}, foundation:true, protectEyes:true, parametric:{part:0}};
  const catalog = {format:'form3d-strands/1',presets:[{id:'original',config:{}}], regions:{front:'刘海'},
    limits:{group:{}}, defaults:{group:{region:'front'}}, parametric:{settings:{part:[-40,40]},
      limits:{length:[18,480],bend:[-80,80],split:[0,86]},defaults:{length:110,bend:0,split:0}}};
  const asset = {format:catalog.format,kind:'style',config:cfg};
  assert.equal(readStyle(asset,catalog).strands[0].split,68);
  cfg.parametric.version = 2;
  catalog.parametric.profiles = {leaf:'弧形',ridge:'偏锋'};
  Object.assign(catalog.parametric.defaults,{puff:3,twist:0,profile:'leaf'});
  Object.assign(catalog.parametric.limits,{puff:[0,24],twist:[-55,55]});
  Object.assign(cfg.strands[0],{profile:'ridge',puff:6,twist:18});
  assert.equal(readStyle(asset,catalog).strands[0].profile,'ridge');
  cfg.strands[0].twist=90;
  assert.throws(() => readStyle(asset,catalog));
  cfg.strands[0].twist=18;
  cfg.strands[0].points = [[0,0,0],[1,2,3]];
  assert.throws(() => readStyle(asset,catalog));
  delete cfg.strands[0].points;
  cfg.strands[0].split = 10;
  assert.throws(() => readStyle(asset,catalog));
});

test('main flow and linked mirror retain pinned roots and unrelated guides', () => {
  const mirrored = groupCage(locks, front, () => null, true);
  const ignored = { ...locks[0], id: 'hidden', visible: false };
  const result = shapeGroup([...locks, ignored], mirrored[3], 'flow', [8, 0, 4], .46);
  assert.equal(result.at(-1), ignored);
  for (let i = 0; i < 3; i++) {
    assert.deepEqual(result[i].points[0], locks[i].points[0]);
    assert.equal(result[i].points[3][0], locks[i].points[3][0] - 8);
    assert.equal(result[i].points[3][2], locks[i].points[3][2] + 4);
  }
});

test('outline follows rendered cross sections and reverses when seen from behind', () => {
  const section = (id, t) => {
    const [x, y, z] = locks.find(lock => lock.id === id).points[Math.round(5 * t)];
    return [[x - 6, y - 3, z], [x + 6, y + 3, z]];
  };
  for (const [project, edge, axis, sign, index] of [[front, 64, 0, 1, 2], [back, -6, 0, -1, 0], [side, 31, 1, 1, 2]]) {
    const handle = groupCage(locks, project, section)[3];
    assert.equal(project(handle.right)[0], edge);
    const result = shapeGroup(locks, handle, 'right', [axis ? 0 : sign * 24, axis ? 24 : 0, 0], .4);
    assert.equal(result[index].points[3][axis] - locks[index].points[3][axis], sign * 24);
    assert.ok(Math.abs(result[1].points[3][axis] - locks[1].points[3][axis]) > 5);
    assert.deepEqual(result[2 - index], locks[2 - index]);
  }
});

test('stroke resampling and brush conserve segment lengths', () => {
  const points = evenPoints([[0, 0, 0], [0, 0, 2], [0, 0, 40]], 5);
  assert.deepEqual(points.map(p => p[2]), [0, 10, 20, 30, 40]);
  const changed = combGuide(points, front, [0, -30], [12, 0, 0], 20, .9, false);
  assert.deepEqual(changed[0], points[0]);
  assert.ok(changed[3][0] > 5);
  for (let i = 1; i < changed.length; i++) {
    const length = Math.hypot(...changed[i].map((x, j) => x - changed[i - 1][j]));
    assert.ok(Math.abs(length - 10) < .02);
  }
});

test('redraw on the mirrored side replaces a guide and preserves its original root', () => {
  const old = [12, -7, 99];
  const stroke = [[-11, -5, 102], [-34, -52, 64], [-41, -79, 10]];
  const replaced = strokePoints(stroke, old, true);
  assert.deepEqual(replaced[0], old);
  assert.deepEqual(replaced.at(-1), [41, -79, 10]);
  assert.deepEqual(strokePoints(stroke)[0], stroke[0]);
  assert.equal(strokePoints([[3, 4, 2], [2, 4, 1]], old), null);
});

test('a mirrored fork swaps its rails, roll and short branch, leaving the original intact', () => {
  const s = {...locks[0], roll: 7, twist: -5, division: 32, stagger: -29, lift: 2,
    sections: [[0,70,124,100,9,38],[100,40,100,54,-1,16]], spans: [[0,22,5,2],[100,0,0,0]]};
  const q = reflectLock(s);
  assert.deepEqual(q.sections[0], [0,124,70,100,-9,38]);
  assert.deepEqual(q.spans[0], [0,22,-5,-2]);
  assert.deepEqual([q.twist,q.roll,q.division,q.stagger,q.lift], [5,-7,68,29,-2]);
  assert.equal(q.mirror, false);
  assert.deepEqual(reflectLock(q), {...s, mirror:false});
  assert.equal(addSection(q.sections, 1), 1);
  assert.deepEqual(q.sections[1], [50,112,55,77,-4,27]);
  assert.equal(s.sections.length, 2);
});

test('style and single-group JSON can cross templates, invalid fields fail before replacement', () => {
  const catalog = {format: 'form3d-strands/1', presets: [{id: 'softBob'}],
    regions: {back: '后发'}, profiles: {leaf: '叶片'}, kinds: {lock: '发束'},
    defaults: {group: {region: 'back'}, strand: {visible: true, mirror: false, profile: 'leaf', kind: 'lock', width: 20}},
    limits: {group: {}, strand: {width: [.8, 68]}}};
  const asset = {format: catalog.format, template: 'sick', kind: 'group', config: {groups: [{id: 'bob'}], strands: locks}};
  assert.deepEqual(readStyle(asset, catalog), asset.config);
  const style = {...asset, kind: 'style', config: {...asset.config, preset: 'softBob', foundation: true,
    base: {front: false, back: false}, protectEyes: true}};
  const parsed = readStyle(style, catalog);
  parsed.strands[0].width = 90;
  assert.equal(locks[0].width, undefined);
  assert.throws(() => readStyle({...style, config: parsed}, catalog));
  assert.throws(() => readStyle({...asset, config: {groups: [{id: 'wrong'}], strands: locks}}, catalog));
  Object.assign(catalog.defaults.strand,{sections:null,spans:null,split:0});
  catalog.limits.strand.split = [0,88];
  catalog.limits.section = [[0,100],[2,260],[2,260],[2,260],[-85,85],[-80,120]];
  const cfg = structuredClone(style.config);
  const wire = {...style, config:cfg};
  Object.assign(cfg.strands[0], {split:68,sections:[[0,89,120,50,7,88],[100,55,72,32,-8,4]]});
  assert.deepEqual(readStyle(wire,catalog),cfg);
  cfg.strands[0].split = 23;
  assert.throws(() => readStyle(wire,catalog));
  cfg.strands[0].split = 0;
  cfg.strands[0].sections[1][0] = 98;
  assert.throws(() => readStyle(wire,catalog));
});
