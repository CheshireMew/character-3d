import test from 'node:test';
import assert from 'node:assert/strict';
import {makeSnapshot, materialPatch, meshPatch, structureRequest, transferImages, unsavedProject} from './drafts.mjs';
import {guardScope, mount} from './structure.mjs';
import {createSession} from './editor_session.mjs';
import {createClient} from './editor_client.mjs';
import {createPreview} from './editor_preview.mjs';

function project(session = 'demo') {
  return { session, rev: 2, axes_rev: 7, parts: [], expressions: [],
    locks: ['body'], frozen: ['head'], recipe: {}, values: { width: 4 } };
}

test('undo survives a save, but history and unlocked groups never cross projects', () => {
  const editor = createSession();
  editor.open(project());
  const before = makeSnapshot(editor.draft);
  editor.draft.values.width = 9;
  editor.draft.unlocked.push('body');
  editor.draft.released.push('head');
  editor.draft.openGroups.push('bangs');
  editor.draft.recipe.strands = {preset: 'bob'};
  editor.remember(before);
  const patch = editor.diff();
  assert.deepEqual(patch.relock, ['body']);
  assert.deepEqual(patch.refreeze, ['head']);
  assert.deepEqual(patch.unlock_strand_groups, ['bangs']);
  editor.commit({rev: 3, values: patch.values, recipe: patch.recipe});
  assert.equal(editor.changed(), false);
  assert.equal(editor.travel(true), true);
  assert.equal(editor.draft.values.width, 4);
  assert.equal(editor.base.values.width, 9);
  assert.equal(editor.travel(false), true);
  assert.equal(editor.draft.values.width, 9);
  editor.open(project('other'));
  assert.equal(editor.canUndo || editor.canRedo, false);
  assert.deepEqual(editor.draft.openGroups, []);
});

test('project requests include the latest model and axis revisions, preview only the model revision', async () => {
  const editor = createSession();
  editor.open(project());
  const request = createClient(editor, async (url, options) => ({
    ok: true, json: () => ({url, ...JSON.parse(options.body)}),
  }));
  assert.deepEqual(await request('preview', {}), {url:'/api/preview', session:'demo', if_rev:2});
  editor.commit({rev: 4, axes_rev: 8});
  assert.deepEqual(await request('save', {name:'copy'}),
    {url:'/api/save', session:'demo', if_rev:4, if_axes_rev:8, name:'copy'});
});

test('an older preview cannot overwrite the last requested draft', async t => {
  const original = globalThis.document;
  t.after(() => { globalThis.document = original; });
  globalThis.document = {getElementById: () => ({value:''})};
  const editor = createSession();
  editor.open(project());
  const drawn = [];
  let completeFirst;
  const first = new Promise(resolve => { completeFirst = resolve; });
  const preview = createPreview({
    editor, status() {}, renderTool() {},
    viewport: {setScene: ({parts}) => drawn.push(parts[0].name)},
    request: (_, data) => data.values.width === 5 ? first :
      {replacements: [{name:'final'}], expressions:[]},
  });
  preview.reset(editor.base);
  editor.draft.values.width = 5;
  preview.queue();
  editor.draft.values.width = 6;
  const done = preview.waitForFrame();
  completeFirst({replacements: [{name:'stale'}], expressions:[]});
  assert.equal(await done, true);
  assert.deepEqual(drawn, ['final']);
});

test('hair axis revisions are independent of the character revision', () => {
  const initial = {path:'', rev:0, axes_rev:0};
  assert.equal(unsavedProject(initial,false),false);
  assert.equal(unsavedProject({...initial,axes_rev:1},false),true);
  assert.equal(unsavedProject({...initial,axes_rev:1,path:'saved.f3d'},false),false);
  assert.equal(unsavedProject({...initial,path:'saved.f3d'},true),true);
});

test('a selected vertex never changes the requested guard channel', () => {
  for (const channel of ['material','uv','normal','rig','expression','whole']) {
    assert.deepEqual(guardScope(channel,[3]),{channels:[channel]});
  }
  assert.deepEqual(guardScope('shape',[3]),{vertices:[3],max_mm:0});
  assert.deepEqual(guardScope('shape',[]),{channels:['shape']});
  assert.deepEqual(guardScope('front',[3]),{vertices:[3],view:'front'});
});

