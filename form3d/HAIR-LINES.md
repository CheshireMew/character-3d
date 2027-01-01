# 从线稿到发片与跨视角发束

以下操作均在 `character-3d` 根目录运行。需要创建工程、调整三维发束或查询会话命令时，见 [Form3D 操作说明](README.md)。

## 细发投影与遮挡

`hair_strand_review` 读取现成毛发。它不调用生成器、不替换角色，也不使用展示用发片。通过 `python -X utf8 -B -m form3d --file 请求.json` 或 `Session.call` 调用。Designer MCP 中名为 `form3d_hair_strand_review`，省略 `op`。文件路径从进程工作目录解析，建议输入用绝对路径。多工程 MCP 的相对输出路径在工作台目录下。只有引用工程部件时才需指定工程。

### 先看输入

~~~json
{"op":"hair_strand_review","source":{"path":"bob_ue_groom.abc","guides":"bob_guides.abc"},"context":{"cap":{"obj":"bob_scalp.obj","space":"z-up-m"}},"scalp":"cap"}
~~~

- ABC 仅支持 AnyHair 和 AnyHair WebGPU 的静态 UE Groom。依照该导出器从厘米转到 Form3D 毫米，位置为 `10 × (-Y, -X, Z)`，半径为直径的一半。只画 RenderStrands。可选 `guides` 核对同序点列，内嵌引导线不重复计算。只有引导线不能判断覆盖。不认识的归档先用原软件读取。
- NPZ 给 `source` 传 `path` 和 `space`。支持 `z-up-mm`、`y-up-mm`、`z-up-m`、`y-up-m`。向上为 Y 时正面朝 +Z。规则 `xyz` 为根数 × 每根点数 × 3。变长用总点数 × 3 和首值 0、末值总点数的整数 `offsets`。可选逐根 `groom_guide` 用 1 标引导线。`radius` 与点列同单位，去掉坐标末维。没有实测半径时可显式传统一 `radius_mm`，结果仅作假设。每层可用 `center_mm` 在换轴后平移。
- `baseline` 与 `source` 同格式。只改材质时可用 `protect_mm:0` 保护原有点列。检查包括根和尖，按原顺序逐点比较，布局改变时无法证明保形。看 `movement` 的最大偏移、发丝号、点号和半径变化。比较不同密度只量投影时省略 `protect_mm`。
- `context` 中各项可用工程部件名、`{"npz":"surface.npz"}` 的毫米网格（v 与 f 或 q），或带 `space` 的米制 OBJ。工程部件可传 `rev` 固定修订。用 `scalp` 指定其中的头皮，`roots` 报候选根点到最近三角面的第 95 百分位、最大距离和对应发丝号，可选 `max_root_mm`。这不能检查左右是否反了，另对照分缝和非对称特征。

### 在同一画幅看局部

~~~json
{
  "op":"hair_strand_review",
  "baseline":{"path":"before.npz","space":"z-up-mm"},
  "source":{"path":"after.npz","space":"z-up-mm"},
  "context":{"skin":{"npz":"face.npz"},"pin":{"npz":"clip.npz"}},
  "samples":4,
  "shots":[{"camera":{"view":"front","center_mm":[0,0,0],"width_mm":60,"size":[640,480]},
            "regions":[{"name":"眉心","part":"skin","box_px":[260,180,345,228],"min_cover":0.85,"max_gap_mm":1.2},
                       {"name":"发夹","part":"pin","box_px":[440,125,560,240],"max_cover":0.1}]}],
  "out":"strand-review.png"
}
~~~

框从左上角起算，按左、上、右、下填写，不含右和下边界。先选本应被遮住或本应露出的区域，示例值不通用。加入斜面时重新定框。每个方向按 `samples` 倍采样，默认 3。可选的新 PNG 每行一个机位，左基准、右候选，未给基准时只看候选。深灰为可见发丝，浅灰为参照面，近白为背景。需要单看新增层时仅传该层。

每个区域只统计加发前在参照面中可见的目标样本。逐段投影，按端点半径插值并估计最近深度，背后的发丝不会遮住前面的脸。`covered` 和 `clear` 分别是遮住和未遮住的比例，`change` 是候选减基准的覆盖率。`gap_mm` 为区域内连续未遮挡的最大水平跨度，`gap_px` 给出起点 x、行 y 和终点 x。它不能代替查看斜缝、真实透光和颜色。用 `depth_mm` 替代 `part` 时仅测整个框中位于指定平面之前的发丝，深度从相机中心目标点起算，朝相机为正。

