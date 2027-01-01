import { structureRequest } from './drafts.mjs';
import { $, action, dialog, download, el, entry, fail, loading, names, titles, toast } from './editor_ui.mjs';

export function createProjectFiles({ editor, request, preview, tools, syncPanel, unsaved, presetOut, populate, cancelImport }) {
  async function loadModel(action = 'model', data) {
    if (editor.busy) return;
    $('toast').hidden = true;
    editor.busy = true;
    preview.invalidate();
    cancelImport();
    loading('正在载入模型');
    try {
      const result = await request(action, data);
      await populate(result);
      $('menu').close();
    } catch (e) {
      if (editor.base) fail(e);
      else {
        dialog('载入工程失败');
        $('content').append(el('p', '', e.message));
        openTemplates();
      }
    } finally {
      editor.busy = false;
      loading();
      if (editor.base) syncPanel();
    }
  }

  function leave(fn) {
    if (!unsaved()) return fn();
    dialog('离开当前工程？');
    $('content').append(
      el('p', '', editor.base.path ? '未应用的调整将丢失。' : '这个工程还在内存中，切换后会丢失当前修改。')
    );
    action('放弃并继续', () => {
      $('menu').close();
      fn();
    });
  }
  function openTemplates() {
    $('content').append(el('h3', '', '新建角色'));
    entry('body', 'Sick · 全身底模', 'CC0 原配头发、服装、骨骼与表情', () =>
      leave(() => loadModel('new', { template: 'sick' }))
    );
    entry('body', 'Form3D · 原生全身', '参数化头部、身体、头发和配套服装', () =>
      leave(() => loadModel('new', { template: 'full' }))
    );
    entry('face', 'Form3D · 原生半身像', '参数化头部、短发、眼睛和衣领', () =>
      leave(() => loadModel('new', { template: 'native' }))
    );
  }
  async function projects() {
    if (editor.busy) return;
    dialog('工程与模板');
    if (editor.base) {
      entry('save', '另存工程', editor.base.path || '保留造型、全部版本和锁定状态', () => saveDialog());
      entry('import', '导入参数', '', () => $('presetFile').click());
      entry('download', '导出参数', 'JSON 文件，可交给外部 Agent', () => {
        presetOut().catch(fail);
        $('menu').close();
      });
    }
    openTemplates();
    try {
      const { projects } = await request('projects');
      if (!$('menu').open || $('menu').querySelector('h2').textContent !== '工程与模板') return;
      if (projects.length) {
        const scroll = el('div', 'scroll');
        $('content').append(el('h3', '', '本地工程'), scroll);
        for (const name of projects)
          entry('folder', name, '', () => leave(() => loadModel('open', { name })), scroll);
      }
    } catch (e) {
      fail(e);
    }
  }
  function sourceDialog() {
    if (!editor.base) return;
    dialog('模型来源');
    const info =
      editor.base.template === 'sick'
        ? 'Sick 全身底模及配套服装、头发与贴图。参数修改以这套角色为基础。'
        : editor.base.template === 'native'
          ? 'Form3D 程序生成的半身头像。发片、头部、眼睛、肩颈和衣领由本地参数生成。'
          : editor.base.template === 'full'
            ? 'Form3D 参数化生成的身体、五官、头发和服装。'
            : '使用工程中已经存在的几何和材质。';
    const content = $('content');
    content.append(el('p', '', info));
    for (const [k, v] of Object.entries(editor.base.credits)) {
      content.append(el('p', '', (v.credit || k) + ' · ' + v.license));
      if (/^https:\/\//.test(v.url)) {
        const a = el('a', '', '作者页面');
        a.href = v.url;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        content.append(a);
      }
    }
    content.append(
      el('h3', '', '工程位置'),
      el('p', '', editor.base.path || '仅保存在内存，点击“保存工程”写入本机。')
    );
  }

  function saveDialog() {
    dialog('保存工程');
    const field = el('input');
    field.type = 'text';
    field.maxLength = 64;
    field.placeholder = '工程名称';
    field.value = editor.base.project
      ? editor.base.project + ' 副本'
      : titles[editor.base.template] + ' ' + new Date().toLocaleDateString('sv-SE');
    $('content').append(el('p', '', '保存为独立的 .f3d 工程，保留已有版本。'), field);
    const submit = () => saveOrExport('copy', field.value.trim());
    action('保存', submit);
    field.select();
    field.onkeydown = (e) => {
      if (e.key === 'Enter') submit();
    };
    request('projects')
      .then(({ folder }) => {
        if (field.isConnected) field.after(el('h3', '', folder));
      })
      .catch(fail);
  }
  async function saveOrExport(method, name, format = 'glb', meta = {}) {
    if (!editor.base || editor.busy) return;
    if (tools.current?.unpreviewed) return fail(Error('结构参数已修改，请先预览或还原'));
    if (tools.current?.viewingHistory) return fail(Error('正在查看历史版本，请先恢复此版或还原预览'));
    if (method === 'save' && !editor.base.path) return saveDialog();
    if (method === 'copy' && !name) return fail(Error('请填写工程名称'));
    editor.busy = true;
    preview.invalidate();
    syncPanel();
    try {
      if (method === 'export') loading('正在检查并导出 ' + format.toUpperCase());
      const groups = new Set(
        editor.base.controls.filter((c) => editor.draft.values[c.id] !== editor.base.values[c.id]).map((c) => names[c.group])
      );
      for (const k of editor.touched()) groups.add(names[k]);
      const patch = editor.draft.structure ? null
        : { ...editor.diff(), label: groups.size ? '调整' + [...groups].join('、') : '更新参数锁定' };
      const structure = editor.draft.structure && structureRequest(editor.draft.structure,method,{name,format,meta});
      if (method === 'export') {
        const blob = await request(...(structure || ['export', { ...patch, format, meta }]));
        $('menu').close();
        download(
          blob,
          (editor.base.project || editor.base.template) +
            (groups.size || editor.draft.structure ? '-preview' : '-v' + editor.base.rev) +
            '.' +
            (format === 'anim' ? 'glb' : format)
        );
        toast('已导出当前造型，未写入新版本');
        return;
      }
      const copying = method === 'copy';
      if (structure) {
        const result = await request(...structure);
        await populate(result,'structure');
        if (copying) $('menu').close();
        toast(editor.base.path ? '已保存版本 ' + editor.base.rev : '已应用结构调整，请保存工程以保留修改');
        return;
      }
      const result = await request(copying ? 'save' : 'apply', copying ? { ...patch, name } : patch);
      editor.commit(result);
      preview.invalid = '';
      preview.packet = editor.base;
      if (editor.group !== 'motion') preview.pose = null;
      $('expression').value = '';
      if (!preview.pose) await preview.draw(editor.base);
      preview.expressions();
      if (copying) {
        $('menu').close();
        document.title = name + ' · Form3D';
        toast('已保存 ' + editor.base.project + '.f3d');
      } else
        toast(editor.base.path ? '已保存版本 ' + editor.base.rev : '已应用至版本 ' + editor.base.rev + '，请保存工程以保留修改');
    } catch (e) {
      fail(e);
    } finally {
      editor.busy = false;
      loading();
      syncPanel();
      if (preview.pose || method === 'export' || editor.changed()) preview.queue();
    }
  }

  function exportDialog() {
    if (!editor.base || editor.busy) return;
    dialog('导出模型');
    entry('download', 'GLB 模型', '可在通用 3D 软件中打开，保留骨骼和表情', () => saveOrExport('export'));
    if (Object.keys(editor.draft.recipe.motion?.clips ?? {}).length)
      entry('motion', '带动作 GLB', '需要先保存工程并通过静态复核', () => saveOrExport('export', null, 'anim'));
    if (!['sick', 'full'].includes(editor.base.template)) {
      $('content').append(el('p', '', 'VRM 导出支持 Sick 和 Form3D 原生全身模板。'));
      return;
    }
    entry('motion', 'VRM 1.0 角色', '全身骨骼、表情与发束弹簧', () => {
      dialog('导出 VRM 1.0');
      const name = el('input'),
        author = el('input');
      name.type = author.type = 'text';
      const fields = el('div', 'studioPanel'),
        meta = {};
      const choice = (key, label, options) => {
        const box = el('label'),
          select = el('select');
        for (const [k, text] of Object.entries(options)) select.add(new Option(text, k));
        box.append(el('span', '', label), select);
        fields.append(box);
        select.onchange = () => (meta[key] = select.value);
      };
      const toggle = (key, label, value) => {
        const box = el('label', 'chip'),
          opt = el('input');
        opt.type = 'checkbox';
        opt.checked = value;
        opt.onchange = () => (meta[key] = opt.checked);
        box.append(opt, document.createTextNode(label));
        fields.append(box);
      };
      fields.append(name, author);
      choice('avatarPermission', '使用者', {
        onlyAuthor: '仅作者',
        onlySeparatelyLicensedPerson: '另行获得授权的人',
        everyone: '所有人',
      });
      choice('commercialUsage', '商业用途', {
        personalNonProfit: '个人非营利',
        personalProfit: '允许个人营利',
        corporation: '允许企业使用',
      });
      choice('creditNotation', '署名', { required: '需要署名', unnecessary: '无需署名' });
      choice('modification', '改动权限', {
        prohibited: '禁止修改',
        allowModification: '允许修改',
        allowModificationRedistribution: '允许修改和再分发修改版',
      });
      toggle('allowRedistribution', '允许再分发原模型', false);
      toggle('mtoon', '适用的材质使用 MToon 卡通着色', true);
      name.placeholder = '角色名称';
      name.value = editor.base.project || titles[editor.base.template];
      author.placeholder = '作者署名';
      $('content').append(
        fields,
        el('p', '', '这些选项会写入 VRM 的许可信息。请按所用素材实际允许的范围选择。')
      );
      action('导出 VRM', () => {
        if (!name.value.trim() || !author.value.trim()) return fail(Error('请填写角色名称和作者署名'));
        saveOrExport('export', null, 'vrm', {
          ...meta,
          name: name.value.trim(),
          authors: [author.value.trim()],
          version: '1.0',
        });
      });
    });
  }

  return { projects, sourceDialog, saveOrExport, exportDialog, leave, loadModel };
}
