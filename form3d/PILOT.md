# 用原版型和自己的原画制作二次元角色

复现 Anime Pilot 时，使用 `pilot_pattern`。它从参数生成骨架、头脸、发型和服装，不读取预制角色模型。需要看 Clay 原来生成的 GLB 时，直接用 `anime-check --source`，在选项里写 `"pilot":true`。这两个入口分开，便于检查移植造成的差异。

换角色先用正侧图确定头宽、眼高、颅深、肩宽和胸前厚度，按自己的发际、分束和领口重画。可分别用 `profile`、`ear`、`locks`、`wrap` 和 `sewing`。一张图不足以确定背面与厚度，保留估计处和与原画的对应关系。已有 Blender 模型要保留控制器时，沿用[姿势快照和回写](AUTHORING.md)。

## 从参数建到可检查的模型

在 character-3d 根目录运行。复用 [Python 依赖](requirements.txt)、支持直接运行 .mts 的 Node 24 和 Three.js。预览用 OpenGL 3.3。上身与腿部的扣具、护膝、靴底等实体运算还用 manifold-3d。当前测试为 Three.js r180、manifold-3d 3.5.5。两者可放在 Node 模块搜索路径，或在本机 local.json 中用 three 和 manifold 指向 three.cjs 和 manifold.js。Manifold 也会查找 D:/Tools/form3d/solids/node_modules/manifold-3d/manifold.js。头发和头部无需该依赖。Blender 只在读写 .blend 时需要。

下面各命令按需选用，输出路径必须是新的。配置里的相对路径以配置文件目录为准，命令行参数以当前目录为准。

```powershell
$py = 'D:\Tools\Python310\python.exe'
$d = 'artifacts\.temp\form3d\pattern-study'
New-Item -ItemType Directory -Path $d
& $py -B -X utf8 scripts/run.py anime-template --out "$d\head.json"
& $py -B -X utf8 scripts/run.py anime-build --file "$d\head.json" --out "$d\head.f3d"
& $py -B -X utf8 scripts/run.py anime-check --source "$d\head.f3d" --file examples/anime/turn.json --out "$d\turn"
& $py -B -X utf8 scripts/run.py anime-sheets --out "$d\prints"
& $py -B -X utf8 scripts/run.py anime-build --file examples/anime/pattern.json --sheets "$d\prints" --out "$d\actor.f3d"
& $py -B -X utf8 scripts/run.py anime-export --source "$d\actor.f3d" --out "$d\actor.glb"
& $py -B -X utf8 scripts/run.py anime-check --source "$d\actor.glb" --file examples/anime/pose-contacts.json --out "$d\poses"
& $py -B -X utf8 scripts/run.py anime-physics --source "$d\actor.f3d" --file examples/anime/stride.json --out "$d\walk.glb"
```

`anime-sheets` 生成 coat.png、legs.png，可用 `--emblem` 提供透明徽标，缺省不画徽标。也可提供自己的两张对应版图。带衣料的 .f3d 引用图案文件，移动工程时保留这些文件。导出的 GLB 内嵌图案，复查时 `--sheets` 可临时换图。未打包角色参考图或引擎资源。

在 Form3D 常驻会话里，对应操作为 `anime_template`、`create`、`anime_check`、`rig_export`、`anime_physics`。创建时在配方顶层加 `"op":"create"`。检查、动作和导出默认用已确认版本，可用 `rev` 选择提案。外部 GLB 用 `source` 代替版本。例子见[完整造型](../examples/anime/pattern.json)、[自绘刘海](../examples/anime/shared.json)、[可联动衣装](../examples/anime/sewing.json)。

## 原版型与头脸

`pilot_pattern` 放在 sources 首项并提供自己的骨架，后面可再加其他部件。parts 从 face、hair、torso、legs、coat 选，默认头脸和头发。两者一起生成时会计算刘海投在脸上的阴影。上身包括手套、手指、肩带，腿部包括腰带、腿侧挂具、护膝与靴子。另有衣料接触阴影。大衣的 `hem_mm` 是在原下摆上增加的高度，正数缩短，在生成时带动下摆及附着细节。

