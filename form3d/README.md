# Form3D

供外部 Agent 调用的本地三维建模引擎。可以从截面、实体脚本、已有网格或角色快照开始建模，按部件合并并恢复。发型编辑支持保护体积和头皮覆盖、平滑独立发束的交界、三版同机位对比和 HairLab 双向交换。工程独立保存，原始输入不改写。

[参数建模、选型与回写](AUTHORING.md) · [Anime Pilot 版型与自定义角色](PILOT.md) · [详细研发计划](PLAN.md) · [源码复用清单](SOURCES.md) · [可运行示例](examples/)

二次元角色可从 `pilot_pattern` 读出原版参数表，也可单用 `ear`、`locks`、`sewing` 制作耳廓、有厚度的共边发束和随衣片变化的缝线、拉链。创建时可带骨架和权重。配合 `style.pilot`，转头会联动近远侧脸颊、鼻唇描边、眼睛、耳廓、刘海和发丝亮斑。参见[完整示例与依赖](PILOT.md)。

从原画量取数据后，用 `profile` 分开调整宽度、前后深度、眼周弧度与鼻唇侧线。用 `wrap` 建有厚度的衣片，`drape` 把平面饰件贴到曲面。用 `variants` 在同一组相机下比较多个独立方案。可从[眼睛](examples/eye-design.json)或[衣装](examples/garment.json)开始。静态网格和部分线性蒙皮对象可从 Blender 读取姿势，编辑后另存为可关闭的形态键。

## 从分区线稿生成发线和发片

