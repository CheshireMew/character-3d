# GLB 与 VRM 1.0 独立动态贴合

[Playback](studio/motion/playback.mjs) 用 Three.js 播放角色。每次更新先撤销上一帧的贴合，再应用当前动作、表情、骨骼覆盖和次级运动，最后用变形后的表面修正部件。外部程序可以新建动作、跳转时间或实时输入骨骼姿态。规则与模型的网格和骨架绑定，换动作或混合表情无需重新采样。

普通播放器可以忽略场景自定义数据。要得到自动修正，请用 Form3D 播放，或在宿主中接入下面的模块。Blender 几何节点不会自动转为播放规则。导出时拆分材质、合并网格或重排顶点后，应按导出模型重新选择部件。

## 直接验证夜希

从 character-3d 根目录运行。验证使用本机 `local.json` 中的 `node` 和 `modules`，后者指向含 `node_modules` 的目录。需要带 `registerHooks` 的 Node.js、本地 `three`、VRM 所需的 `@pixiv/three-vrm`，以及 Python 的 NumPy 和含 CGAL 接口的 libigl。独立播放本身只依赖前端模块。

```powershell
python -X utf8 -B -m form3d --file form3d/examples/nyxie-playback-glb.json
python -X utf8 -B -m form3d --file form3d/examples/nyxie-playback-vrm.json
node form3d/studio/test-playback-fit.mjs
```

[GLB 示例](examples/nyxie-playback-glb.json) 使用 Fusion10-Lite-R1 的合并眼部网格和灯笼袖。[VRM 示例](examples/nyxie-playback-vrm.json) 使用 Midnight-Cat-v10 的人形骨架、表情管理器和分材质袖子。两个版本的顶点编号和网格名称不同。每份示例只有六条规则，覆盖双眉、双上睫毛和左右袖。最后一条命令在绑定后创建新动作，加入混合表情，再倒放、重播和关闭，检查实际顶点和还原结果。

`live_fit` 默认在内存中把规则放进默认场景的 `extras.form3dLiveFit`，再用独立播放器读取。可以在请求顶层增加 `"out": "actor-live.glb"` 或 `"out": "actor-live.vrm"` 持久化规则。路径应指向已有目录中的新文件，扩展名与源文件一致。程序保留原二进制数据及其他场景字段，另存后启动新进程复查第一组姿势。重新验证已内嵌的文件只需传 `op`、`source` 和可选的 `checks`。

## 一起交付贴合规则和衣层

在 character-3d 根目录可直接组合现有两份配置。在 PowerShell 中运行以下命令，先不生成模型副本。把 `glb` 换成 `vrm` 可检查另一个版本。

```powershell
@'
import json
from pathlib import Path
from form3d.session import Session
kind = "glb"
base = Path("form3d/examples")
job = json.loads((base/f"nyxie-playback-{kind}.json").read_text("utf8"))
job["contact_map"] = str(base/f"nyxie-layers-{kind}.json")
with Session() as session:
    result = session.execute(job)
    for check in result["checks"]:
        print(check["input"], check["contacts"]["watch"])
    print(result["totals"], result["needsReview"], result["failures"])
'@ | python -X utf8 -B -
```

`contact_map` 读入含 `contacts` 的 JSON 文件。若文件还含 `ground`，一同写到 `extras.form3dGround`。也可直接在请求顶层传 `contacts` 对象。两种写法选一。支持只配衣层。未传的规则保留来源文件中的配置，提供新规则会替换对应整组。显式传 `contacts: false` 可在保留局部贴合的同时停用衣层。给 `out` 指定新的同格式路径才实际落盘，随后用新进程从文件独立检查第一个姿势。播放时用 `new Playback(asset)`，无须再次提交侧边配置。

### 按部件验收

下面是 `contacts` 对象的例子。将网格名和上限换成角色的实际要求。未要求硬性上限时，只填每组的前三个字段即可查看对照。

```json
{
  "solver":"realtime",
  "layers":["Leg",{"name":"Skirt","self":true},"Train"],
  "watch":[
    {"id":"leg","parts":["Skirt","Train"],"against":["Leg"],"maxCrossings":0},
    {"id":"fold","parts":["Skirt"],"against":["Skirt"],"noRegression":true}
  ]
}
```

