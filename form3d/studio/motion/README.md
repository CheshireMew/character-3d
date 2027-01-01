# Form3D 演播室的动作计算

## 固定地面和分层服装

普通 GLB 和 VRM 1.0 可以给 `studio check` 或 `studio render` 加 `--contact-map 文件.json`，无需修改母版。也可以把下例的 `ground` 和 `contacts` 分别放进 glTF 当前场景的 `extras.form3dGround`、`extras.form3dContacts`。嵌入场景后，交互播放也会读取。自行集成可把同一对象作为 `new Playback(asset, undefined, mapping)` 的第三个参数。

```json
{
  "ground": {
    "root": "Hips",
    "clips": ["Step_A"],
    "feet": {
      "L": {"bone":"LeftFoot", "heelMM":[0,-58,-25], "toeMM":[0,-58,125]},
      "R": {"bone":"RightFoot", "heelMM":[0,-58,-25], "toeMM":[0,-58,125]}
    },
    "fps": 60, "bandMM": 2.5
  },
  "contacts": {
    "layers": [
      ["Body", "Hands"],
      {"name":"Underlayer", "side":"outside"},
      ["Shirt", "Lining"],
      {"name":"Coat", "pinned":[0,1], "limitMM":4}
    ],
    "passes": 8, "gapMM": 0.12, "limitMM": 6
  }
}
```

把动作、骨骼、网格名和鞋底位置换成当前角色的数据。两个配置可以单独使用，设为 `false` 可单独关闭。省略时按常见行走动作名、VRM 标准骨架、左右 Foot 或 Ankle 节点及常见中英文衣物名识别。已绑定专用 `form3dLiveFit` 的普通模型默认保留原贴合方案，要在其后继续检测，显式提供 `contacts` 或使用 `--mesh-contacts correct`。夜希有独立的鞋底网格采样和服装分层。