已有分区和边界时，按[发线与发片示例](HAIR-LINES.md#从分区线稿生成发线和发片)沿线描摹，检查共边、发根与遮挡。

## 从五视图重画二维头发

按[五视图命令](HAIR-LINES.md#从五视图重画二维头发)从原稿提取线条、重画和检查。

### 跨视角认束与遮挡补线

见[多视图配对与补线](HAIR-LINES.md#跨视角认束与遮挡补线)。

### 判断同束、分叉和遮挡

见[发束关系与判定依据](HAIR-LINES.md#判断同束分叉和遮挡)。

### 从主线和宽度重建每束的左右边界

见[双边界重绘和独立宽度表](HAIR-LINES.md#只用主线与宽度重建边界)。

## 夜希五视图三维重建

在 character-3d 根目录运行 `python -X utf8 -B -m form3d --file form3d/examples/nyxie-reconstruction.json`。再次运行时把[配置](examples/nyxie-reconstruction.json)里的 `out` 改为新的输出目录。

`hair_reconstruct` 只读 `source` 下的跨视角对应表、分叉树、宽度表和双边界数据。它使用夜希的分区和发根锚点拟合三维曲线，按截面生成独立发束，用镜像补充缺少侧视信息的一侧。每台正交相机的四个参数依次为水平转角（度）、头部中心在图中的横坐标、纵坐标（像素）和每毫米像素数。`head` 提供面部、耳朵和衣领等部件，排除旧头发，重新放置耳根并生成底发和月饰。`references` 中的原始线稿用于最后的并排对照。

`index.html` 可切换五个角度和滑动对照。`Nyxie.glb` 是静态模型，通用查看器的高光与描边可能和 Form3D 渲染不同。`Nyxie-3D.json` 记录每束的来源、父子关系、截面、静态相交检查和各视图的投影误差。遮挡检查中，`no_overlap` 表示标注附近两束的投影没有重叠，`unresolved` 表示缺少对应关系，两者均不计入已还原的遮挡。

## 角色演播室

在 Windows 上双击 [Studio.cmd](Studio.cmd)，打开 [本机演播室](http://127.0.0.1:8420/)。默认角色为夜希。可在界面切换有声表演、预览动作、修改镜头和导出视频。外部程序可以调用 `python -m form3d studio` 或现有 JSON 会话里的 `studio_*` 命令。

已有 Blender 母版可用 `studio build` 生成播放版。对于可回写的快照工程，`studio sync` 将当前确认的修订写入新母版，重开检查后再生成播放版。详见[命令与角色兼容范围](studio/README.md)。

## 在这台 Windows 机器上运行

从 character-3d 根目录启动。当前机器用 `D:\Tools\Python310\python.exe`，需要 [requirements.txt](requirements.txt) 中的库。渲染需要支持 OpenGL 3.3 的驱动。几何操作不用打开窗口。读写 .blend 需要 Blender，读取 HairLab 需要同仓库的 `scripts/hairlab`。

下面从截面建模，进行一次局部变形，显示前后两版。示例输出写在命令的当前目录，推荐使用独立工作目录。文件名已存在时请使用另一个任务名。

```powershell
$root = (Get-Location).Path
$env:PYTHONPATH = $root
$work = New-Item -ItemType Directory -Path .\artifacts\.temp\form3d-session
Push-Location -LiteralPath $work.FullName
try {
    python -X utf8 -B -m form3d --db demo.f3d --file "$root\form3d\examples\loft.json"
    '{"op":"inspect","rev":1}' | python -X utf8 -B -m form3d --db demo.f3d
} finally {
    Pop-Location
}
```

查看 `loft.png`，左侧为基础形状，右侧为 ARAP 提案。提案留在第 1 版，当前版本仍是 0。`--db` 省略时使用内存工程，进程退出后只保留明确输出的文件。

另一个示例 [crescent.json](examples/crescent.json) 通过可选的 Sculta 生成月牙，局部拉长外缘后写出 `crescent.png` 与 `crescent.obj`。本机已装到 `D:\Tools\form3d`。其他环境可将 `FORM3D_NODE_PREFIX` 指向安装前缀，或使用当前工作目录里的 Node 依赖。可选安装命令为 `npm install --prefix D:\Tools\form3d --no-save --no-package-lock --ignore-scripts sculta-3d@0.5.1`。运行时不会自动联网安装。

## 调用方式

`python -X utf8 -B -m form3d --db scene.f3d --serve` 从标准输入逐行读取 UTF-8 JSON，逐行返回结果。进程复用基础几何、最近的版本、空间查询索引和渲染上下文。发送 `{"op":"schema"}` 可查询入口。单次调用可使用 `--file`、`--json` 或标准输入。路径按启动命令的工作目录解析。

请求数组按顺序运行，首个错误后停止，之前成功的命令仍保留。一次 `propose` 里的所有修改是一个整体，任一修改失败都不会生成新版本。错误返回 `ok=false`、`error.code` 和 `error.message`，部分错误带冲突部件或实际测量。单次任务失败返回非零退出码。

```python
from form3d.session import Session

with Session("scene.f3d") as engine:
    info = engine.call({"op": "inspect"})
    if info["ok"]:
        print(info["head"], [p["id"] for p in info["parts"]])
```

| 操作 | 字段与含义 |
|---|---|
| `create` | `sources` 是输入数组，可选 `rig`、`chains`。建立第 0 版，工程路径不能已经存在 |
| `anime_template` | 将原始截面、发束共边、亮斑与衣褶表写到新的 JSON 文件 `out` |
| `anime_check` | 对工程 `rev` 或 GLB `source` 按固定取景输出 `sets` 指定的角度、姿势和合图，`pairs` 指定相交检查 |
| `anime_physics` | 对工程或 GLB 求解骨链、内外碰撞和层间带动，将新动作和原数据一起写到 `out` |
| `rig_export` | 把当前或指定版本写到新的 GLB，保留骨架、权重、专用绘制数据和服装图案 |
| `capture` | 在后台按 source、frame、parts 读取 Blender 快照，保存为新 npz，返回每个部件的回写能力 |
| `writeback` | 由第 0 版和 rev 还原网格局部位移，默认生成可关闭形态键，另存并重开新的 .blend |
| `variants` | 在 base 上比较 choices 中的 edits 或已有 rev。views 共用取景尺度，返回各候选所在列、修订号和被拒原因 |
| `rims` | 返回 processed 裁切后留下的边界，在所选修订中按顺序给出顶点和三维位置 |
| `inspect` | 按 `rev` 和 `only` 查询部件、来源、范围和锁定状态。读取默认当前版本 |
| `probe` | `camera` 与 `pixel:[x,y]`，返回最前表面和各层命中，包括部件、面、顶点、重心坐标和毫米位置 |
| `measure` | `part`、`against`、可选 `view`，报告前后间距、被挡住的采样点数和最差位置 |
| `propose` | `base`、`edits`、可选 `label`。提案返回 `rev` 供继续修改或预览，不自动启用 |
| `hair_edit` | 从 `base` 求解一组发束修改 `edits`，返回联动范围、约束、曲线警报与相交变化 |
| `hair_lines` | 读取 `plan`，从发根和发长解算自然垂落、梳理、卷曲三个阶段，写入 `out` 指定的 .npz 和同名离线预览 |
| `hair_relations` | 按材料位置区分融合、贴合和分离。传 `only` 两个部件名可查看分段，`details:true` 可列出全发型问题位置 |
| `hair_groom` | 从 `base` 整理整个导入发型，返回提案、前后冲突统计、形状变化和 HairLab 检查结果 |
| `hair_volume` | 只读测量 `rev` 相对 `reference` 的整体体积、外表面变化、头皮覆盖和转角变化 |
| `hair_crown` | 在 `base` 的独立发束上平滑头顶，以 `reference` 为弧面参照，返回可恢复的提案 |
| `hair_contour` | 把参考弧面分配给独立截面，拟合每个轮廓点的高度和相邻发束的侧边宽度。保留材料导向线和网格拓扑 |
| `hair_flow` | 从背面线稿和指定版本重建外层发型，检查后写入新的 HairLab 文档 |
| `hair_fork` | 从指定版本的母束分出独立、可扭转且能联动的子束。检查整头后写入新的 HairLab 文档 |
| `hair_flow_check` | 按线稿逐处复查当前网格的遮挡顺序、局部间距和可见性 |
| `hair_seams` | 只读测量 `rev` 头顶相邻主发束的高度差和明暗过渡。比较多版时使用相同的 `reference`、`radius_mm` |
| `hair_audit` | 比较 `base` 和 `rev` 的整个导入发型，可用 `details:true` 列出每对相交和定位点 |
| `hair_section` | 在 `center_mm` 的高度横切 `only` 中的两束头发，省略 `only` 可看整头和 HairLab 头模。支持 `middle` 中间版。红色表示截面相交，包含允许融合的区域 |
| `hair_export` | 把 `rev` 导出到新的 HairLab 配方文档 `out`，包含最终造型层，仍可重新导入 |
| `render` | `out` 是新 PNG 路径，`camera`、`mode`、`rev`、`only` 可选 |
| `compare` | 相比 render 多传 `base`，左边为 base，右边为 rev。可用 `middle` 插入中间版。拾取时先扣除相应的 `middle_offset_px` 或 `right_offset_px` |
| `diff` | `base` 与 `rev` 比较实际变化的部件、顶点数、最大和分轴位移 |
| `merge` | `left` 和 `right` 指定同基线提案，返回新的合并提案。写入重叠或读写关联会报冲突 |
| `apply` | `rev` 为提案，`if_rev` 必须等于当前版本和提案基线。连续的多轮提案须沿父子关系依次应用 |
| `restore` | `rev` 为历史目标，`if_rev` 校验当前版本。恢复产生新的当前版本 |
| `history` | 返回版本来源、修改记录和已启用版本的顺序 |
| `export` | `out` 为新 OBJ 文件，可选 `only` 和 `rev`。写入几何、对象名和已设置的顶点法线，毫米单位 |

### 几何输入

详见[新增几何来源](AUTHORING.md)。profile、wrap、drape 的参数可在 propose 中用 reshape 修改。field 用连续距离场做实体。processed 只在创建新静态网格时执行局部加密和裁切。style 修改独立绘制样式。

所有长度按毫米，Z 向上，正面相机位于负 Y 一侧。一个工程的各来源应已在同一坐标系下。`id` 是唯一部件名。`locked:true` 允许读、禁止移动。`color` 用十六进制 RGB。

```json
{"op":"create","sources":[
  {"kind":"loft","id":"base","sections":[[0,0,0,10,8],[3,0,0,9,7]],"sides":32},
  {"kind":"mesh","id":"reference","vertices":[[0,0,0],[4,0,0],[0,0,4]],"triangles":[[0,1,2]],"locked":true}
]}
```

截面字段依次为高度、中心 X、中心 Y、两个方向的半径，以及可选的绕 Z 旋转角度。相邻截面通过三角形连接。`file` 接受 OBJ、STL、PLY、OFF，需传 `path`、`id`、每单位对应的 `scale_mm`。`sculta` 接受脚本 `code` 与实体名 `part`。这些入口不保留材质网络和绑定。

从仓库根目录读取已有发束可用以下任一来源，单独放进 `sources` 数组。

```json
{"kind":"hairlab","path":"examples/hairlab/fork.json"}
```

```json
{"kind":"hairlab","path":"artifacts/hair-studio/hair/midnight/r000003.json","only":["F01"]}
```

`only` 此处填原始发束名。生成后用 `hair.F01` 查询。使用缺少头部信息的配方时，`head_from` 可指向带头模、眼部标记的 HairLab 修订。导入会保留导向线、截面、父子关系及原配方。整头检查请省略 `only`，未导入的束不参与网格检查和联动。多个发型源用 `inspect` 返回的 `origin.collection` 区分。旧工程若只保留了网格，请从原配方新建工程。

### 编辑 HairLab 发型

从仓库根目录运行 [夜希示例](examples/nyxie-hair.json)。示例在同一个基线上分别做整头外扩与局部联动，输出文件使用新路径。只需本地 midnight 第 3 个修订，无需 Blender 或脸部快照。

```powershell
New-Item -ItemType Directory -Path .\artifacts\.temp\form3d\hair-test
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/hair-test/demo.f3d --file form3d/examples/nyxie-hair.json
```

`probe` 在命中发束时返回 `station` 和归一化弧长 `at`。下例将左侧一束的第 68 号采样点向外拉 14 mm，同时固定发梢，让 68 mm 内相同弧长位置的邻束按距离跟随。编号从 0 开始。

```json
{"op":"hair_edit","base":0,"contacts":"report","edits":[
  {"scope":"lock","part":"hair.C.L2","station":68,"delta_mm":[-14,0,0],
   "pin_tip":true,"neighbors_mm":68,"strength":1,"limit_mm":25}
]}
```

| 作用范围 | 选取与求解 |
|---|---|
| `all` | 给整头主束同时施加平滑位移。可用 `spread_mm` 沿头部水平半径扩张或收拢 |
| `group` | 通过 `group` 指定发组，`side` 可选 left、right 或 both。左右按世界 X 轴负、正区分 |
| `lock` | 指定 `part` 和 `station` 或 `at`，控制点精确到位。子束自动随动，`neighbors_mm` 默认为 0 |
| `detail` | 只改一条没有下游分叉的细节束，保留根部连接 |

每项都要给出 `limit_mm`，限制单步表面最大位移。`delta_mm` 为三维向量，`twist_deg` 控制截面滚转。分组和整头操作以 `at` 为中心，`radius` 是高斯分布的标准差，两者都是弧长比例。分组位移是软目标，最终位移由长度和刚度共同决定。`material` 可指定根部、中段、末端和弯卷区的刚度 `root/body/tip/curl`，以及弯曲变化的平滑尺度 `bend_mm` 与扭转刚度 `twist`。求解器按原始段长约束每一段，惩罚弯曲向量与滚转梯度相对原样的变化。分叉沿着主束的局部坐标系跟随，保留原来的偏移和截面。无法到达的硬目标会失败。

默认先按 HairLab 的交叠规则调整前后顺序，`weave:false` 可关闭自动调整。无论是否调整，都会重新检查配方的硬约束。普通网格笔刷不直接修改带导向线的发束。工程把导向线与顶点放在同一修订中，恢复时一起还原。导出后的 `styled_guides` 在 HairLab 完成程序造型后、检查约束前生效。若上游重建改变了原始导向线或滚转，会提示重新造型，避免把旧结果悄悄套到新形状上。

**如何看穿模结果**　`contacts:"report"` 保留用于诊断的提案。`protect` 在出现新相交对、旧对的最大采样侵入加深超过 `threshold_mm`（默认 0.5 mm）或新头皮侵入时拒绝保存。`resolve` 会先根据接触位置带动未编辑的邻束，最多传播三轮，然后执行同样的检查。两束都被指定移动时不会放弃用户指定的目标。失败不写入修订。

网格检查先筛选截面段包围盒，再双向检查闭合网格内的顶点与到最近三角面的距离。没有内部顶点的候选还会用网格边检查穿面。仅边穿面时报告 `edge_only`，不推断侵入深度。分叉和设计上的叠层也计入相交对。新增、消失、加深和减轻分别看 `new/removed/deeper/shallower`。每对的 `point_mm` 可直接传给 `hair_section`。一对发束的峰值不变，局部也可能变差，因此另报同一源顶点与对方发束之间的 `worsened_samples` 和 `hotspots`。头皮使用 HairLab 径向采样面。只检查导入发束之间的静态几何，未覆盖单束自穿、连续运动和其他模型。

`hair_edit` 只统计涉及修改束的相交，`hair_audit` 扫描整个导入发型。曲线警报定位新增急折、正面和侧面额外反弯、滚转突变和末端突然变粗。`compare` 使用 `mode:"studio"` 查看接触阴影，`linkage` 把主束、子束、邻束、避让束区分开，`warnings` 在右图标出曲线警报的投影位置。标记穿透遮挡，必要时用 `only` 单独看命中的发束。

### 只查看整头发线

```json
{"op":"hair_lines","plan":"form3d/examples/nyxie-lines.json","out":"artifacts/.temp/form3d/nyxie-lines/Nyxie-3stages.npz"}
```

请使用未占用的输出文件名。夜希样例在 `nyxie-lines.json` 中指定 Fusion04 头模，通过 `pattern` 读取分区线稿。剪裁表 `cut` 依次指定方位角、从头顶量起的极角、发长（毫米）。自然垂落时只用发根、出发方向、长度、材料、重力和接触约束。梳理和卷曲再读取线稿走向，卷度与梳起高度可在 `angles` 和 `brush` 中修改。`temple` 依次控制鬓发往后梳的角度、发梢卷曲方向和卷曲区间的长度倍率。

`xyz_mm` 五个维度依次是阶段、发束、束内发线、采样点和 XYZ 坐标。加上 `origin_mm` 可还原到角色坐标。束内中间一根为主导线，主导线之间按融合、贴合、分离规则处理接触，细线单独求解弹性与头球间距。输出只含静态曲线，不改动角色或工程版本。

要在已解算的三阶段结果上单独调整后发，可使用 `nyxie-rear.json`。其中 `source` 指向原三阶段数据，`rear.source` 指向从夜希原画提取的走向和半宽表。后发按背面 B 编号匹配，保留其他分区的位置。原有发线仍在 `xyz_mm`，宽束增补的细线在 `extra_xyz_mm`，`extra_owners` 给出每根增补线所属的发束序号。

```json
{"op":"hair_lines","plan":"form3d/examples/nyxie-rear.json","out":"artifacts/.temp/form3d/nyxie-lines/Nyxie-Rear02.npz"}
```

### 按原稿梳理刘海与后发

夜希的发束示例沿用上一步的发根和头模，按正背面原稿曲线确定发长，再解算三阶段。卷曲时锁定梳理后的头顶段和截面。离线预览可以在上色发束、黑白线稿和主导线之间切换，也可以对照正背面原稿。间距检查针对主导线，发束表面允许叠压。

```json
{"op":"hair_lines","plan":"form3d/examples/nyxie-ink.json","out":"artifacts/.temp/form3d/nyxie-lines/Nyxie-Ink03.npz"}
```

这个示例的 `xyz_mm` 每束只保存主导线。`crown_count` 记录每束固定的采样点数，`sections` 的十个分量依次为宽度方向、法向、正负两侧半宽、半厚度和分层偏移。方向各占三个分量，距离单位为毫米。由 `draw_locks` 选择需要画外轮廓的发束。

### 整头自动整理

[夜希整头整理示例](examples/nyxie-groom.json) 接着上面 `nyxie-hair.json` 的局部联动结果运行，输出背面和三个真实横截面的前后对比，以及可在 HairLab 继续编辑的文档。示例工程的第 2、3 版对应夜希工作工程的第 4、5 版，示例保留为提案。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/hair-test/demo.f3d --file form3d/examples/nyxie-groom.json
```

先用 `hair_relations` 检查。下例沿主束和分叉各自的原始弧长定位接触。一个发束对可以在不同区间有不同的关系。查看两束时，`nearest_spans` 是第一束各站到第二束最近导向点的关系。实际冲突按两边表面的接触位置判定。

```json
{"op":"hair_relations","rev":4,"only":["hair.U1.25.d1","hair.U1.25"]}
```

| 关系 | 默认判断 | 处理 |
|---|---|---|
| 融合 `merge` | 子束起始 18% 且主束位置距分叉参数小于 0.24，或起点相距不足 12 mm 且两束都在最初 11.5% | 保留连接处的体积交叠，独立发束仍可编辑 |
| 贴合 `fit` | 同组或主从束，切向点积大于 0.83，双方都在最后 10% 发梢之前 | 截面相邻，局部目标间距 0.16 mm |
| 分离 `separate` | 其余发束、横穿、尖端及配方指定的交叠区 | 引导细束绕过相邻发片，并按交叠规则保留先后关系 |

这些是可检查的几何启发式规则。局部艺术意图可用 `rules` 指明。可选的 `range` 只约束 `part` 的弧长区间。优先级从高到低依次是显式规则、HairLab 交叠规则、默认判断。HairLab 约束在提交前还会独立复查。

```json
{"op":"hair_groom","base":4,"gap_mm":0.38,"limit_mm":22,
 "rules":[{"part":"hair.C.L2.fine","other":"hair.C.L2","range":[0,0.12],"mode":"merge"}]}
```

`gap_mm` 是分离时的目标间距，`limit_mm` 是单个表面顶点相对基线的硬位移上限。未开启体积保护且无冲突时返回 `unchanged:true`。成功的提案可继续比较、导出或用 `apply` 启用。整头求解只对同一来源中已导入的发束生效。用完整配方导入以覆盖所有关系。

整理保持导向线、裁切长度、滚转及网格拓扑，在每站的局部坐标中另存两个中心偏移、左右半宽及厚度修正。宽度与厚度各至少保留原值的 36%。先共同求解平滑截面及层序，再处理横穿与分叉脱离，最后尝试平滑表面并恢复厚度。检查不通过的提案不会写入工程。导出文档的 `styled_guides` 含有 `fit_layer` 和截面基准，HairLab 可恢复同一形状。

看 `conflicts` 判断仍有多少对出现不允许的穿插。`total_pairs` 包含允许融合的位置。`groups` 分组数不能直接相加，同一对可能有多种关系。检查覆盖被包住的顶点、边穿面以及已有根部交叠的第二处穿插。`shape.unresolved_cell_bounds` 记录经过包围盒筛选后仍无法用分离平面排除的非融合截面段对。大于 0 时以三角网格复查为准。这里评估静态束间接触，不承诺动画中不会穿插。`section_area_ratio` 表示逐站截面积之和与原始值之比，包含被其他发片覆盖的内部体积。表面中心的转折变化独立于导向线报告。

### 保留饱满度和头皮覆盖

从原始发型一次整理时给 `hair_groom` 增加 `"preserve":{}`。已完成穿模整理时，指定原始发型的 `reference` 版本。两版应使用相同的导向线、滚转和截面底稿。举例来说，夜希工作工程从第 5 版恢复第 4 版的饱满度，三版分别保留在历史中。

```json
{"op":"hair_groom","base":5,"preserve":{"reference":4,"close_mm":2.5},"limit_mm":22}
```

成功后用实际返回的版本号继续。在上面的示例工程中，整理前、分离后、恢复体积后的版本号依次为 2、3、4，可接着运行 [恢复和三版对比示例](examples/nyxie-volume.json)。

```json
{"op":"hair_volume","reference":4,"rev":6}
```

体积按三维实体的并集估算。以头模中心为原点，沿立方体六面的 497,664 个方向与三角网格求交，把同一方向上重叠的区间合并，再按立体角积分。`volume_cm3` 是估算值，`volume_ratio` 比较实际占据的空间。`section_area_ratio` 仍逐站累加截面积，包含重复部分。`open_rays` 记录交点未能配对的方向数。

保护区从参考发型已有的覆盖范围生成。`close_mm` 默认 2.5，表示填补小缝时采用的邻域半径，设为 0 可保留原有开口。径向检查仰角 20° 以上的区域，排除离头皮过远的悬发。`missed_rays` 是未覆盖的保护方向数，`newly_bare_rays` 只计参考版原本覆盖的位置。`crown_gap_mm2` 独立计算头顶中心区域的俯视投影空隙，范围是头模横向两半径的 72%。两项都是离散采样，不能推断任意角度的遮挡情况。

求解器按整头体积差调整各截面，优先利用有空间的方向。外层轮廓、截面中心转角、分叉连接和穿插都会重新检查。`volume.separated` 与 `volume.final` 都相对同一参考版，`shape` 则相对本次操作的基线。无合格解会返回原因并保留当前版本。

### 平滑头顶的发束交界

先完成穿模整理和体积恢复。用 `hair_crown` 指定当前发型和想保留的大块面造型。两个版本的导向线、滚转和截面底稿需要一致。夜希工作工程使用第 6 版和第 4 版。示例工程接着 `nyxie-volume.json` 运行 [nyxie-crown.json](examples/nyxie-crown.json)，对应版本号为 4 和 2。

```json
{"op":"hair_crown","base":6,"reference":4,"radius_mm":10,"normal_strength":0.77,"limit_mm":12}
```

先用主发束的外表面拟合参考弧面，把高低不平的边缘移近这个弧面，在露出内层的位置横向调整宽度。再沿相邻发束的实际交界降低台阶，重新处理细分叉、覆盖和急折。呆毛和交叉细线不参与参考弧面的拟合。参考弧面只用于计算，发型仍由原来那批独立网格构成。两种候选分别检查穿插、分叉、头皮、发量、弯折和交界改善，只有通过检查的方案才保存。

`radius_mm` 指参考弧面的平滑尺度。`normal_strength` 在 0 到 1 之间，控制相邻发束对齐光照方向的程度，设为 0 可只调整实体形状。`limit_mm` 限制相对基线的表面位移。自定义法线与发束一起保存在工程、HairLab 实体和 OBJ 中。再改一束的形状时，会让该束恢复几何法线。用 `diff` 的 `normals` 查看法线变化，可再次运行平滑操作。

```json
{"op":"hair_seams","rev":7,"reference":4,"radius_mm":10}
```

`mean_step_mm` 是头顶两个相邻方向分别命中不同主发束时，到头模中心的距离差绝对值的平均数。`p90_step_mm` 是同一指标的第 90 百分位。`seams` 统计交界采样次数，同一对发束可能被命中多次。各版使用同一参考区域，实际命中位置随几何改变。该指标反映局部台阶，不能当作两束之间的最短距离。`mean_normal_deg` 单独报告这些点的着色法线夹角，受 `normal_strength` 影响。穿插检查始终使用实体网格。

### 按整体曲面设计发束截面

在已完成穿插整理的版本上调用 `hair_contour`。夜希工作工程从第 7 版出发，以第 4 版为造型参考。示例工程接续 [nyxie-crown.json](examples/nyxie-crown.json) 后运行 [nyxie-contour.json](examples/nyxie-contour.json)，对应版本为 5 和 2。

```json
{"op":"hair_contour","base":7,"reference":4,"radius_mm":10,"normal_strength":0.77,"limit_mm":9}
```

引擎从头顶外部向内采样，把弧面目标分配给实际命中的发束。它可以分别调节每个截面的上缘和下缘，在弧面上找出相对的两条侧边，按空间余量分配宽度。每个点都留在原来的截面平面内，发束的根部、导向线和尖端不随曲面改写。细发穿出的位置会保留让路空间。局部高度保存在 `styled_guides` 的 `contour` 中，以毫米记录每个采样点相对原截面的厚度方向偏移。修改导向线时，这组偏移跟随截面的局部坐标系移动。

命令继承基线的接触规则，限制新增搭接，检查截面厚度、分叉连接、网格翻面、分离面、头皮覆盖和总体积。交界平均落差必须降低，第 90 百分位不能变差。检查失败不会新增版本。成功后可用 `hair_section` 横切两束头发，紫色和金色表示独立网格，红色表示两束在这一高度的重叠。体积、覆盖和接触检查沿用静态模型的范围。

### 从背面线稿重建发束

`hair_flow` 读取 HairLab Atlas 的 B 视图。请在 [发束设计文件](examples/nyxie-flow-plan.json) 中指定哪些原有发束保留、哪些裁短，以及新发束的路径、宽厚和收尖方式。夜希的 B04 和 B05 各自沿 B14 和 B15 的线条收尾。B07 与 B09 是独立的宽束，交叉处由 B09 压在上方。

在 `character-3d` 根目录可用以下命令重建夜希。第一个请求基于原工程的第 8 版，第二个请求把输出和原有头模快照读入独立工程。两步均需使用未占用的输出路径。改名时同步修改两个请求中的 JSON 路径。发束数量可以变化，原工程不写入新版本。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie.f3d --file form3d/examples/nyxie-flow.json
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie-flow-v9b.f3d --file form3d/examples/nyxie-flow-scene.json
```

`origin_px` 是头部中心在背面图上的位置，`px_per_mm` 分别标定水平、竖直比例。`path` 可以引用线稿编号、截取一段可见控制点（如 `B04/1:6` 取第 2 到第 6 点），或用图上坐标补足遮挡区。深度来自头部横截面半径表 `meridian_mm` 或逐束指定的 `depth`。仅凭一张背面线稿无法唯一确定深度。设计文件中的 `lift_axis` 控制三轴避让权重，`profile` 给出相对弧长和宽度系数。每束独立计算截面和法线。

`map` 记录线稿编号和模型发束的对应关系。生成器先铺下层，再按明确标注的前后顺序安排上层，无标注时沿用设计文件中的顺序。遇到循环需要拆分相应发束。每处检查在标注点附近的 `search_mm` 半径内发射背面正交射线。两束必须有投影重叠，上束背面到下束正面的间距在重叠采样处均为正，并且上束至少在一处能被整头视图看到。没有前后标注的接触单独计数。全头穿插和头皮覆盖另用三维网格检查。

HairLab 的 `custom` 配方用 `sampled` 逐站保存 XYZ、左右半宽、厚度和滚转角，保留原有分支关系与截面修正。编辑后可以在新工程上再次执行以下只读请求。它需要原线稿和设计文件，只复核标注处的顺序，整头穿插请用 `hair_relations`。

```json
{"op":"hair_flow_check","atlas":"artifacts/hair-studio/hair/midnight/Nyxie-Atlas.json","plan":"form3d/examples/nyxie-flow-plan.json"}
```

### 发根贴合和内卷

[夜希第 10 版设计](examples/nyxie-flow-v10-plan.json) 仍从原工程的第 8 版保留前发和支撑层。先把原来的内层发尾裁短，沿背面线稿 B41 至 B62 重建后颈的 22 束内卷，再铺外层。以下命令生成独立的 HairLab 文档和 Form3D 工程。重做时请同时改写两份请求中的输出、输入路径，并使用新的工程文件名。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie.f3d --file form3d/examples/nyxie-flow-v10.json
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie-flow-v10b.f3d --file form3d/examples/nyxie-flow-v10-scene.json
```

打开 `fit` 后，根部的目标间距从 `root_gap_mm` 在 `root_span_mm` 毫米内逐渐过渡到束身的 `gap_mm`。每束单独平滑避让位移，`fair_mm` 越大，遇到障碍时弯曲的范围越长。除了从外层向内找支撑面，还从内层顶点反查外层，减少发尖落在相邻采样点之间的漏检。可在 `fit.taper_roots` 按组指定裁短发束靠近发根处的收窄比例，发根位置不动。

`fill_mm` 限制单束向内补厚的最大毫米数。只有内侧截面能加厚，正面、两侧边界和尖端保持不动。补厚时会预留 `fit.fill_clearance_mm` 指定的距离，省略时用该束的 `gap_mm`。这些距离是采样时的目标，生成后还会独立检查整头的实际网格穿插、头皮覆盖和标注遮挡。未配置 `fit` 的旧方案仍按原算法计算避让。

### 分叉、扭转与分离

`hair_fork` 在已有三维发束上选择分叉位置。[夜希 V11 请求](examples/nyxie-flow-v11.json) 以 V10b 的第 0 版为输入，针对后脑主束、侧发、刘海和后颈设计了 25 个分叉。第二步将新发型和同一头模一起载入独立工程。已有输出不会被覆盖，调整配方重跑时请同步更新请求的输出、建场文件的输入和新工程路径。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie-flow-v10b.f3d --file form3d/examples/nyxie-flow-v11.json
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie-flow-v11.f3d --file form3d/examples/nyxie-flow-v11-scene.json
```

`forks` 的键是新子束的 ID。每条设计用 `parent` 指向输入中的母束 ID，均不带 `hair.`。按母束从根到尖的弧长比例，`at` 指定分叉点，`to` 指定子束跟随母束到何处，默认到 1。`side` 取 -1 或 1，沿母束自身的截面宽度轴选择一侧。`share` 指定该侧半宽逐渐让出的比例，须大于 0 且小于 1。同一次请求中，每束的每一侧可以分出一束。载入结果后，可以从子束继续分叉。

`sweep` 从一行全零开始，进度严格递增至 1。每行五列依次为进度、向选定侧展开的毫米数、向外抬高的毫米数、沿母束前进的毫米数、绕子束切线扭转的角度。负值可用于向内回勾、回收或反向扭转。可用 `parent_twist_deg` 调整分叉之后的母束滚转。子束的起点位于母束外表面附近，目标间隙从 0.06 mm 逐渐过渡到 `gap_mm`（默认 0.52 mm）。求解按请求顺序处理子束，后生成的子束会避开先前的几何。

母子束保留各自封闭的网格。HairLab 保存 `parent` 和 `at`，Form3D 的 `hair_edit` 能带着子束移动。返回的 `branches` 逐束报告根部采样点和尖端到母束表面的最近距离。若根部离母束超过 0.2 mm、子束未分开、截面折返、自交、出现新子束穿插、整头违规穿插或头皮新增露出，命令会拒绝写入。可同时提供 `atlas` 与 `plan` 检查线稿标注的遮挡关系。后续大幅度编辑应重新检查相交和遮挡。

### 编辑与观察

- `brush` 和 `arap` 选取 `vertex` 或 `point_mm`（取最近顶点），使用 `radius_mm` 沿网格边传播，`core_mm` 控制整体移动范围。`delta_mm` 是三维位移，`limit_mm` 约束单次操作的最大移动。可用 `preserve:"front"` 只允许前后方向变化。ARAP 需要可移动区域和足够的固定边界。
- `conform` 按 `view` 从相机一端向 `against` 发射射线，只把离目标表面太近的顶点往相机方向推。`gap_mm` 表示最小间距，`limit_mm` 表示最大可移动距离。缺失投影、间距未满足、超过上限或出现局部面翻转会拒绝该提案。采样检查不能代替完整碰撞检测。
- `camera` 包含 `view`、`size:[宽,高]`、`center_mm` 和 `width_mm`。支持 front、three、side、left、back、top 和任意水平角度。渲染返回实际相机，把它原样传给 probe。像素以左上角为原点，从 0 开始。`mode` 可用 shaded、flat、normals、clay、studio 或 anime。透明度、贴图和 anime 的视角修正不参加拾取。

## 重现夜希的压眉样本

本机已保留 `artifacts/.temp/form3d/ef01-226.f3d`，当前版本 3，基础版本 0。可以直接查询，无需重复加载 .blend。

```powershell
'{"op":"diff","base":0,"rev":3}' | python -X utf8 -B -m form3d --db artifacts/.temp/form3d/ef01-226.f3d
```

[nyxie.json](examples/nyxie.json) 指定需要读取的 11 个部件。`blender_snapshot.py` 仅取当前帧，`--python-expr` 这一段专门用于本地夜希动作库。下面是从新工作区开始的复现命令。已有快照时跳过第一段，已有目标图片时更换示例里的输出名。

```powershell
$blender = (Get-Content -Raw -LiteralPath .\local.json | ConvertFrom-Json).blender
$expr = "import sys,bpy;from pathlib import Path;sys.path.insert(0,str(Path(bpy.data.filepath).parent));import nyxie_motion as motion;motion.use('ef01',226);bpy.context.view_layer.update()"
$task = New-Item -ItemType Directory -Path .\artifacts\.temp\form3d -Force
& $blender -b --factory-startup --disable-autoexec (Resolve-Path .\artifacts\midnight-cat\Nyxie-Fusion01-Lite.blend).Path --python-exit-code 1 --python-expr $expr --python (Resolve-Path .\form3d\blender_snapshot.py).Path -- (Resolve-Path .\form3d\examples\nyxie.json).Path (Join-Path $task.FullName 'ef01-226.npz')
```

```powershell
python -X utf8 -B -m form3d --db artifacts/.temp/form3d/brow-session.f3d --file form3d/examples/nyxie-edit.json
```

[nyxie-edit.json](examples/nyxie-edit.json) 从同一基线修改两侧眉毛，再合并、比较和启用。快照是给求解器的静态几何，无法替代绑定源工程。`probe` 返回的 `source_vertices` 指快照所取的求值网格，不能直接拿去修改带修改器的原始网格。

针对版本、约束、拾取和发束的本地检查可用 `python -X utf8 -B -m unittest form3d.test_engine form3d.test_hair`。