- `parts` 在外，`against` 在内，按两组的所有组合检查。自交填相同部件并启用 `self`。同名网格用 `{"name":"Cloth","primitive":1}` 区分。未找到、名称不唯一、未启用或排除的组合均报错。空结果不算通过。
- 每个姿势的 `contacts` 列出总对数、实际检查自交和封闭体内部的对数、分组与退步明细。`maxCrossings` 约束单组相交面片对合计，`maxInside` 只用于明确执行封闭体外侧检查的组合。没有内部检查的零值不能证明面片都在体外。
- `noRegression` 逐对限制相交和内部点数，不能用另一处改善抵消。实时衣层与仅绑定状态对比，精确模式与本帧求解前对比。`worseThanRaw` 另标出最终比原始更差的部件对。显式上限或不退步要求失败时，结果列出姿势序号和组名，不写 `out`。只观察的组允许报告残余问题。配置中的 `watch` 与衣层一同保存。
- `totals` 只汇总局部贴合，整件衣物看 `checks[].contacts`。`passed` 只回答显式条件是否通过，`needsReview` 涵盖其他发现。普通播放只处理碰撞，需要逐面数据时才调用 `contactReview(player.contacts)`（导出自 `motion/contact-audit.mjs`）。调用应在该帧求值后、切换姿势前。

## 完整材质连续播放

从 character-3d 根目录运行 `python -X utf8 -B -m form3d.test_playback_reel both`。可将 `both` 换成 `glb` 或 `vrm`。需要项目配置的 Chromium headless shell 与 WebGL 2，路径由演播室运行环境解析。使用原文件的材质和纹理，GLB 混合挥手、托腮、大笑和致谢，VRM 在标准化骨架上连续转头、转身和抬臂。两者同时测试非对称眨眼、眉毛、情绪与口型。

1. 根据实际经过时间播放 6 秒，1280 × 720，使用 `requestAnimationFrame`。预热、逐帧检测与视频编码不计入测速。输出 GPU、材质、纹理、三角面、启用加速的表面和实测平均帧率。`frame` 为相邻帧开始时间差，`cpu` 为动画和绘制提交耗时，`fit` 为贴合耗时。三个数组分别给出中位数、95 分位和最大值，单位为毫秒。窗口合成、显示器刷新和其他进程都会影响实际帧率。
2. 同样的连续输入默认以每秒 30 帧重放，共 180 帧。从 Three.js 回读蒙皮顶点，与求解位置核对，并逐帧检测六个选区和承托面的相交。`step` 表示相邻帧修正向量变化的最大长度，`acceleration` 是最大二阶差分。两者都包含动作过渡。`reversal` 用连续两步路径长度之和减去净位移长度，再除以二，量出短时折返。每帧取该区最差顶点，`reversal95` 报告这些值的 95 分位，单位为毫米。

`--fps 0` 只测速，`--audit-only` 只逐帧检查。加 `--video` 可同步保存逐帧检查的无声 MP4，`--stills 26 71 116` 可指定导出帧。产物放在 `artifacts/.temp/form3d/live-fit`，视频使用新的文件名。视频按固定帧率编码，实时速度以第一轮的输出为准。

## 多层衣物和自碰撞

在原有双眉、双睫毛和两袖规则上，加载 [GLB 衣层](examples/nyxie-layers-glb.json) 或 [VRM 衣层](examples/nyxie-layers-vrm.json)。以下代码在加载角色后、开始播放前执行一次。动作、骨骼和表情仍由宿主实时提供。更换服装或网格拓扑时需要重新配置衣层。

```js
const kind = asset.userData.vrm ? 'vrm' : 'glb';
const json = async name => (await fetch('./form3d/examples/nyxie-' + name + '-' + kind + '.json')).json();
const [recipe, mapping] = await Promise.all([json('playback'), json('layers')]);
const player = new Playback(asset, {version: 1, follow: recipe.follow}, mapping);
player.frame(seconds, {expressions, pose});
renderer.render(scene, camera);
const sample = player.contacts.report;
```

如果模型有内嵌的贴合规则，可用 `new Playback(asset, undefined, mapping)`。衣层也可写到场景的 `extras.form3dContacts`。播放结束调用 `player.dispose()` 还原网格。第三方查看器需接入这些模块才能执行碰撞。两份示例均不写回原模型。

### 衣层配置

按从内向外的顺序填 `contacts.layers`，同一子数组里的部件互不检测。部件可用名称或带 `name` 的对象指定，`primitive` 是同一父节点下从零开始的网格序号。全局 `self: true` 开启衣物自碰撞，默认跳过多层配置中的第一层。单个部件可显式开启或关闭。只有一块布时也能单独开启。固定点 `pinned` 使用该网格的顶点编号。