原生 GLB 和 VRM 可以[一起保存规则并按部件验收](../../PLAYBACK-FIT.md#一起交付贴合规则和衣层)。`check` 的 `motion.mesh.watch` 逐组给出累计值、首次未达标的动作与帧号。`motion.mesh.byPair` 可追到单对首次退步的帧。实时衣层的 `bound` 是只应用初始修复的对照。需要逐面精修时见[衣层配置](../../PLAYBACK-FIT.md#衣层配置)。

**行走。** 根节点必须包含两脚，未指定时取共同祖先。鞋跟和前掌坐标相对脚骨，单位毫米。只写骨名时用踝点估算，穿高跟鞋、脚掌转动大时应填两个点。默认按片段内最低平踩高度估计地面，已知地面可用模型空间的 `floorMM`。计算以米为场景单位，Y 向上。按原动作和脚底相对地面的移动量补偿 X、Z，双脚同时着地取平均。没有连续支撑证据的动作不会凭空加位移。循环时保留整段进度，切换或重新定位时按时间取值。通用预览在人物走出构图余量后随行进方向跟拍，调用 `stage.draw(t,{follow:false})` 可固定机位。

**衣层。** `layers` 由内至外，第一层默认固定。同一子数组的部件互不检测，每层检查全部更内层。也可在节点上写整数 `extras.form3dLayer`，0 为身体，负数排除。部件名可指定拆成多个材质图元的父节点。自动命名无法识别所有服装，若有同名、漏配、裙摆里外朝向相反，应明确列出层级。只对确实允许交叠的部件使用 `exclude`，例如 `[["Buckle","Belt"]]`，先写外层。

**自碰撞。** `{"layers":[{"name":"Skirt","self":true}]}` 可以只处理一块布。多层时在需要折叠检测的部件上启用 `self`，包括第一层也可显式开启。精确模式分别报告 `selfBefore` 和 `selfAfter`，总交叉数已包含自交。实时模式 `solver: "realtime"` 在绑定时全网格求解，播放中由变形后的采样点处理接触，再把结果写回原精度网格。实时计数衡量近距离接触，逐面交叉可用 `audit()` 复核。用法、参数和测试命令见[多层衣物和自碰撞](../../PLAYBACK-FIT.md#多层衣物和自碰撞)。

`side` 描述该网格作为内层时的推开方向。法线朝外用 `outside`，反向用 `inside`，薄片可用 `nearest` 选择较短分离方向。身体默认朝外，其他层默认取较短方向。封闭身体会额外做内部检测，其他封闭层可设 `closed:true` 和 `side:"outside"`。接缝上仅边或点接触不计交叉，共面有面积重叠会计入。固定点 `pinned` 是该图元从零起的顶点编号。修正加在当帧变形之后，保留 UV、骨骼、权重和原文件。每轮按局部区域比较，若某一对的交叉数或内部顶点数增加，先撤销相关顶点，必要时撤销涉及部件的修改。

### 深度穿模与接缝

例如角色有披肩、领饰、裙衬和外裙，可以把下面的配置传给 `--contact-map`。替换名称时保留从内到外的顺序。例子假定领饰的正面法线朝外，外裙与裙衬沿同一条边缝合。

```json
{
  "contacts": {
    "solver": "exact",
    "layers": [
      "Body", "Cape", "Lining", "Skirt",
      {"name":"Collar","relief":"inside","limitMM":3}
    ],
    "stitches": [["Skirt","Lining"]],
    "limitMM": 6
  }
}
```

可动的两层衣料可以分担避让。外层的 `relief` 默认为 `"auto"`，估算穿入深度达到内层位移上限时才让内层就近退让。需要明确方向时，按**外层**法线选 `"inside"`（反向）、`"outside"`（同向）或 `"nearest"`（较短方向）。法线反转的装饰件要相应调整。每层仍受自己的 `limitMM` 限制。内层设 `"rigid":true` 可阻止它为外层退让。外层或整个 `contacts` 设 `"relief":false` 可关闭对应的双向避让。

`stitches` 每对先写外层，再写内层。两者必须各自指向唯一的活动网格，使用同一局部坐标系，绑定姿势下接缝点的 XYZ 完全一致。所有重合点都将共用修正量，UV 断开处也会跟随。只有设计上需要缝合的部件才用这项，每个网格限一对。两层本来就有间距时省略它。求解器会一起调整缝边两侧，保留对共面重叠的检测。

### 连续动作与交互预览

精确模式每帧先检查原始姿势。后台预览和成片求解可以用 WebGPU 更新包围盒并排除初始姿势中确定不相交的区域。后续迭代中，只有两边的三角面位置都没变、且首次检查已排除相交的区域，才能复用该结论。反向修正和自交检测独立执行。每次更新包围盒都会使相关的四面批次缓存失效。求解器使用 WebAssembly SIMD 并行筛选候选面，按原顺序逐对施加修正。重编译时使用 `mesh-contact.cpp` 文件头的参数，同时更新 `mesh-kernel.mjs`、`mesh-preview.mjs` 和 `mesh-contact.wasm`。

防翻折检查按焊接点建立相邻三角面表，保留 UV 接缝处所有顶点副本。每轮修正后只复查上轮仍有风险的面和被修改顶点相邻的面，按原面号顺序累计位移。交互播放收到新样本时会同时检查新旧位移，尚未回到零的旧修正继续参与过渡。

逐帧修正时，同一片段相邻样本的时间递增且间隔不超过 0.1 秒，才会沿当前布面的方向继承上帧位移。求解后检查局部拉伸与翻面，必要时平滑或撤回修正。换片段、倒放和时间跳跃会重新求解。自定义播放器切换姿势时可以显式调用 `meshContacts.reset()`。

使用默认的 `"solver":"exact"` 时，正常播放会启用交互预览。自行集成可用 `player.frame(t,{realtime:true})` 或 `presenter.drawAsync(t,{realtime:true})`。接触网格合计至少 2,500 个顶点且可用 Web Worker 时，后台一次只算一帧。前台把最近完成的修正转到当前布面，限制变化速度，局部姿势偏移较大时减弱旧修正。换动作、倒放或间隔超过 0.35 秒会丢弃过期结果，重新计算当前帧。首次加载和切换到复杂姿势可能暂停片刻。

报告中的 `mode:"preview"` 表示近似预览，`lagSeconds` 是所用结果落后当前动作的秒数。`checked:0` 表示该帧尚未逐面复核。停用交互预览、后台线程不可用、启用 `verify` 或直接用 `studio check` 时走逐帧求解。正式导出仅使用逐帧精算或对应的精算缓存，参见[物理烘焙与复用](../README.md#物理烘焙与复用)。单独选择 `"solver":"realtime"` 会使用前述采样点方案，暂不支持 `stitches`。

**适用范围。** 检查的是各采样时刻变形后的三角面，不能排除两帧之间的高速穿越，也不能判断开口薄片完全跑到另一侧且没有相交的情形。同一网格如果需要指定内外顺序，应拆为独立图元。通用可动层使用浮点坐标和相对形态键。自定义顶点着色器需要提供最终顶点读写，夜希的实现见 [mesh-feedback.mjs](mesh-feedback.mjs)。给修正量设置上限是为了保留造型，严重穿入或固定部位会留下待复核的交叉。检查明细见[演播室说明](../README.md#固定地面行走和衣物穿模)。

## 给普通 GLB 加布料和弹簧

通用播放与导出都经过 [NativeStage](../viewer.mjs)。角色可以在 glTF 当前场景的 `scenes[i].extras.form3dMotion` 显式声明需要驱动的关节。没有声明的 GLB 会保留原动画。也可以在自定义 Three.js 适配器中直接调用 [MotionRig.from(scene, spec)](rig.mjs)。配置按场景内唯一的节点名绑定，长度用米，时间用秒，Y 轴向上。

下面是最小的三角布片和两节挂饰示例。把节点名换成当前 GLB 的名字。固定点随原动画走。受布料驱动的骨骼应采用同级辅助关节，网格提前蒙皮到这些关节。每个动态关节只能有一个驱动者。

```json
{
  "maxGap": 0.1,
  "colliders": [
    {"node": "Chest", "offset": [0, 0.1, 0], "tail": [0, -0.12, 0], "radius": 0.09}
  ],
  "fabrics": [{
    "particles": [
      {"node": "PinLeft", "invMass": 0},
      {"node": "PinRight", "invMass": 0},
      {"node": "Hem"}
    ],
    "links": [[0, 2, 0.000001], [1, 2, 0.000001]],
    "radius": 0.004, "drag": 2, "iterations": 5, "maxStep": 0.008,
    "colliders": [0], "selfCollision": true
  }],
  "springs": [
    {"node": "Clasp", "child": "Drop", "center": "Chest", "stiffness": 0.32, "drag": 0.14},
    {"node": "Drop", "tail": [0, -0.06, 0], "radius": 0.01, "gravity": [0, -0.9, 0]}
  ]
}
```

- `links` 每项是两个粒子序号、柔度和可选的静止距离。柔度为零表示硬约束。未提供距离时使用绑定姿态测量值。横向、纵向、对角和跨一格的连接可分别控制拉伸、剪切与弯曲。每小步清空 XPBD 乘子，同一小步内各轮迭代累加乘子。自碰撞按粒子半径建立空间哈希，排除直接相连的点。它不能替代任意高速三角面之间的连续碰撞。
- 碰撞体的起点和终点位于节点局部坐标系。省略 `tail` 即球体。布片与弹簧的 `colliders` 是碰撞体序号数组，省略时使用全部，空数组表示不使用。
- 弹簧的 `child` 是直接子节点，也可用局部向量 `tail` 表示末端。可用 `center` 指定移动参考系。`drag` 在 0 到 1 之间，`gravity` 按世界轴设置。已烘焙的发束或吊坠请保留原轨道，避免重复施加惯性。祖先关节和依赖的碰撞体先更新，遇到循环依赖会报错。
- 自定义播放端每帧先执行 `rig.restore()`，再评估原动作，最后调用 `rig.update(seconds)`。换动作时调用 `rig.reset()`。倒退或时间跳变超过 `maxGap` 时从当前姿势恢复。普通 GLB 的预览地址可加 `?motion=off` 对照，文件也可以设 `enabled: false`。

## 适配器开发

[MotionSchedule](schedule.mjs) 让可独立计算的 WebAssembly 任务和主线程的骨骼、材质计算重叠。通过 `bind({kernel, bindings, args, inSlot, outSlot})` 注册含 `memory`、`channel(slot)`、`solve(...args)` 的模块。静态数据按 `[槽号, TypedArray]` 初始化一次。每个任务的输入大小、Float32 输出数量和拓扑固定，换模型应重新绑定。传给 `begin(true)` 返回对象的 `submit(job, state, length, apply, local)` 只提交独立任务。等 `finish(render)` 合并本帧结果再渲染。同步定位、不可用的 Worker、超时或计算失败均走本地计算，过期的请求不能覆盖新画面。销毁时调用 `dispose()`。表演模式可用 `?motion=sync` 强制同步计算。

[SphereBounds 和 PairQueries](bounds.mjs) 按输入顺序分组，移动时重新计算包围盒。构造参数依次为碰撞球数量、每组三个值的配对数组、距离单位和可选的距离上界数组。每组三个值分别是两个球的编号和间距。拓扑固定，运行时距离不可超过绑定上界。更换拓扑须重新建索引。

[AuthoredCloth](cloth.mjs) 缓存已有布料控制网的阻尼与连接系数，保留原求解顺序。[ShapeTracks](springs.mjs) 按每条动作的实际帧率读取原有变形轨道。[DualQuaternionPalette](palette.mjs) 在全身更新后允许按关节子树重新写入受影响的蒙皮数据。原有角色专属的服装形状、面部修正、材质和碰撞数据仍归各自适配器管理。

## 实现参考

以下项目用作算法与实现参考，运行时无需安装这些项目或联网。

- [babylon-mmd 的并行运行时](https://noname0310.github.io/babylon-mmd/docs/reference/runtime/mmd-webassembly-runtime/) 与 [缓冲实现](https://github.com/noname0310/babylon-mmd/blob/master/src/Runtime/Optimized/mmdWasmRuntime.ts)。这里同帧等待结果，保留原播放时钟。
- [three-mesh-bvh](https://github.com/gkjohnson/three-mesh-bvh/blob/master/src/core/SkinnedMeshBVH.js) 的动态边界更新。这里对已有碰撞球及指定配对做有序分组。
- [PositionBasedDynamics](https://github.com/InteractiveComputerGraphics/PositionBasedDynamics/blob/master/PositionBasedDynamics/XPBD.cpp) 的带柔度距离约束和 [Ten Minute Physics 第 15 节](https://github.com/matthias-research/pages/blob/master/tenMinutePhysics/15-selfCollision.html) 的布料自碰撞。
- [three-vrm](https://github.com/pixiv/three-vrm/tree/dev/packages/three-vrm-springbone) 的关节依赖、参考系与末端约束，[ozz-animation](https://github.com/guillaumeblanc/ozz-animation/blob/master/src/animation/runtime/sampling_job.cc) 的轨道缓存与局部更新思路。