`state` 为 `fail` 时看 `failed`。目标没有露出、深度重合或采样间距大于发丝直径中位数时看 `review`，先查显隐或缩小取景。命令数组在上述问题处停下。`measured` 只表示指定测量已完成。实际效果仍要用同一候选、相机和材质检查。工程部件为静态几何，不含透明贴图、毛发散射和动画。

## 原生发片与主发线

按目标选择入口。一次普通建模仍用 [build](WORKFLOW.md)。下面的 `create` 示例只建立可恢复的初版，便于先看发线。CLI、常驻会话和 Python 的 `Session.call` 可接受同样的请求。文件路径从启动目录解析，生成 SVG 需已有目录和新文件名。

### 已有发线，只看不算

~~~json
{"op":"hair_guides","path":"groom.npz","stages":["combed","curled"],"mode":"center","views":["front","back"],"out":"flow.svg"}
~~~

也可用 `rev` 代替 `path`，省略两者时读当前工程。支持已存的原生发片、含导向线的工程发束、Form3D 发线 NPZ 和 HairDeck 原始 JSON。原始 JSON 可用 `space`、`center_mm` 指定坐标。NPZ 的细线组只取原本保存的中线，独立补丝不参与。没有已存双边时不能请求 `edges` 或 `both`。用 `only` 给出主线名数组。没有指定 `stages` 时返回所选束共有的阶段，旧档的 `source`、`comb`、`curl` 仍按原名读取。

省略 `out` 和 `views` 时返回工程坐标 `lines_mm`，可直接做后续标记。NPZ 如有 `head`，返回记录的头模路径及原点。该路径只能说明当时选择的来源。SVG 以相同尺度展示各阶段的构造线，包含被遮挡的部分。它不加载头模、生成额外发丝或执行物理求解。需要辨认谁挡住谁时回到实面检查。

若是从头生成普通三阶段发线，`hair_lines` 的基础方案可把 `bristles` 设为 1 或省略，只解主线。需要附属线时才给每束指定大于 1 的奇数。基础方案卷曲时默认固定梳后弧长的前 30%，可用 `protect_through` 覆盖。线稿、后发和加密专用方案沿用各自的分区及存档要求。

### 原样读入发片

~~~json
{"op":"create","sources":[{"kind":"hairdeck","id":"deck","path":"cards.json","space":"y-up-m"}]}
~~~

`path` 和内联 `cards` 二选一。数组每项含 `shape`、`seq`，可选 `colors`。支持 `square`、`triangle`。每行依次为位置三列、宽度、厚度参数、根部宽轴三列。原生函数只读取第一行的宽轴。颜色沿原生 UV 插值。导入不会重梳、自动铺内衬或变形贴头，`constraints.solved` 为 false。卡片名从 `deck.000` 开始。可选 `scalp` 供检查，缺少时不推断头皮。

默认 `y-up-m` 从米制 Y 向上转换到工程毫米制 Z 向上。已是工程轴向的米制卡片用 `z-up-m`。可选 `center_mm` 是转换后的平移，默认零。头部局部坐标需要给出该版头模的中心。五列 CHARM 文件不能从这里读入。配对的带头与纯发 GLB 分别用下面的命令复查。

~~~json
{"op":"hairdeck_check","path":"cards.json","space":"y-up-m","glb":"hair.glb"}
~~~

仅对未变换、非交错、内嵌的静态索引网格比较。支持合并的 `hair_cards` 和按 JSON 次序分片的 InkDeck。工程模式用 `rev` 代替 `path`，可省略 `glb`，提供时按网格名或合并顺序匹配。返回逐片最大顶点偏差、面索引是否一致、遗漏的退化面数。外部 GLB 的顶点容差为 0.00025 mm。仅清除退化面记 `review`，其余几何偏差超限记 `fail`。批量请求遇到这两种状态会停下。带骨架或节点变换的交付文件走原有交付回读。

### 从多视角双边求解

在角色资料的 `sources` 中放一个 `kind: "hairdeck"` 来源，使用 `locks` 代替已有发片，并给出 `scalp.center_mm` 和 `scalp.radii_mm`。同一批需相互避让的束放在同一个来源中。可直接运行[前后两束示例](examples/hair/native-cards.json)，用新的工程和预览名。

~~~powershell
python -X utf8 -B -m form3d --db shape.f3d --file form3d/examples/hair/native-cards.json
'{"op":"hair_guides","mode":"both","only":["demo.arc"],"views":["front","side"],"out":"arc.svg"}' | python -X utf8 -B -m form3d --db shape.f3d
'{"op":"hairdeck_check"}' | python -X utf8 -B -m form3d --db shape.f3d
~~~

