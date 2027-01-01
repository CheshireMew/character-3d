import { el, title, note, btn, tools, card, check, label, field, dropdown, range } from './widgets.mjs';
import { Euler, Quaternion, MathUtils } from 'three';

const names = {
  blink: '闭眼',
  'blink.L': '闭左眼',
  'blink.R': '闭右眼',
  'smile.L': '左嘴角',
  'smile.R': '右嘴角',
  smile: '微笑',
  'surprise.L': '左眼惊讶',
  'surprise.R': '右眼惊讶',
  open: '张嘴',
  jawOpen: '张嘴',
  surprise: '惊讶',
  round: '圆唇',
  lookLeft: '向左看',
  lookRight: '向右看',
  lookUp: '向上看',
  lookDown: '向下看',
  'lookOut.L': '左眼外看',
  'lookIn.L': '左眼内看',
  'lookOut.R': '右眼外看',
  'lookIn.R': '右眼内看',
  aa: '口型 A',
  ih: '口型 I',
  ee: '口型 E',
  oh: '口型 O',
  ou: '口型 U',
};
const joints = {
  Head: '头部',
  Chest: '胸部',
  Hips: '骨盆',
  Spine: '脊柱',
  Neck: '颈部',
  UpperArm: '上臂',
  LowerArm: '前臂',
  Hand: '手',
  Eye: '眼球',
  Foot: '脚',
  Toe: '脚趾',
  Shoulder: '肩膀',
  UpperLeg: '大腿',
  LowerLeg: '小腿',
  wrist: '手腕',
};
function jointName(name) {
  const side = /(_L$|_Left)/.test(name) ? '左' : /(_R$|_Right)/.test(name) ? '右' : '';
  const slug = name
    .replace(/^body_/, '')
    .replace(/_[LR]$/, '')
    .replace(/^(Left|Right)_?/, '');
  const label = joints[slug] ?? joints[slug.charAt(0).toUpperCase() + slug.slice(1)];
  return label ? side + label + ' · ' + name : name;
}
const blank = () => ({ rotate: {}, translate: {}, expressions: {} });
const mix = (a, b, t) => a * (1 - t) + b * t;
// glTF rotation clips use quaternion interpolation. XYZ extrinsic Euler angles
// in Form3D correspond to Three's intrinsic ZYX order.
function interpolateRotation(from, to, t) {
  const quaternion = (a = [0, 0, 0]) =>
    new Quaternion().setFromEuler(new Euler(...a.map(MathUtils.degToRad), 'ZYX'));
  return new Euler()
    .setFromQuaternion(quaternion(from).slerp(quaternion(to), t), 'ZYX')
    .toArray()
    .slice(0, 3)
    .map((x) => Math.max(-180, Math.min(180, MathUtils.radToDeg(x))));
}
export function sample(keys, poses, time) {
  const right = keys.findIndex((r) => r[0] >= time);
  if (right <= 0) return structuredClone(poses[keys[right < 0 ? keys.length - 1 : 0][1]]);
  const [t0, p0] = keys[right - 1],
    [t1, p1] = keys[right];
  const a = poses[p0],
    b = poses[p1],
    t = (time - t0) / (t1 - t0),
    pose = blank();
  for (const property of Object.keys(pose)) {
    const x = a[property] ?? {},
      y = b[property] ?? {};
    for (const k of new Set([...Object.keys(x), ...Object.keys(y)])) {
      if (property === 'expressions') pose.expressions[k] = mix(x[k] ?? 0, y[k] ?? 0, t);
      else if (property === 'rotate') pose.rotate[k] = interpolateRotation(x[k], y[k], t);
      else pose[property][k] = [0, 1, 2].map((i) => mix(x[k]?.[i] ?? 0, y[k]?.[i] ?? 0, t));
    }
  }
  return pose;
}
export function mount(ctx) {
  const { panel, catalog } = ctx;
  panel.classList.add('studioPanel');
  let tab = 'expressions',
    pose = blank(),
    bone = catalog.bones.find((b) => ['Head', 'body_head'].includes(b)) ?? catalog.bones[0];
  let exprName = '',
    poseName = '',
    clipName = '',
    keyName = '',
    keys = [],
    at = 0,
    loop = false,
    time = 0;
  let playbackToken = 0,
    rate = 1;
  function stop() {
    playbackToken++;
    ctx.viewport.stopPlayback();
  }
  const namesOf = (k) => Object.keys(ctx.get()[k] ?? {});
  const allExpr = () => [...new Set([...namesOf('expressions'), ...catalog.expressions])];
  const preview = () => ctx.previewPose(pose);
  function update(fn) {
    const c = structuredClone(ctx.get());
    fn(c);
    ctx.set(c);
  }
  function reset() {
    pose = blank();
    ctx.previewPose();
    renderUI();
  }
  function setPose(next) {
    pose = { ...blank(), ...structuredClone(next) };
    preview();
    renderUI();
  }
  function store(group, name, value) {
    name = name.trim();
    if (!name || name.length > 64 || ['__proto__', 'constructor', 'prototype'].includes(name))
      return ctx.toast('请填写有效名称', true);
    if (group === 'expressions' && catalog.expressions.includes(name))
      return ctx.toast('名称与底模表情重复', true);
    update((c) => {
      (c[group] ??= {})[name] = structuredClone(value);
    });
    ctx.toast('已加入工程草稿，应用后写入版本');
    renderUI();
  }
  function saveMix() {
    const weights = {};
    for (const [k, v] of Object.entries(pose.expressions)) {
      if (!v) continue;
      const original = ctx.get().expressions?.[k] ?? { [k]: 1 };
      for (const [a, b] of Object.entries(original)) weights[a] = (weights[a] ?? 0) + v * b;
    }
    if (!Object.keys(weights).length) return ctx.toast('先设置一种表情的强度');
    store('expressions', exprName, weights);
  }
  function text(value, fn, ph) {
    const n = field(value, fn);
    n.placeholder = ph;
    n.maxLength = 64;
    n.oninput = () => fn(n.value);
    return n;
  }
  function renderExpressions() {
    panel.append(
      tools(
        text(exprName, (v) => (exprName = v), '新表情名称'),
        btn('保存表情', saveMix)
      )
    );
    if (namesOf('expressions').length) {
      panel.append(
        tools(
          ...namesOf('expressions').map((k) =>
            btn(k, () => {
              exprName = k;
              setPose({ ...pose, expressions: ctx.get().expressions[k] });
            })
          )
        )
      );
    }
    for (const name of allExpr()) {
      const short = name.replace(/^head\./, '');
      const slider = range(
        Object.hasOwn(ctx.get().expressions ?? {}, name) ? name : names[short] ?? short,
        0,
        100,
        1,
        Math.round((pose.expressions[name] ?? 0) * 100),
        (v) => {
          if (v) pose.expressions[name] = v / 100;
          else delete pose.expressions[name];
          preview();
        },
        '%'
      );
      slider.title = name;
      panel.append(slider);
    }
  }
  function renderBones() {
    if (!bone) {
      panel.append(note('该模板只有表情控制，没有可旋转的身体骨架。'));
      return;
    }
    panel.append(
      label(
        '骨骼',
        dropdown(
          catalog.bones.map((b) => [b, jointName(b)]),
          bone,
          (n) => {
            bone = n;
            renderUI();
          }
        )
      ),
      btn('复原这根骨骼', () => {
        delete pose.rotate[bone];
        delete pose.translate[bone];
        preview();
        renderUI();
      })
    );
    for (const [channel, max, unit] of [
      ['rotate', 180, '°'],
      ['translate', 150, ' mm'],
    ]) {
      const bucket = pose[channel];
      for (let i = 0; i < 3; i++)
        panel.append(
          range(
            (channel === 'rotate' ? '旋转 ' : '位移 ') + 'XYZ'[i],
            -max,
            max,
            1,
            Math.round(bucket[bone]?.[i] ?? 0),
            (v) => {
              (bucket[bone] ??= [0, 0, 0])[i] = v;
              if (!bucket[bone].some(Boolean)) delete bucket[bone];
              preview();
            },
            unit
          )
        );
    }
  }
  function timeline() {
    const poses = ctx.get().poses ?? {};
    panel.append(btn('静态复核', ctx.review));
    if (!Object.keys(poses).length) {
      panel.append(note('先在表情或骨骼页保存姿势，两个以上的关键帧可以组成动作。'));
      return;
    }
    if (!poses[keyName]) keyName = Object.keys(poses)[0];
    if (namesOf('clips').length) {
      panel.append(
        tools(
          ...namesOf('clips').map((name) =>
            btn(
              name,
              () => {
                const clip = ctx.get().clips[name];
                clipName = name;
                keys = structuredClone(clip.keys);
                loop = !!clip.loop;
                time = 0;
                at = keys.at(-1)[0] + 0.5;
                renderUI();
              },
              name === clipName
            )
          )
        )
      );
    }
    const t = field(at, (x) => (at = x), 'number');
    t.step = 0.1;
    t.min = 0;
    t.max = 600;
    panel.append(
      label(
        '姿势',
        dropdown(Object.keys(poses), keyName, (k) => (keyName = k))
      ),
      label('秒数', t),
      btn('写入关键帧', () => {
        if (!Number.isFinite(at) || at < 0 || at > 600) return ctx.toast('时间范围为 0 到 600 秒');
        keys = keys.filter(([sec]) => sec !== at);
        keys.push([at, keyName]);
        keys.sort((a, b) => a[0] - b[0]);
        at = Math.round((at + 0.5) * 100) / 100;
        renderUI();
      })
    );
    for (const [i, [sec, k]] of keys.entries())
      panel.append(
        tools(
          btn(sec.toFixed(2) + ' s · ' + k, () => {
            at = time = sec;
            keyName = k;
            setPose(poses[k]);
          }),
          btn('移除', () => {
            keys.splice(i, 1);
            renderUI();
          })
        )
      );
    if (keys.length >= 2) {
      const max = keys.at(-1)[0];
      time = Math.min(time, max);
      const timeline = range(
        '时间轴',
        0,
        max,
        0.01,
        time,
        (v) => {
          stop();
          time = v;
          pose = { ...blank(), ...sample(keys, poses, v) };
          preview();
        },
        ' s'
      );
      const options = { rate };
      const pause = btn('暂停', () => {
        options.paused = !options.paused;
        pause.textContent = options.paused ? '继续' : '暂停';
        if (!options.paused) ctx.viewport.resumePlayback();
      });
      pause.disabled = true;
      const speed = dropdown(
        [
          [0.25, '0.25×'],
          [0.5, '0.5×'],
          [1, '1×'],
          [1.5, '1.5×'],
          [2, '2×'],
        ],
        rate,
        (v) => {
          rate = options.rate = Number(v);
        }
      );
      speed.setAttribute('aria-label', '播放速度');
      const play = btn('播放动作', async () => {
        if (play.textContent !== '播放动作') {
          const playing = play.textContent === '停止';
          stop();
          if (playing) {
            pose = { ...blank(), ...sample(keys, poses, time) };
            preview();
          }
          play.textContent = '播放动作';
          return;
        }
        const clip = ctx.get().clips?.[clipName];
        if (!clip || JSON.stringify(clip.keys) !== JSON.stringify(keys) || !!clip.loop !== loop) {
          return ctx.toast('请先将时间轴保存为动作');
        }
        const token = ++playbackToken;
        options.start = time >= max - 0.001 ? 0 : time;
        options.paused = false;
        const end = () => {
          play.textContent = '播放动作';
          pause.disabled = true;
          pause.textContent = '暂停';
          if (token === playbackToken && panel.isConnected && tab === 'timeline') {
            pose = { ...blank(), ...sample(keys, poses, time) };
            preview();
          }
        };
        play.textContent = '取消播放';
        try {
          await ctx.play(
            clipName,
            loop,
            (t) => {
              time = Math.min(t, max);
              play.textContent = '停止';
              pause.disabled = false;
              timeline.querySelector('input').value = t;
              timeline.querySelector('output').textContent = t.toFixed(2) + ' s';
            },
            end,
            () => token === playbackToken,
            options
          );
        } catch (e) {
          end();
          ctx.toast(e.message, true);
        }
      });
      panel.append(
        timeline,
        tools(play, pause, speed),
        tools(
          check('循环', loop, (v) => (loop = v)),
          text(clipName, (v) => (clipName = v), '动作名称'),
          btn('保存动作', () => store('clips', clipName, { keys, loop }))
        ),
        note('拖动时间轴查看关键帧间的姿势。正式播放和带动作 GLB 导出沿用演播室的静态复核要求。')
      );
    }
  }
  function renderUI() {
    stop();
    panel.replaceChildren(
      tools(
        ...[
          ['expressions', '表情'],
          ['bones', '骨骼'],
          ['timeline', '关键帧'],
        ].map(([id, n]) =>
          btn(
            n,
            () => {
              tab = id;
              renderUI();
            },
            tab === id
          )
        )
      )
    );
    if (tab === 'timeline') {
      timeline();
      return;
    }
    const presets = catalog.presets.filter((p) =>
      tab === 'expressions' ? p.pose.expressions : p.pose.rotate
    );
    const items = tools(
      ...presets.map((p) => btn(p.label, () => setPose({ ...pose, ...p.pose }))),
      btn('复原预览', reset)
    );
    const saved = card(
      items,
      tools(
        text(poseName, (v) => (poseName = v), '姿势名称'),
        btn('保存姿势', () => store('poses', poseName, pose))
      )
    );
    if (namesOf('poses').length)
      saved.append(
        tools(
          ...namesOf('poses').map((name) =>
            btn(name, () => {
              poseName = name;
              setPose(ctx.get().poses[name]);
            })
          )
        )
      );
    panel.append(saved);
    if (tab === 'expressions') renderExpressions();
    else renderBones();
    panel.append(note('表情和关节滑杆只控制视口预览。保存表情或姿势后，再应用到工程。'));
  }
  function refresh() {
    pose = blank();
    keys = [];
    time = at = 0;
    renderUI();
  }
  renderUI();
  function showPose(name) {
    if (Object.hasOwn(ctx.get().poses ?? {}, name)) {
      poseName = name;
      setPose(ctx.get().poses[name]);
    }
  }
  return { refresh, dispose: stop, showPose };
}