* `solver: "exact"` 是默认模式。在当前姿势逐个检查三角面对，单块布内每对只算一次。共享顶点或同一焊接点的相邻面免检。折叠的两侧可同时让开，固定点不动。精度检查包含有面积的共面重叠，不能简单地把数字当作画面中可见的洞数。
* `solver: "realtime"` 在绑定时先用完整网格做一次修正。`passes`、`gapMM` 和 `limitMM` 控制该步骤。此后每帧跟踪蒙皮和表情变形后的采样点，检查内外层近距离接触和同一块布的远端折回。默认分开处理未连接的面片。若多块面料共用 `field`，相邻的里衬和滚边会共同形变。合并采样范围可能漏掉同一小区域的折叠，精度复核仍逐面检查。
* `spacingMM` 是绑定网格的格宽，`radiusMM` 是接触搜索半径。`dynamicMM` 限制采样点推开的距离，单件服装可设更小的值。`speedMMs` 和 `releaseMS` 分别限制修正速度和回落时间。换片、倒放或间隔超过 125 毫秒会中断碰撞历史。实时模式适合普通 Three.js 蒙皮，方向、封闭体内部检测及逐面对比的回退保护用于精确求解。
* 大幅抬膝时可在裙片上设 `hem: true`，再用顶层 `contacts.hem` 指定骨盆和每条腿的髋、膝骨。模型静止时以 Y 向上、Z 向前，`waistMM` 和 `frontMM` 是相对髋部的抬升支点高度和前移量。`widthMM` 和 `wrapMM` 控制横向和侧后方影响范围。`freeAngle` 是开始抬裙前的屈髋余量，单位弧度。`hinge` 从 0 到 1 把支点由髋部移至腰前。这个大幅动作和局部碰撞推开量分别报告。
* `hem.accelerate` 对双腿、线性蒙皮、无位置形态键的裙片启用批量计算。其余网格继续使用当前姿势逐点计算。
* 长外摆可在部件上用 `"hem":{"dropMM":320,"fadeMM":150}`。从髋部向下量，前 170 毫米随动，之后的 150 毫米平滑衰减，超过 320 毫米保留原运动。固定点不随裙抬起。数值按本件衣物的重叠区确定。联动后检查外摆与短裙、外摆内外片和外摆自交。
* 需要精修单帧时给实时配置加 `refinePasses`（1 到 64，默认 0）。在本帧联动和局部推开之后做额外逐面求解，复核实际写回的顶点，逐对撤销导致相交或内部点增加的部件修正。看 `refinement.live`、`final` 及回退部件数 `rolledBack`。精修有额外位移预算和计算量，适用于定帧检查或离线输出。连续镜头还需核对帧间变化，不计入默认实时速度。
* 可选的 `stagger.groups` 把独立贴合规则分成两组或三组，轮流更新。两组时每条规则最多复用上一帧的局部位移一次，三组时最多复用两次。距上次求解超过 `holdMS` 或切换动作时重新计算。复用帧的报告有 `heldMS`。骨骼、表情、衣层和抬裙跟随每帧都更新。夜希 GLB 采用两组，VRM 采用三组，时间上限分别为 34 和 40 毫秒。要求每帧重新查询全部承托面时去掉 `stagger`。

### 连续压力测试

```powershell
python -X utf8 -B -m form3d.test_playback_reel both --layers --seconds 180 --fps 60
```

两端依次播放。12 秒一轮，包含双侧上举、双臂内收、转体、前屈、交替高抬膝和表情混合。默认每端连续播放 180 秒。预热完成后按墙钟时间测速，保留模型完整材质和纹理。输出每 10 秒的平均帧率、超过 20、33.5 和 50 毫秒的帧数、开头和结尾的 WebGL 资源数。`spans`、`cpu`、`fit` 和 `layers` 分别是帧间隔、CPU 提交、原贴合和衣层处理耗时，单位毫秒，依次给出中位数、95 分位、99 分位和峰值。`steps` 是每帧采样点局部位移的最大变化，`reverse` 取发生方向折返时相邻两步中较短的一步，再取全帧最大值。单位毫米，均不含骨骼运动和抬裙幅度。`hem` 单独统计抬裙修正峰值。