每束指定 `id`、`group`、`shape`、`depth_mm`、`protect_through`。沿用双边样条的 `edges_mm` 或 `edge_fit.views`。后者用已配准的正交相机和每条边的 `[t,x,y]` 画面标记。可见的发尖另标 `tip_px`。没有三维初稿时，需要能恢复深度的不同机位和足够对应点。`usage: "holdout"` 只复核，不参与定形。原画的遮挡和束归属由制作者判断。示例的刘海用正侧双边起稿，留斜面复查。后片用一对三维边控制整片长弧。

`depth_mm` 用作原生 thickness 输入。三角型实际厚度与该参数不同。双边默认收在同一点，原生函数保留零面积的尖端面。若要让末站有实宽，可在起稿时声明 `tip_mm: [宽度, 厚度参数]`。原样导入不接受此选项。不要为消除警告修改已有发片。普通建模仍会报告退化面。

发长来自每束双边中线。自然垂落沿初始切向起步，受重力和头皮接触影响。梳理跟随双边，松开发尾。卷曲锁住从根部到 `protect_through` 所指弧长比例的上段，额外固定原生切线所需的采样点，再按原画目标收梢。三阶段使用同一宽厚和根部宽轴。求解复用 Bundle、阶段转弯限制、整段头皮检查和分区间距策略。未满足间距、发长或保护区约束时保留错误，不静默切换造型算法。可传 `material`、`gravity`、`samples`、`spacing_mm`。`stage` 任选 `natural`、`combed`、`curled`，默认卷曲。其余阶段的宽边留在同一工程供查阅。

普通建模的 `hair` 记录构造、输入拟合及保护段位移。`checks.hairdeck` 在实际修订上重查原生几何，有头皮时检查全部有效三角面与椭球的裕量。负值表示侵入，数值是归一化半径差乘最短半轴。提供线稿时，`projected_edges` 用原生两侧宽边复测各视角，含留出角度。单束可指定 `max_error_px` 限制对应点最大误差。超限阻止本次交付。未设容差时保留实测值供判断。宽边投影不能代替整头遮挡、束间实面与动作复查，按需另给 `hair_review` 或动作。

### 在原工程返修

原样导入的发片默认锁定，新画的 `locks` 默认可重建。创建时可用 `locked` 明确指定。用 `hair_rebuild` 提交 `base` 和更新后的 `sources`，同一来源的发片保留原名称并整组提交，避免漏掉参与间距求解的邻束。锁定、已绑定或不完整的组不能直接替换。原生发片不可在重建时换成自定义截面。检查失败不写修订，通过后生成候选，原版仍可对照。复查时给 `hair_guides` 和 `hairdeck_check` 传候选的 `rev`。

### 算法和旧版

本机保留 HairDeck 版本 `2f954d5cc13185709af45dfa0940d4b9310b838c` 的 [mesh.py](_vendor/hairdeck/cards/mesh.py)、[frames.py](_vendor/hairdeck/cards/frames.py) 和 [Apache 2.0 许可](_vendor/hairdeck/LICENSE)。直接调用 `card_mesh_vf` 和 `card_uv`，无需训练或调用图片预测模型。此入口也不自动把任意原画分成发束。

`form3d.hairdeck` 是旧夜希自定义十四点截面试验。`form3d.inkdeck` 是指定角色的原生发片旧方案，可用 `--sheet` 指定当时配准的线稿。它只保存梳理和卷曲两阶段，内层含推测。换角色用上面的统一来源，勿套用旧版的发束名、头模和像素位置。

## 从分区线稿生成发线和发片

[夜希示例](examples/nyxie-strand-cards.json)使用本机的四区线稿和 Fusion03-Arm 播放版。先在 `locks[].edges` 分别标出每片的两条边，从根到尖依次填写像素坐标。程序在标记点之间沿墨线追踪，按弧长在两条边之间生成发线，再用头部上半区拟合的椭球约束发根与垂落方向。前后层次、侧发镜像和回钩幅度由示例指定。后颈内层从后发下缘取长度。

在 character-3d 目录运行，给输出指定尚未使用的文件名。

```powershell
$work = 'artifacts/.temp/form3d/nyxie-cards'
python -X utf8 -B -m form3d.strand_preview form3d/examples/nyxie-strand-cards.json --db "$work/shape.f3d" --html "$work/shape.html"
```

工程第 0 版为自然垂落，第 1 版为卷曲造型。HTML 包含夜希的脸部贴图和发色预览，可以离线旋转、切换分区和调整卷曲程度。只需单个造型时，使用 `create` 的来源 `{"kind":"strand_cards","plan":"form3d/examples/nyxie-strand-cards.json","curl":0.7}`。卷曲系数从 0 到 1，改变线段方向并保持长度。当前只解算静态造型和头部接触，发片允许彼此穿过。