test('the validated structural steps survive undo, redo, save, copy and draft export', () => {
  const before = makeSnapshot({locks:[],recipe:{},values:{}});
  const structure = {steps:[{kind:'shade',part:'body'}],label:'surface'};
  const draft = makeSnapshot(before);
  draft.structure = structure;
  const redo = makeSnapshot(draft);
  assert.equal(before.structure,null);
  for (const method of ['apply','save']) {
    assert.deepEqual(structureRequest(redo.structure,method),['structure',{action:'apply',...structure}]);
  }
  assert.deepEqual(structureRequest(redo.structure,'preview'),['structure',{action:'preview',...structure}]);
  assert.deepEqual(structureRequest(redo.structure,'copy',{name:'character'}),['save',{name:'character',structure}]);
  assert.deepEqual(structureRequest(redo.structure,'export',{format:'glb',meta:{}}),
    ['export',{format:'glb',meta:{},structure}]);
});

test('a failed structural commit keeps the preview available for retry', async t => {
  const buttons = new Map(), fields = new Map();
  function element(tag) {
    return {
      tagName:tag.toUpperCase(), classList:{add(){}}, style:{}, options:[],
      add(o){this.options.push(o); this.value ??= o.value;},
      setAttribute(key,name){if(key==='aria-label')fields.set(name,this);},
      append(child){child.parentElement=this; if(child.tagName==='BUTTON')buttons.set(child.textContent,child);},
      replaceChildren(){},
    };
  }
  const old = {document:globalThis.document,Option:globalThis.Option};
  t.after(()=>Object.assign(globalThis,old));
  globalThis.document = {createElement:element};
  globalThis.Option = class {constructor(text,value){this.value=value;}};
  let staged, warning;
  const tool = mount({
    panel:element('aside'),overlay:element('div'),parts:()=>[{name:'body'}],
    stagedStructure:()=>staged, stageStructure:value=>{staged=value;},
    clearStructure:()=>{staged=null;}, structureStatus(){}, toast:message=>{warning=message;},
    async structure(data) {
      if (data.action==='state') return {state:{},history:[]};
      if (data.action==='apply') throw Error('stale');
      return {results:[{kind:'guard',result:{}}],changes:{},packet:{}};
    },
  });
  await Promise.resolve();
  const mode=fields.get('操作');
  mode.value='guard'; mode.onchange();
  tool.pick('body',{vertex:4,point:[0,0,0]});
  const channel=fields.get('保护');
  channel.value='uv'; channel.onchange();
  await buttons.get('预览').onclick();
  const preview=staged;
  assert.deepEqual(preview.steps,[{kind:'guard',part:'body',id:'body.uv',channels:['uv']}]);
  await buttons.get('保存版本').onclick();
  assert.equal(warning,'stale');
  assert.equal(staged,preview);
  assert.equal(buttons.get('保存版本').disabled,false);
  await buttons.get('还原预览').onclick();
  assert.equal(staged,null);
});

test('normal-only previews restore the exact original normals on cancellation', () => {
  const rows=[{name:'body',positions:'base',normals:'authored'}];
  const update=meshPatch(rows,{positions:{body:'base'},normals:{body:'edited'}},{},{body:'base'});
  assert.equal(update.normals.body,'edited');
  const restore=meshPatch(rows,{},update.positions,{body:'base'});
  assert.deepEqual(restore,{positions:{body:'base'},normals:{body:'authored'}});
});

test('layer changes reuse unchanged layers and presets carry portable image data', async () => {
  const image='data:image/png;base64,AAAA', ref='form3d-image:test';
  const source={materials:{parts:{head:{layers:[{id:'a',image},{id:'b',image}]},other:{roughness:.4}}}};
  const calls=[];
  const request=async (path,data)=>{
    calls.push([path,data]);
    return data.image ? {ref} : {image};
  };
  const compact=await transferImages(source,true,request);
  assert.deepEqual(await transferImages(compact,false,request),source);
  assert.equal(calls.length,2);
  const current=structuredClone(compact.materials);
  current.parts.head.layers.reverse();
  current.parts.head.layers[0].opacity=.4;
  assert.deepEqual(materialPatch(compact.materials,current),{head:{layers:[{id:'b',image:ref,opacity:.4},0]}});
  assert.deepEqual(materialPatch(compact.materials,undefined),{head:null,other:null});
});