Form3D 使用毫米、+Z 向上、−Y 朝前，`pivot_mm` 定义头骨支点，原值 [0,6,1446]，`unit` 等比缩放整套版型。原版自带头部放大和抬高，在生成器里处理。模板的 tables 保留原作者的测量坐标，避免把原画像素误当作工程毫米。

| 表 | 读法 |
|---|---|
| SKULL | 从下巴到头顶，每行依次为高度、半宽、最前点、最后点、最宽处前后坐标、前半截面指数。前五项用设计空间的米 |
| PROFILE | 鼻唇侧线的高度、前伸位置和影响半宽，单位米，按高度递增 |
| TORSO、ARM、LEG | 躯干和腿按高度、半宽、前深、后深排列，末列分别为躯干前后中点和腿相对骨段的外偏。手臂按沿臂距离和半径排列，单位米 |
| CAP_SIDE、CAP_FRONT、CAP_BACK | 从头顶向下分别记录高度和侧向、前向、后向的轮廓距离，单位毫米 |
| DRAPE | 后发从下到上的高度、半宽、中线深度、前缘深度和包围角。前四项用毫米，角度用度 |
| CUTS、OPEN | 后发八条分界的共用段和分开段为原画坐标。每条分界在 OPEN 中有开始和完全分开的高度，单位米 |
| FRINGES、COMB | 刘海共边和分叉的原图描点，以及沿发长开始与完全分开的比例 |
| LOCK_IN、LOCK_OUT、LOCK_SIDE | 两边长发的内外原图描点可带第三项深度，单位毫米。侧面表按高度记录内外深度，单位米 |
| FINE_IN、FINE_OUT | 胸前两束内外侧脱离主束的细发，根据原图折点定走向 |
| FOLDS | 大衣沿围度的中心、宽度与深浅，第三项单位米。正负分别控制凸起和凹入 |

只改需要的表，未提供的表沿用原版。改变原版发束数量时改用下面的 `locks`。头部截面取样、发帽和眼高相互依赖，换人后检查发际、下巴、鼻尖和耳根。要自行建耳廓，用带倾角、收尖和圆边的隐式曲面，例如

```json
{"kind":"ear","id":"earL","center_mm":[74,3,1512],"side":1,"tall_mm":24.5,"deep_mm":14.3,
 "rim_mm":4.2,"lean":0.24,"flare":0.55,"tilt":0.10,"cell_mm":1.8,
 "style":{"pilot":{"role":"ear"}},"bind":"Head"}
```

side 是 X 方向的正负号，高度和深度是半尺寸。示例需要名为 Head 的骨骼，无骨架时省略 bind。

## 眼睛、脸颊与轮廓联动

`render`、`compare`、`variants` 选 `mode:"anime"`。原版型使用 face.mts 的眼睑、睫毛、瞳孔、虹膜和高光曲线，随相机相对头骨的方向更新。脸颊、远侧回收、耳朵、刘海和鼻唇描边使用同一观察方向。先看无修正的 clay 模式，再开彩色。真实几何和拾取始终使用工程网格。

```json
{"op":"propose","base":0,"edits":[
  {"op":"style","part":"Face","set":{"pilot":{"mood":0.3,"closed":0.5,"ink":1.6,"strength":1}}},
  {"op":"style","part":"Hair","set":{"pilot":{"strength":1,"tint":[1.03,0.97,1.05]}}}
]}
```