固定帧率重放时，在八个姿势用 `player.contacts.audit()` 读取全分辨率网格。每个数组第一项是跨层交叉，第二项是自交。`raw` 扣掉衣层修正，保留当帧动作、表情和原贴合位移。`bound` 只加回绑定修正。`final` 是含实时修正的最终网格。可直接比较动态部分是减少还是增加了交叉。`inter` 和 `self` 仅统计实时采样点触发次数。该测试未穷举所有帧、所有服装附件和两帧之间的轨迹。遇到非常薄的褶边、深穿插和高速穿越时仍可能漏检。

`watch` 中每组三个数字依次为原始、仅绑定、最终的相交面片对数。夜希的 `skirtAgainstLegs` 只覆盖登记的裙片与袜子，`trainAgainstSkirt` 另查后摆。`regressedFrames` 是至少一对比绑定或原始更差的抽查帧数。`min10s` 是最慢完整十秒窗口，不含不足十秒的尾段。`heldFrames` 统计至少有一条局部规则沿用上次位移的帧，`maxHeldMS` 为最长沿用时间。

`--fps 0` 只测速，`--audit-only` 跳过测速。加 `--video` 可将固定帧率重放保存为 `glb-layers.mp4` 或 `vrm-layers.mp4`。视频帧率由编码参数决定，实时速度看 `timing`。原有同名视频不会被覆盖，可用 `--take tuned` 为新视频和抽帧增加文件名后缀。

### 夜希复测记录

0.15.0 使用上面的两套配置，各在 1280 × 720 下播放 180 秒。设备为 RTX 2080 Super Max-Q，Chromium 无头 WebGL 2，D3D11。GLB 使用 22 个材质和 30 张纹理，VRM 使用 40 个 MToon 材质和 31 张纹理。未开启离线精修。帧率包含完整绘制，逐面求交另行回放。

| 模型 | 平均 FPS | 最慢完整十秒 FPS | 帧间隔 P95 | 超过 33.5 毫秒 | 动态衣层前后的相交面片对数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fusion10-Lite-R1.glb | 58.07 | 44.69 | 21.9 ms | 44 帧 | 101354 → 100780 |
| Midnight-Cat-v10.vrm | 59.62 | 58.11 | 18.4 ms | 5 帧 | 265307 → 262886 |

末列是以 60 帧每秒重放 720 帧后，在八个时刻合计的仅绑定与动态修正结果，含自交。GLB 登记 39 对，VRM 登记 102 对。原始衣层分别为 164055 和 485973 对。不同模型的拓扑不同，只在同一行比较。两端开头和结尾的渲染器几何体与纹理计数相同。两端都还有慢帧。

单独看裙片对袜子，GLB 八处合计从绑定后的 5105 对降到 3863 对，VRM 从 708 对降到 0。不能由此推断全身无穿插。每个抽查时刻都至少有一对比原始或绑定状态更差。GLB 后摆自交从 3794 对增加到 4006 对。VRM 在第 9 秒双臂内收时，袖口与裙片从 0 对增加到 1130 对。下一次变更上摆驱动时，同时检查这几组与第 8.3 秒的抬膝，保留同一机位判断实际可见程度。

另用示例文件里的 7 组 GLB 姿势和 5 组 VRM 姿势联合运行 `live_fit`。六个局部选区与支撑面的交叉合计分别从 12286 和 83 对降到 0，未触及位移上限。极端连续动作中仍有 56 帧 GLB 和 27 帧 VRM 至少一条局部规则报告达到上限，包含沿用旧解的帧。两组检查覆盖范围不同。

## 接入播放器

在加载完成、播放第一个动作之前创建播放器。这里的 `asset` 是 `GLTFLoader` 返回的完整对象。加载 VRM 时应先给加载器注册 `loader.register(parser => new VRMLoaderPlugin(parser))`。在浏览器或打包工具中让模块使用同一份 `three`。

```js
import {Playback} from './form3d/studio/motion/playback.mjs';

// GLB 使用外置规则，保留原模型
const recipe = await (await fetch('./form3d/examples/nyxie-playback-glb.json')).json();
const player = new Playback(asset, {version: 1, follow: recipe.follow});
player.select('hello');
player.frame(1.3, {expressions: {Blink_L: 0.6, Smile: 0.4}});

// 宿主创建的 THREE.AnimationClip 也可以直接传入
player.select(newClip);
function draw(seconds, expressions, pose) {
  const report = player.frame(seconds, {expressions, pose});
  renderer.render(scene, camera);
  return report;
}
```