## 从五视图重画二维头发

在 character-3d 目录运行 [夜希线稿示例](examples/nyxie-vector.json)。首次运行需要 `requirements.txt` 中的 OpenCV，导出对比图还需要 PySide6。已有结果时先修改示例中的输出路径，命令会保留同名文件。

```powershell
python -X utf8 -B -m form3d --file form3d/examples/nyxie-vector.json
```

`hair_vectorize` 读取发型模块的 `hairlab.atlas.1` 图集和各视角线稿，生成 `form3d.hair-drawing.1` 文件。识别参数按夜希约 1254 像素见方的彩色线稿设置。黑色笔画决定可见边界，浅底色和箭头颜色辅助判别分区。箭头挡住笔画时，只在端点方向和颜色位置相符的地方尝试补线，结果记在 `repairs`。各视角独立计算，坐标以图像左上角为原点，向右和向下为正。

- `regions` 保存可见色块。一个发束可能被遮挡分成几块，同一块里也可以有多条走向。`graph` 用共用端点、三次贝塞尔曲线和左右区域表示边界。左右以沿曲线前进的方向为准。
- `strokes`、`context`、`arrows` 分别保存笔画外形、灰色参考线和走向箭头。笔画外形保留从粗到细的变化。路径采用 SVG 的 `M C Z` 命令，复合轮廓使用奇偶填充。
- 原图集的 `locks` 与 `contacts` 在提取轮廓之后才参与标注。逐段采样已有走向，`guides.overlaps` 记录各可见区域所占比例。最大占比至少 30% 时将该区域列为候选，否则 `region` 留空。候选关系不会添加分界线，也不推断被遮住的部分。

`hair_redraw` 只传 `source` 和 `out` 就能从保存的路径绘制各视角的 SVG。另传 `atlas` 时还会输出原图在左的并排 PNG 和 `index.html`。对比页按相对路径读取原稿，支持联动放大、图层开关和点选色块。独立 SVG 不依赖原稿。整个流程无需创建三维场景。

### 跨视角认束与遮挡补线

有了 `Nyxie-2D.json` 后，运行 [五视图配对示例](examples/nyxie-correspond.json)。结果目录中的 `index.html` 可离线打开。在表里选一行能看五个角度，点图可放大。用“全部断口”查看遮挡前后的接续，用“断口方向存疑”筛选两边指向不一致的位置。页面地址末尾加 `#F29` 可直接查看对应编号。

```powershell
python -X utf8 -B -m form3d --file form3d/examples/nyxie-correspond.json
```

`hair_correspond` 接收 `source` 和 `out`。`highlights` 每组只给一个起始编号，`examples` 选局部放大的断口。这两项只控制出图。算法使用夜希的五视图布局、发型分区和已有走向标注，在各视图的发旋、月饰侧、外缘和下缘建立局部二维坐标。它比较可见弧段的方向、弯曲、位置和遮挡次序，允许缺席，再检查多个角度的配对是否相互冲突。视角内同色块的多个箭头可以共存。

`Nyxie-Links.json` 中的 `tracks` 是对应假设。每组每个角度至多一条走向，组数不代表物理发束数。`strong` 表示线索较强，`likely` 表示一般候选，`tentative` 表示有歧义，`single` 表示保留单视角。强弱来自代价及其与备选项的差距，没有换算成概率。

`observations` 按走向编号索引。`d` 是可直接绘制的整条 SVG 三次贝塞尔曲线。`pieces` 依次记录原可见段、断口以及推测的发根或发梢，`ref` 给出借用走向的编号。中段按两端切线平滑接续，有可用的其他视角时再用连续可见段约束弯曲。没有端点的根梢按局部范围或邻近曲线外推，始终保留为待核对的假设。只画 `visible` 和 `gap` 就能避开开放端的猜测。`same_cell` 和 `alternatives` 分别记录同一分区内的其他标注和备选配对。

