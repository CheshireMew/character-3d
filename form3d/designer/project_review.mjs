import { $, action, button, dialog, el, fail, toast } from './editor_ui.mjs';

export function createReview({ editor, request, preview, tools, edit }) {
  async function reviewDialog() {
    if (!editor.base.path || editor.changed()) return toast('请先保存当前造型和动作', true);
    dialog('静态复核');
    const container = $('content');
    const info = el('p', '', '正在核对复核记录…');
    container.append(info);
    try {
      const report = await request('review_status', {});
      if (!info.isConnected) return;
      info.textContent = report.ready ? '当前版本已通过独立复核，可以播放和导出动作。' : report.reason;
      let pending = false;
      for (const t of report.tasks) {
        const verdict = { open: '待修改', pending: '待独立复核', accepted: '已通过', blocked: '需补充资料' }[
          t.state
        ];
        pending ||= !t.renewable && t.state === 'pending' && t.rev === report.rev;
        const row = el('div', 'studioCard');
        row.append(el('strong', '', '版本 ' + t.rev + ' · ' + t.title + ' · ' + (t.renewable ? '请重新出图复核' : verdict)));
        if (t.note) row.append(el('p', '', t.reviewer + '　' + t.note));
        if (t.path && !t.renewable) {
          const path = el('input');
          path.readOnly = true;
          path.value = t.path;
          path.title = t.path;
          path.onclick = () => path.select();
          row.append(
            path,
            button('photo', '查看复核图', '', async () => {
              try {
                const result = await request('review_image', { task: t.task });
                if (!row.isConnected) return;
                const img = el('img');
                img.alt = t.title;
                img.src = 'data:image/png;base64,' + result.data;
                img.style.width = '100%';
                row.querySelector('img')?.remove();
                row.append(img);
              } catch (e) {
                fail(e);
              }
            })
          );
        }
        container.append(row);
      }
      if (report.ready) return;
      if (pending) {
        container.append(
          el('p', '', '请由未参与本次制作的复核者查看四视图，通过 MCP 或 review_verdict 记录结论。')
        );
        action('刷新状态', reviewDialog);
        return;
      }
      const field = el('input');
      field.placeholder = '全部制作者，用逗号分隔';
      container.append(field, el('p', '', '生成当前版本的正面、斜侧、侧面和背面图，并登记到工程。'));
      action('提交独立复核', async () => {
        const authors = field.value
          .split(/[,，]/)
          .map((a) => a.trim())
          .filter(Boolean);
        if (!authors.length) return fail(Error('请填写制作者'));
        const btn = container.querySelector('.primary');
        btn.disabled = true;
        try {
          await request('review_submit', { authors });
          if (field.isConnected) await reviewDialog();
        } catch (e) {
          fail(e);
        } finally {
          btn.disabled = false;
        }
      });
    } catch (e) {
      fail(e);
    }
  }
  function freezeDialog() {
    if (!editor.base || editor.busy) return;
    if (editor.draft.structure || tools.current?.unpreviewed) return toast('请先应用或还原结构预览',true);
    dialog('保护部件');
    const selected = new Set(editor.draft.frozen);
    $('content').append(el('p', '', '勾选的部件会冻结。连带修改网格、贴图、骨骼或权重的操作也会被拒绝。'));
    const box = el('div', 'scroll protect-list');
    for (const id of new Set([...selected, ...preview.rows.map((p) => p.name)])) {
      const opt = el('input');
      opt.type = 'checkbox';
      opt.checked = selected.has(id);
      opt.onchange = () => (opt.checked ? selected.add(id) : selected.delete(id));
      const row = el('label');
      row.append(opt, document.createTextNode(id));
      box.append(row);
    }
    $('content').append(box);
    action('确认选择', () => {
      edit(() => {
        for (const k of editor.draft.frozen)
          if (!selected.has(k) && editor.base.frozen.includes(k) && !editor.draft.released.includes(k))
            editor.draft.released.push(k);
        editor.draft.frozen = [...selected].sort();
      });
      $('menu').close();
    });
  }

  return { reviewDialog, freezeDialog };
}