内嵌规则时直接用 `new Playback(asset)`。没有动作片段时可直接调用 `frame`。`expressions` 按名称传入 0 至 1 的强度，使用 Form3D 表情映射、原始形态键或 VRM 表情名。`pose` 传入父空间的绝对四元数 `[x,y,z,w]`。GLB 用 Three.js 节点名，VRM 用 `head`、`leftUpperArm` 等标准人形骨骼名。VRM 新动画应驱动标准化骨架。需要更细控制时，在 `frame` 参数里提供 `apply(player)`，在混合动作之后、VRM 更新之前写入本帧控制量。

宿主已有自己的动画、物理和渲染循环时可以单独使用 [LiveFit](studio/motion/live-fit.mjs)。

```js
import {LiveFit} from './form3d/studio/motion/live-fit.mjs';

const fit = LiveFit.from(asset); // 也可传第二个参数 {version: 1, follow}
function render(dt, seconds) {
  fit?.restore();
  mixer.update(dt);
  updateExpressionsAndPose();
  asset.userData.vrm?.update(dt);
  fit?.update(seconds);
  renderer.render(scene, camera);
}
```

`player.fit` 和单独创建的 `fit` 使用相同接口。`strength` 可设为 0 至 1，`setEnabled(false)` 立即还原，`setEnabled(true)` 在下一帧启用。卸载时调用 `player.dispose()` 或 `fit.dispose()`。同一角色只需一套贴合计算。

连续播放时传入从起点开始的秒数。避让规则可使用 `release_ms` 控制离开接触后的回落速度。需要更大的避让量时立即生效，离开时用临界阻尼减小折返。省略时间、倒放或间隔超过 0.1 秒时不沿用历史位移。直接换动作时调用 `fit.reset()`，`player.select()` 已集成此操作。

独立部署请保留 `motion` 目录中的模块和相邻的 WebAssembly 文件。贴合查询优先使用 [fit-query.wasm](studio/motion/fit-query.wasm)，构建参数见 [源文件](studio/motion/fit-query.cpp)。查询模块不可用或投影网格容量不足时改用 JavaScript。带有显式贴合规则的角色默认由规则管理衣袖，可通过 `form3dContacts` 或 `Playback` 第三个参数中的 `contacts` 明确叠加衣层接触处理。

## 规则选择

`part` 是要调整的节点，`against` 是承托节点。`limit_mm` 限制单点最大位移，`strength` 默认 1。可用 `id` 区分同一个网格的不同部位。多个部件逐层相依时按承托顺序求解，同一个点不能重复分配，也不能相互循环依赖。

- `primitive`、`target_primitive` 从 0 开始，指定多材质节点拆出的子网格。用 `count`、`target_count` 检查两侧顶点数。`range: [start,end]` 包含起点、不含终点，也可用 `vertices` 提供不连续的编号。
- 顶点位置按 glTF 的米读取，所有 `_mm` 参数用毫米。`target_bounds_mm` 按承托网格原始局部坐标填写 `[xmin,ymin,zmin,xmax,ymax,zmax]`，保留至少一个顶点在范围内的三角面。角色移动后仍跟踪选中的面。
- `clearance` 为默认模式。沿 `view` 指定方向保持 `gap_mm`，可传 `front`（+Z）、`back`、`side`（+X）、`left`、`top` 或 `three`。眉毛可用 `anchor` 绑定头骨方向，`smooth` 扩散位移。上睫毛可用 `radius_mm` 跨过眼缘细缝，用 `patch_mm` 带动邻近睫毛。`rigid` 会整体平移选区。`smooth`、`patch_mm`、`rigid` 三者择一。
- `normal` 按最近面方向保持 `gap_mm`，适用法线朝外的皮肤与衣服。`cushion_mm` 让靠近皮肤时逐渐开始避让。`search_mm` 应覆盖间距和缓冲宽度。
- `bend` 用于肘窝、膝窝。`chain` 依次给出三个关节节点，例如上臂、前臂和手。`radius_mm`、`length_mm` 限定内弯区域。弯曲时沿两段肢体的夹角平分线避让，同时检查顶点、边中点和面心。`slope` 限制修正量随距离的变化，默认 0.8。可用 `rim_mm` 在关节轮廓附近向内多检查两处，降低从擦边到深度相交时的跳变。
- 三种避让都要给 `gap_mm`。`search_mm` 默认等于 `limit_mm + gap_mm`。需让饰件固定在皮肤上时用 `attach` 和 `max_bind_mm`，在初始姿势记录三角面、重心坐标和局部偏移，之后跟随同一片表面。