算法思路参考了[多视角部分对应的一致性](https://proceedings.mlr.press/v32/chend14.html)和[线稿缺口的切线补全](https://onlinelibrary.wiley.com/doi/full/10.1111/cgf.14517)。配对与补线全程在图片坐标内完成。

### 判断同束、分叉和遮挡

运行 [夜希发束关系示例](examples/nyxie-tree.json) 后打开结果目录里的 `index.html`。点击“同一束”“父子分叉”或“前后遮挡”可逐项查看，选“全部主线”能查看整头的结构。页面中的原始五视图仍按相对路径读取，重绘图各自保存为独立 SVG。已有同名文件时请为新结果另选目录。

```powershell
python -X utf8 -B -m form3d --file form3d/examples/nyxie-tree.json
```

`hair_tree` 读取二维分区文件 `source` 和跨视角走向文件 `links`。原图集 `atlas` 用于输出左侧对照，`examples` 只选择展示哪些关系。判断依据来自原稿可见段和分区。推测出来的发根与发梢不参与配对。

- 同一色块中的平行走向如果持续共用一个没有内部分界的区域，可以共用主线。另有一些走向是在遮挡前后分段标注的，方向一致时可接成一束。
- 若轮廓线从色块内部起笔，或两条贴近的走向被一条持续的线隔开，则检查分叉。按可见发根、主线长度等信息选择主束，在上游插入共用节点并保持两条曲线的切线方向一致。一个子束只能有一个父束。上一轮较可信的跨视角匹配可以支持或否决关系。
- 原图中明确标注为前后遮挡的两束头发会保持独立。线稿证据不足时保留原走向。重绘沿用原稿矢量外轮廓和配饰，以合并的主线和分支控制内部发丝与明暗线，按可见范围裁去被挡住的部分。

`Nyxie-Tree.json` 按视角记录结果。`owner` 将走向编号映射到发束，`locks` 中的 `members`、`parent`、`children` 和 `family` 给出成员、父束、子束和最上层的主束。`d` 可以直接作为 SVG 路径。`join` 是共用节点，`divider_tip` 是观察到的分界位置。没有父束表示本图未识别到父束，不代表已经找到了真实发根。`relations` 记录入选依据，`unresolved` 记录被搁置的候选及原因。评分用于候选排序，不表示概率。各视角的条数不能相加当成真实发束总数。

线条连接判断参考了[苏黎世联邦理工的线稿拓扑研究](https://cgl.ethz.ch/publications/papers/paperNor13.php)和[结合局部与整体线索判断笔画连接的研究](https://research.nvidia.com/publication/2022-08_detecting-viewer-perceived-intended-vector-sketch-connectivity)。本项目按夜希五视图的颜色和线宽编写了二维判断规则。

### 只用主线与宽度重建边界

先运行上面的走向和发束关系示例，再运行[夜希双边界示例](examples/nyxie-boundaries.json)。示例在 `nyxie-vector/boundaries` 保存独立宽度表，在其 `drawings` 子目录输出五个纯头发 SVG、对比图、边界数据和离线对比页。已经有同名结果时，请换一个输出位置。

```powershell
python -X utf8 -B -m form3d --file form3d/examples/nyxie-boundaries.json
```

第一步 `hair_widths` 读取 `tree` 和 `links`，接入上一轮推测的遮挡段，按相邻同向主线的间距、分叉处的母束宽度、发型区域和原有走向名称估算左右半宽。明确的遮挡关系优先。在没有明确前后关系时，程序尝试调整叠放顺序，让更多短束能露出来。宽度来自推算，受原有主线和分组质量影响。

第二步 `hair_boundaries` 只需要 `source` 和 `out`。把 `Nyxie-Widths.json` 单独拿出来也能重画。每束的 `d` 是从根到梢的主线，`widths` 按弧长等距排列，默认有 11 组 `[左半宽, 右半宽]`，单位为原画幅像素。可以改某一侧，也可以用 `width_scale` 整束缩放。首尾两项都应为零。子束用 `parent` 和 `join` 指定分叉的母束和弧长比例。已有的 `crossings` 必须满足，其他部分按 `priority` 从小到大叠放。

重绘时对两侧半宽分别插值，沿主线法向偏移，在急弯的内侧限宽。拟合三次贝塞尔曲线后按约 1.6 像素步长采样检查同束边界自交，必要时在交点附近收窄重算。这个检查允许不同发束正常叠放。变宽偏移思路参见[贝塞尔笔画的变半径偏移研究](https://www.sciencedirect.com/science/article/pii/001044859390010L)。

`Nyxie-Boundaries.json` 里的 `guide`、`left`、`right` 都由发根指向发梢，左右以沿主线前进的方向为准。`d` 由左边界和逆向右边界闭合，`order` 从后到前，遮挡下的路径完整保留。打开 `drawings/index.html#B04` 可直接检查背面的左拱长束、两个分支和九条内部截线。

可选的 `references` 指向原稿 PNG 文件夹，只用于左侧对照。示例的 `portrait` 取 `nyxie`，在对比图中加上单独绘制的灰色脸、耳朵、月饰和衣领示意。关掉人物图层可以检查所有头发。以上步骤都使用二维坐标。