role 可选 face、ear、skin、hair、torso、legs、coat、plain。自建头部用 face，支点放在眼高下方约 81.2 × unit 毫米，随后用实图校准。要保留原有五官时用 skin。hair 与衣装的专用绘制依赖生成时保存的顶点属性。头部坐标 axes 是可选的三维正交旋转矩阵，使用 Three.js 的 Y 向上坐标。mood、closed、strength 取 0 到 1，分别控制表情、闭眼和视角形变。ink 取 0 到 8 像素，tint 是 RGB 乘数。需要自定眼型时才另给 [style.face 与 eyes](../references/anime-pilot.md#form3d-的-anime-预览)。此时保留鼻唇和耳朵，眼距取 face 第四项，眼高由头部绘制坐标确定。

## 逐束描摹和高光

以[三束刘海](../examples/anime/shared.json)为例，N 束有 N+1 条横向排序的边界。沿发长从根到梢在三维空间标记转折。每条 edge 先用 shared 描共用段，到 split 比例后，左束沿 left，右束沿 right。分支从共用终点出发，不必重复这个点。free 控制两边完全分开的位置。没有分支时只给 shared。相邻束的厚度、弧面、分离位置和实际缝隙要一起检查。

`mode` 可为 cap、fringe、side、back、under。各 span 独立命名，thick_mm 控制厚度、bend_mm 控制横向弯曲、camber_mm 调节中间隆起、lift_mm 让分离后的发尖错层。steps 是纵向采样数。侧锁指定 `against` 为前面声明的胸部网格名，由正面射线测其真实表面，沿原版的 layOn 曲线平滑贴合，默认 gap_mm 为 7.5。测量网格以约 1.7 米的角色为基准，用 pivot_mm 和 unit 对齐。静态贴合与下方随骨骼动作的 lies 分开处理。

改胸廓截面或变动作为贴合对象的衣片，会按新表面重算长发，同时保留手工修整。锁定发束或位移越限会阻止这次改动。

顶层 chains 定义骨链，发束内部 chains 的 name 和递增的 u 决定横向混合。range 给单束占的横向区间，默认所有束均分 −1 到 1。按高度向下混合关节，blend_mm 默认 45。无链时随 root，默认 Head。原版后发的九个发尖共享七条链，胸前两束各有独立链。

自绘发束在每个 span 的 bands 里标记亮斑，原版型在整头的 bands 里标记。crown、middle、low、brow、lock 每行为横向起止、上沿左中右三个高度、下沿左中右三个高度。wedgesBack、wedgesFront、streaks 每行为起点横坐标和高度、终点横坐标和高度、宽度。参照导出的表，亮斑高度按设计空间毫米，刘海的横坐标按分米，侧发内外缘用 −1 和 1，后发沿弧面用 −1.8 到 1.8。省略某组沿用原值，空数组关闭该组。发丝和高光跟随顶点，不随屏幕位置固定。

在已有工程用 style 修改某一组 bands 会保留其他已画的组。`"bands":null` 恢复原版预设。修改三束示例的第一条内部共边时，在已有工程中提交

```json
{"op":"propose","base":0,"edits":[{"op":"retrace","part":"sweepM","edge":1,"limit_mm":12,
 "set":{"shared":[[-6,-39,1668],[-25,-78,1628],[-34,-94,1580]]}}]}
```

edge 从零计数。重算共边、两侧发束、顶点绘制属性和权重，保留已有局部位移。检查返回版本及 diff。锁定的邻束、超出位移限额或改变拓扑都会使这次提案失败。改原版型的 CUTS、FRINGES 等表时另建候选工程。

## 衣片和权重

[衣装例子](../examples/anime/sewing.json)里，profile 描身体，wrap 指定间距和厚度。folds 的 center 可沿高度给多个中心值，width 以围度比例表示，height_mm 为起伏，fade 调节影响范围。sewing 的 line 是底面上的 [u,v] 点列。piping、stitches、tape、teeth、pull 依次用于滚边、针脚、拉链带、链齿和拉头。count 控制针数或齿数，slider 定位拉头。改底面 span 或截面时复看滚边、齿距和权重。

自建骨架在 rig 中按父骨在先顺序列 name、parent、head_mm 和可选 tail_mm。顶层 chains 每项有 name、parent、points_mm，依次生成 名称_0、名称_1 等，末点用作链尾。bind 为骨名时刚性跟随。给出 bones 列表和 power 时按顶点到骨段的距离衰减。已绑定底面的 wrap、drape、sewing 默认按底面位置插值继承，也可显式设置 `"bind":"inherit"`。每个顶点保留最多四个权重并归一化。修改后检查 diff 的 weights 和 paint。

## 动作与分层碰撞

从新建的整套版型生成带动作的 GLB，直接用[走路和衣摆例子](../examples/anime/stride.json)。gait 接受[六种步态及参数](../references/anime-pilot.md#步态和衣摆)。先按原版 poser.ts 求解足底、骨盆、肩肘、手腕和手指，再修正膝后、处理衣摆与发束。姿势求解使用原版的骨名、关节和比例。只要关节目标时用 anime-gait。复查上述 walk.glb 时可用 `{"sets":["full"],"clip":"Walk.Dynamics","time":1.26,"size":640}`。

向已有动作添加拖尾，GLB 用 anime-physics，Blender 用 anime-motion 的 dynamics。两条路径共同调用原版 [Springs](../scripts/anime/springs.mts)。Blender 的 [示例](../examples/anime/layers.json)用 lines 把逻辑链名对应到实际连续 FK 骨骼，末端由最后一根骨的尾点生成。先替换工程名、骨名和帧区间。walk 可选，dynamics 和旧 cloth 二选一。输出为新的 .blend，轨道可单独静音。

```powershell
& $py -B -X utf8 scripts/run.py anime-physics --source $originalGlb --file examples/anime/run-dynamics.json --out "$d\run.glb"
& $py -B -X utf8 scripts/run.py anime-motion --file $actorConfig --out "$d\motion.blend"
```

第一个例子要求原 GLB 已有 Run_Loop。新建静态工程没有这个动作，可给 duration 秒数、fps、velocity 三分量和 gust 生成惯性测试。GLB 使用 Y 向上、米和秒。保留原动作，新动作继承源通道并替换求解骨的旋转。对有位移动作指定 root，指定 chest 作为胸前参考。使用原角色完整骨架时设 pilot 为 true，载入原大衣、后发和胸前长发三组配置。换角色按实际骨名和尺寸写 swings。

| 组内选项 | 用法 |
|---|---|
| chains、stiff、loose、damping、air、inertia、weight、limit | 根至梢的刚度、阻尼、空气阻力、惯性、重力与弯角上限。角度用弧度 |
| inside、clear、open | 按相邻顺序排衣摆链。每个碰撞体给两端骨 a、b 和半径 r、tip，单位米。open 为真时前襟敞开，限制相邻链越位 |
| outside、spare、over | 限制衣摆向外穿过障碍，或列出前面已经求解的链，让里层带动外层 |
| guide.depth | 每段后发相对身体的深度引导值，单位米 |
| lies | on 指胸部网格，hold 是每段随胸口的比例，loose 和 aside 分别限制离面与侧滑距离，单位米 |

原角色脚踝以下的鞋底需要额外体积。[实测配置](../examples/anime/pose-contacts.json)在第 0 组补充脚踝和前掌，contacts 里的 clear_mm、r_mm、tip_mm 用毫米。换鞋或换腿长后重新量取。

## 固定比例检查

`anime-check` 默认检查 turn、poses。按需要给 sets。full 是全身四向，bust 是半身四向，face 是七个头脸近景，close 是手、鞋、肩、背等十五个局部。turn 从 0° 到 150° 每 5° 一张，共 31 张。poses 对跑、伸手、下蹲、扭腰分别从 20°、110°、200°、290° 观察，共 16 张。每组有单图和合图。

保持 5° 视场角，size 默认 2000。换比例时用 scale、offset_mm 对齐，turn 可单独指定 center_mm、width_mm。用 only 选择部件。自定义骨架用 bones 把原骨名映射为现有名称，head 指定头骨，arms_down 为绑定姿势的垂臂角度，stand 用原站姿。只看头脸时选择 turn 或 face，避免调用需要四肢的 poses。

不加 settle 就按原脚本摆姿。设为一秒可看启用碰撞、过渡到目标姿势并稳定后的结果。已有动画用 clip 和 time 取指定秒数的姿势，另开一组检查。pairs 中给部件名对，结果 edge_hits 是两边网格的边穿过另一表面的次数，point_mm 是一个命中位置。缝合、内部重叠也可能命中，完全包在里面的零件也可能没有命中。结合实图和几何位置判断，不能据此保证无穿模。

GLB 的骨架、顶点和权重可由标准工具读入，专用绘制数据在 TEXCOORD_0、_PILOT 和节点 extras.form3d 中。普通 GLB 查看器会使用基础材质。需要复现这里的脸部变形、眼睛、发丝、亮斑和描边时用 Form3D 的 anime 渲染，或在目标运行端移植对应着色器。原代码及适配范围见[来源](SOURCES.md)。
