# 从线稿到发片与跨视角发束

以下操作均在 `character-3d` 根目录运行。需要创建工程、调整三维发束或查询会话命令时，见 [Form3D 操作说明](README.md)。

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

`hair_vectorize` 读取 HairLab 的 `hairlab.atlas.1` 图集和各视角线稿，生成 `form3d.hair-drawing.1` 文件。识别参数按夜希约 1254 像素见方的彩色线稿设置。黑色笔画决定可见边界，浅底色和箭头颜色辅助判别分区。箭头挡住笔画时，只在端点方向和颜色位置相符的地方尝试补线，结果记在 `repairs`。各视角独立计算，坐标以图像左上角为原点，向右和向下为正。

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