## 让衣料贴近身体

默认只向外避让。GLB 或 VRM 的 `normal`、`clearance` 可显式给 `pull_mm`，在间隙过大时让所选衣片向支撑面回收。把身体放在 `against`，把衣片放在 `part`。以下使用独立带身节点，数值只用于展示选项。

```json
{
  "op":"live_fit","source":"outfit.glb","protect":["Skin"],
  "follow":[{"id":"strap","part":"Band","against":"Skin","method":"normal",
             "gap_mm":1,"limit_mm":3,"pull_mm":2.5,"search_mm":5,"smooth":2}],
  "fit_checks":{"strap":{"min_gap_mm":0.3,"max_gap_mm":1.1}},
  "checks":[{},{"clip":"Step","seconds":0.4}]
}
```

用实际节点名和片段名替换示例。`follow` 会替换整组规则，试改已有配置时保留其他需要的规则。省略 `out` 只在内存检查。动作未命中支撑面时不向内拉。限制 `pull_mm` 不超过 `limit_mm`，显式给出大于 `gap_mm` 的 `search_mm`。回贴需要直接命中表面，不能混用 `cushion_mm`、`patch_mm`、`radius_mm`。先选对应肢体和区域，避免选中另一侧皮肤。需要保持扣件形状时用 `clearance` 加 `rigid:true` 整体平移，最靠近支撑面的点限制回收量。先校正安装方向与挂点，`attach` 只保持原有相对位置。

- `protect` 接受节点名或 `{"part":"Skin","primitive":0}`。逐姿势回读同一蒙皮和表情下贴合前后的实际顶点。保护节点被指定为 LiveFit 的修改对象或测到位移超过 0.000001 毫米都会失败。该项不检测母版已烘入的改动。
- `fit_checks` 以规则 `id` 为键。对带身查 `max_gap_mm`，对选中的安装接点查 `anchor_mm`，两者分别表示最远点或最近点的上限。均可加 `min_gap_mm`。用完整三角面的顶点、边中点和面心测距。见[静态测量说明](REFINEMENT.md#查局部密度和贴合)。相交、未命中、方向检查发现陷入或超出间隙都会报错。方向检查只在 `clearance` 和 `normal` 进行，后者需要朝外的承托面。
- 看 `checks[].protected`、`gap_before`、`gap_after`、`failures` 和 `passed`。指定条件失败时不会写 `out`。未指定保护、间隙或衣层验收时 `passed` 为空。`needsReview` 也标出位移触顶、未测和其它需要复核的规则。`protect` 和 `fit_checks` 只用于本次调用，衣层配置中的 `watch` 随规则保存。

## 读懂检查结果

`checks` 指定检查姿势，可省略。每项支持 `clip`、`seconds`、`expressions` 和 `pose`。这些动作名、时间和表情不会写入贴合规则。验证器读取 Three.js 蒙皮后的顶点，用 CGAL 比较关闭与启用后的相交三角面片对。`totals` 汇总所有姿势和区域，`ok` 表示命令执行成功。

- `pairs_before` 和 `pairs_after` 统计指定区域的相交面片对。只有三个顶点都在所选范围内的面参与检查。没有完整三角面时结果为 `null` 并计入 `unmeasured`。
- 定向避让另查顶点、边中点和面心。`depth_after.behind` 统计在射线命中的表面后方超过 0.002 mm 的点，能发现整个眉毛没入皮肤而没有边界交线的情况。
- `peak_mm` 是局部规则的实际最大位移，`final_peak_mm` 包含衣层绑定与动态修正。`at_limit` 统计触发位移上限的点。弯曲区外的点计入 `excluded`，搜索未命中计入 `missed`。`error_mm` 比较局部规则写回和求解结果。

要求独立可写的浮点位置属性、相对形态键和稳定拓扑。拓扑、顶点顺序或绑定区域改变后要重绑。此检查不渲染纹理或额外的顶点着色器变形。结果只涵盖所选姿势和表面，极端动作可能超过搜索范围或位移上限。衣物之间和同一件衣物内部的相交另用上面的衣层测试复核。
