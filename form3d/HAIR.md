# Form3D 发型模块

已有可见细发用 [hair_strand_review](HAIR-LINES.md#细发投影与遮挡) 量局部覆盖、漏缝和发饰遮挡。主线、实体发束和细发分别检查。

要按高清线稿做一束连体多叉发、让发饰贴合发面，或把整头候选与重建前的造型同步对照，见[连体发束与整头重建](HAIR-REBUILD.md)。可直接运行 [C04 六分叉样例](examples/hair/nyxie-web.json)。

若要让发束和参数脸、服装、表情共用一份工程，见[角色示例](examples/character.json)和[原画锚点与分缝共边](CHARACTER.md)。`hair`、`locks` 与 `parted` 都是 Form3D 的建模来源。

发型、头部和身体共用一个 `.f3d` 工程和一条版本历史。导向线、配方、截面、网格和绑定采样随工程保存。读取旧版发型只需指定一次来源，后续修改、应用、比较和恢复都使用 Form3D 的版本号。

## 不用 Blender 也能指明要改哪一束

打开 Form3D 导出的 HTML，直接拖动旋转，滚轮缩放，右键平移。点 A 再点头发，选中准备修改的位置。按住 Shift 点另一束，标出需要参照的 B。空心圆表示原来的选点被前层挡住。选点落在三角面内部，换角度仍然跟着原来的表面。

- **看完整的一绺**。“同组”可以把主束和几片弯尖一起标色。组内仍是独立网格，试调只移动 A。用“三视对照”核对正面、侧面、背面。参考画上只给事先标过的区域着色，换组后会撤掉对应的标色。模型行用真实网格的可见边界画线，隐藏附件。同一束被后发遮住时，背面可能只剩一点颜色。
- **查接缝**。点“查露缝”，再点红色。黄圈记录选中的头部位置，旁边列出该视角下附近可见的发束，点编号可以选到边缘。换角度再点一次会显示与前一点的三维直线距离，并替换标记。要留两份记录，换点前先保存一次。红色也包含正常露出的脸，不能据此自动封口。
- **量形状**。打开“布线”和“看截面”，沿上下方向移动切面。图中青色为 A，紫色为 B，灰色为当前显示范围内其他发束的交线。橙线量两条边界最近的位置。若一束包含多个尖，最近处可能落在另一个尖，需对照切面位置和主视窗。
- **试调或只留意见**。“试调弧度”里按“拖动选点”，小幅拖动后用“对比原形”查看差异。原生发束可以调宽厚，带发流的网格可以保持正面投影只改前后位置。正面坐标固定时，前后遮挡仍可能改变。只想指出关系时，选“顺着邻束走”“保留空隙”等即可。关系文字不会自动触发修改。

每次保存一处意见。把下载的 JSON 交给修改者，或者用“载入意见”恢复视角、标记、显示模式、切面和试调量。单页可离线打开，需要支持 WebGL 2 和 DecompressionStream 的浏览器。页面不直接写入工程。

### 导出和读回

在 character-3d 目录运行下面的示例。它在新工程中创建一组带分叉的原生发束。输出需用尚未占用的文件名。Three.js 路径可以在本机 local.json 的 `three` 中指定，也可以在导出请求中传入 `three.cjs` 的路径。

```powershell
python -B -X utf8 -m form3d --db lock-demo.f3d --file form3d/examples/hair-workbench.json
```

现有工程直接发 `hair_workbench`，无需再执行创建。见[夜希 V213 的检查设置](examples/nyxie-lock-review.json)。该示例使用 V213 的部件名和本地参考图，不能直接把线稿图集的 B09 编号当作 Blender 的 B09。正侧面涂色是对一整绺的示意，背面没有明确依据时不画。 `references` 按 front、side、back 分别给出 image 和可选的 outline。轮廓用原图像素坐标的 SVG 路径，原图保持不变。三视图用于并排核对，未做自动配准。

导入 Blender 时，在 `capture.parts` 中给目标对象指定 `{"object":"发束 · B09","edges":true,"flow":"lock_s"}`。edges 保存求值后网格的原边，不显示三角化时添加的对角线。flow 指向从根部 0 到梢部 1 的点域浮点属性。两项均可省略。没有原边时注明三角网格，没有发流的普通网格仍可标记和测量。用 `only` 限定展示范围，把头部放进 `head`，把耳朵和发饰归入 `accessories` 或直接排除，其余对象作为可选发束。几何节点求值后的局部修改只用于独立工程，能否还原到原始控制器要另行核对。

在原工程内提交下列请求。第一条读回定位和试调，不创建版本。第二条比较同一基线下的两份露肤点记录。第三条在确认试调后创建候选版本，当前版本保持不动。确认候选正确后再用 `apply` 并带上原来的 `if_rev`。复现原意见可在导出请求中传 `feedback` 和原始 `rev`。

```json
{"op":"hair_feedback","feedback":"修改意见.json"}
```
```json
{"op":"hair_feedback","feedback":"侧面.json","against":"斜后方.json"}
```
```json
{"op":"hair_feedback","feedback":"修改意见.json","propose":true,"limit_mm":5}
```

选点用工程、版本、部件、三角面及其三个顶点、面内权重和原坐标校验。旧意见能在原版本查询，不能直接套用到已推进的当前版本。修改量按发流位置平滑衰减，发根固定。建提案前检查位移、面塌陷和翻转，原生发束还会复核配方约束。保存时若停在双束截面，读回会同时返回该层的测量结果。有试调时可比较前后间距。

### 分清侧面重叠和实际接触

```json
{"op":"hair_contact","parts":["hair.B09","hair.B02"],"z_mm":[1510,1550,1600]}
```

高度为工程坐标中的毫米，按递增顺序输入。每一层返回切线段数。两束都切到时，另给出最近点对、边界距离与正侧面投影重叠宽度。只相切于孤立顶点时忽略该点。V213 在 1510 毫米处的 B09 与 B02 侧面重叠约 11.56 毫米，截面边界仍相隔约 4.78 毫米。判断能否从这里看见头部，还要核对同层其他发束和整头视角。

| 状态 | 解释 |
| --- | --- |
| `apart` | 两组闭合边界分离 |
| `touch_or_cross` | 边界接触或相交，仍需检查穿插和曲面过渡 |
| `nested` | 至少有一段闭合轮廓落在另一组内部 |
| `open` | 存在未闭合或分支交线，无法按封闭体判断内外 |
| `miss` | 该高度至少有一束没有有效截线 |

## 从独立配方检查发束

在仓库根目录运行 `python -B -X utf8 -m form3d --file form3d/examples/hairmesh.json`。这个[分叉样件](examples/hairmesh.json)通过本机 Blender 的 HairMesh 扩展转网格。只有 `hair_build`、`hair_preview` 和 `hair_blender_audit` 指定 `mode:"hairmesh"` 后会启用插件。未安装时会说明原因，无需为普通发型安装。已试用 Blender 5.2.6 和 HairMesh 1.2.0。

要验证从零开始的效果，在发型来源上指定 `independent:true`。它只接受 `recipe`，会拒绝历史工程、旧绑定、外部 Blender 集合、旧导向线和 `head_from`。头部尺寸和眼部标记可以直接写进配方的 `head`。该标记只约束本次发型导入，无法证明配方作者此前参考过哪些素材。已有头发要继续返修时，沿用原有导入方式。

先用 `only` 选主束检查发根和大轮廓，再加入鬓发、后颈和碎发。每束的截面、宽度、厚度和扭转来自 Form3D。插件用八条控制曲线生成曲面，共用尖端锚点。它不会看图设计发型，也不会自动把相邻发束缝成一个发旋。修改主束后可以重新生成。

```json
{"op":"hair_preview","mode":"hairmesh","compare":true,"views":["front","side","back"],
 "references":{"front":{"image":"front.png","origin":"original"},
               "side":{"image":"side.png","origin":"generated"}},
 "out":"hair-review.png"}
```

对照时插件只转换一次，同一批网格先渲染上色版，再只换发束材质渲染灰模。返回 `comparison`、`previews` 和 `clay_previews`。原画和生成参考分开标注，缺图的位置留空，图片保持宽高比，仅用于查看。形状冲突以原始设定和三视图为准。在灰模里就能看到的露缝、截断、挡眼，优先检查导向线、截面和前后顺序。只在上色后出现的亮带再检查材质。仅要看灰模时单独使用 `clay:true`。

`hair_build` 输出的 Blender 文件保留插件编辑场景和转换前的 `Form3D.hairmesh` 文本。成品场景从插件网格复制几何，按发束投影补上 Flow UV 和沿程属性。编辑场景与成品是独立快照。检查实际插件网格使用同模式的 `hair_blender_audit`，包括头模接触、退化三角形与发梢交叉。未关联头模时 `head_tested` 为假，无法由此判定头皮间隙。

如果灰模能看清束与束之间的起伏，但上色后高光连成一整圈，可在 `recipe.finish` 中调整 `glint_follow`。默认 0 保留原效果，越接近 1，高光越贴合每束外凸的表面，转到侧面逐渐减弱。短发可以从 `{"glint_follow":0.88,"glint_breakup":0.049,"highlight_gain":0.89,"glint_width":0.073}` 开始。灰模中已经存在的缝隙或交叉仍要调整发束。

## 一次调用

从 `character-3d` 根目录运行[完整示例](examples/hair.json)。在空工程中它会生成四束头发，扭转左侧主束，联动子束，应用提案并检查结果。

```powershell
python -B -X utf8 -m form3d --db hairstyle.f3d --file form3d/examples/hair.json
```

要同时输出 Blender 文件，在任务数组末尾追加 `{"op":"hair_build","mode":"solid","out":"hairstyle.blend"}`。如果有角色其他部件，把它们和发型一起放进 `create.sources`。已有角色可用 `hair_add` 生成提案。下例假定工程当前是第 0 版且没有同名发束。

```json
{"op":"hair_add","base":0,"source":{"recipe":"form3d/examples/hair/fork.json"}}
```

用 `hair_edit` 调整局部形状，用 `hair_recipe` 修改配方或增减发束。`change` 接受 JSON 文件或对象。对象递归合并，数组整体替换，`null` 移除一项覆盖。关闭自动发束用 `enabled:false`。以下请求以全新工程为例。在已有工程中，`rev` 取提案实际返回的编号，`if_rev` 取预期的当前版本。

```json
[
  {"op":"create","sources":[{"kind":"hair","recipe":"form3d/examples/hair/fork.json"}]},
  {"op":"hair_recipe","base":0,"change":{"locks":{"curl.L":{"width_scale":1.06}}}},
  {"op":"hair_check","rev":1},
  {"op":"apply","rev":1,"if_rev":0}
]
```

检查结果看 `passed` 和 `issues`。用 `history`、`diff` 和 `restore` 查看、比较和恢复整个角色。`hair_export` 可另存可交换的 JSON 配方，正常编辑不需要导出再导入。全部操作见[命令表](README.md)，`{"op":"schema"}` 列出字段，`{"op":"hair","action":"schema"}` 给出配方参数和默认值。

## 读取旧项目

把目标修订作为 `create.sources` 的来源，或用作 `hair_add.source`。省略 `revision` 读取最后一版。旧提案用 `plan` 加上当时的 `revision`。已有 JSON 可直接用 `path` 导入。旧版绑定文件旁的 `source.npz` 在导入时读取一次。

```json
{"op":"create","sources":[{"kind":"hair","project":"hair-studio","design":"midnight","revision":3}]}
```

原始 HairLab 历史只读，`{"op":"hair","action":"history","project":"hair-studio","design":"midnight"}` 可查看旧版本。导入一个修订不会批量改写或搬迁旧历史。带头模或 Blender 绑定的项目在重建外部场景时仍需要源 `.blend`。

## 头模与绑定

模型以 −Y 为正面、Z 轴向上，单位为毫米。`hair_analyze_head` 可单独测量头部。在 `kind:"hair"` 中同时指定 `recipe`、`blend`、头部网格 `head` 和可选的 `eye`、`context` 即可边建模边测量。用 `head_from` 可复用含眼部标记的头部数据。

已有曲线和网格可在 `sources` 中指定 `blend`、`object` 和 `lock`，或用 `npz` 和 `lock` 读取采样。仅创建绑定发型的空工程可直接用 `hair_bind`。例如以下两步绑定 B03 并为采样区间生成平滑提案。

```json
[
  {"op":"hair_bind","npz":"paths.npz","lock":"B03"},
  {"op":"hair_solve","base":0,"lock":"B03","knots":[79,99]}
]
```

每份绑定针对一个对象或一个子组，行选择采用从 0 起的半开区间。CURVES 和 CURVE 需要各条路径的点数一致，至少 6 点。CURVE 使用控制点。夜希 Fiber 系列的配套抽样走向、控制线和方向属性会按对应关系同步。网格需要 `guide` 指定单条导向线，并用 `group` 或 `radius` 指定作用范围。顶点和形态键按原始导向线的位移变形，保留原有拓扑。原网格需要已有可用的导向线，这一步不会自动从融合网格反推出全部发束。

也可以用 `npz` 文件和 `lock` 键名 导入形状为 [条数,采样点数,3] 的毫米坐标，导入时仅保存选定数据。绑定支持 `offset`、`tip_offset_mm`、`width_scale`，以及设置 `taper_at` 和 `taper_ratio` 控制末端收拢。绑定工程的 `hair_build` 会重开来源并另存完整新文件，可能与原工程大小接近。只检查改动时直接用 `hair_blender_audit`，查看 `binding.guide_error_mm` 和 `binding.evaluated`。未测试头部三角面时，`audit.head_tested` 为 false。

## 怎样描述造型

参考 [短发配方](examples/hair/bob.json)、[局部修改](examples/hair/eye-clearance.json) 和 [镜像分叉](examples/hair/fork.json)。

| 范围 | 参数与作用 |
|---|---|
| 整体 | `recipe.style` 支持 bob、layered_bob、long、wave、ponytail、twins、braid、bun、custom。后四种束发造型使用简化路径，可在生成后继续编辑。custom 仅使用明确给出的发束。 |
| 刘海 | `bangs` 可选 sweep、parted、straight、airy、none，`fringe_count` 指定束数，`part` 调节分缝，`bang_offset_mm` 调整末端高度，正值上移。 |
| 长度和层次 | `length_offset_mm` 以模型下巴为基准，正值向下。分层、贴脸和发尾错位还会产生局部偏移。`layers` 和 `count` 决定主束数量，`nape` 控制后颈内层。 |
| 体积和卷曲 | `crown_volume_mm`、`side_volume_mm`、`curl_radius_mm`、`curl_angle_deg`。正角内扣，负角外翻。主束以圆弧为起始造型，再叠加横向弯曲和间距修正。 |
| 细节 | `wisps` 控制碎发数量，`accents` 控制每组的分支数，`ahoge` 开关头顶翘发。`seed` 固定随机差异，`symmetry` 影响成对束的随机差异。严格对称请使用 mirror。 |
| 输出 | `stations` 为沿发束采样点数，`sides` 为实体环分段数，`strokes` 为表面细线数，`strands` 为纤维模式每束根数。`color` 和 `highlight` 使用 0～1 线性 RGB。 |

`locks` 以名称为索引。A01 等为刘海，B1.01 等为分层主束，N01 为后颈内层，W01 为碎发，F01 为翘发，.d1 等为自动子束。Agent 应先读取当前 ID，改变配方的束数后重新检查引用。

每束选择一种来源。以下数据用毫米和角度，表格第一列为比例时必须从 0 严格递增到 1。

| 来源 | 输入 |
|---|---|
| 明确空间路径 | `points` 为若干 [x,y,z]，按路径长度插值。 |
| 正面与深度 | `front` 为 [t,x,z]，`depth` 为 [t,y]，共享从发根到发尾的参数 t。 |
| 贴头区域 | `surface` 为 [t,方位角,极角,外抬毫米]。方位 0 朝前，90 朝 +X，极角 0 在顶部。 |
| 分叉 | `parent` 指定父束，`at` 为父束弧长比例，`root_across` 为横向位置，0 在中心，±1 在两侧。偏移从零平缓展开。 |
| 镜像 | `mirror` 指向另一束，绕头部中心的 X 平面镜像，交换左右半宽并反转扭转角。 |

截面 `profile` 每行是 [弧长比例,左半宽,右半宽,全厚度,扭转角]。尖端默认合并成单个顶点。`tip:"flat"` 需要末端宽厚都大于零。用 `axis` 指定发根宽度方向，后续采用平行移动标架。可单独覆盖 `width_scale`、`thickness_scale`、`roll_deg`、`tip_offset_mm`。`offset` 每行是 [t,dx,dy,dz]，`bend` 每行是 [t,局部横移,局部法向位移]。使用 `fit:true` 时会根据头皮采样和 `clearance_mm` 尝试外推。

`project` 在指定视图固定中心线。front 为 [s,x,z]，side 为 [s,y,z]，top 为 [s,x,y]。两张图共用的坐标必须一致，冲突会报告具体轴和差值。图像需先换算到同一套正交毫米坐标。单张图片不能唯一确定隐藏深度。

## 建模时约束厚度和分叉

[共边与连体分叉](HAIR-REBUILD.md)适合需要接上内外两层的实体。这里的 `kind:"hair"` 用独立截面建模，可以给某一段指定最低厚度。下面这条规则用于 [fork 示例](examples/hair/fork.json)的 `rules` 数组。

```json
{"kind":"thickness","lock":"curl.L","range":[0.27,0.72],"mm":8,"adjust":true,"limit_mm":4}
```

`adjust:true` 让生成器在贴头和生长子束前调整截面全厚度。例中最多增加 4 毫米，在指定区段以外平滑衰减。完成造型后，沿每排厚度方向量出真实多边形截面的跨度，再检查有无不足。省略 `adjust` 时只校验。需要单点发尖时把范围结束位置设在 1 之前。散发丝绑定没有这种实体截面。

给 `locks["tip.L"]` 加 `"follow_range":[0.15,0.56]`，子束先沿母束指定的位置走，到自身参数的 15% 才开始偏离，56% 后完全采用独立偏移。起止处的过渡权重一阶和二阶导数都为零。若投影或后续造型拉开了跟随段，生成会报告冲突。用 `hair_fork` 从现有束拆出独立尖端时，也可在 `forks` 中对应的分支写入这一参数，控制母束让出的宽度、子束的偏移和扭转。独立尖端还会按实际网格调节间距，导出后保存为采样截面。

## 约束、检查和局部求解

```json
{
  "rules": [
    {"kind":"cover","lock":"A06","other":"A07","view":"front","range":[0.55,0.9],"mm":1,"adjust":true,"preserve":"front","limit_mm":6},
    {"kind":"clearance","lock":"A06","mm":2,"adjust":true},
    {"kind":"eye","lock":"A04","eye":"参考 · 80 · Iris","mm":1,"adjust":true}
  ],
  "limits":{"max_peak_deg":20,"min_scalp_mm":0,"eyes_clear":true}
}
```

这些是可选的设计条件。规则默认只检查，`adjust:true` 才会移动指定束，关联子束随父束重新计算。cover 只在选定视角的截面投影框相交时比较前后间隔，没有重合区域会报告未覆盖。gap 对两束的采样截面使用外接球估计间距。eye 使用标记眼部的投影椭圆。clearance 使用头皮采样。可设置 `range` 限定评估区段、`limit_mm` 限制位移。约束形成环或不可同时满足时，请检查具体 ID 和冲突，避免自动放宽受保护的条件。

`hair_check` 检查中心线、截面、眼部采样、规则和全局 limits。峰值折角指相邻采样段的转向角，跨不同采样密度时不可直接比较。`min_scalp_mm` 是径向估值。`hair_blender_audit` 另用 Blender 三角面测试头模接触、退化和发束间交叠。交叠包括刻意叠放的发根和分层，不会一律拒绝。实体完全包围、细丝、未指定的配件和运动中的碰撞不在该检查范围内。`hair_fit_head` 对发生接触的主束逐步提升间距并复查，超过移动预算时返回剩余冲突。发片和实体建议用各自的输出模式检查。

局部平滑使用共享深度位移，按原始弧长最小化二阶差分。区段前后各两点固定。默认固定正面投影和区段内各条路径的平均长度。报告另列单条长度变化上限。用 `"range":[0.68,0.98]` 跨采样密度选择范围，或 `"knots":[79,99]` 精确指定原有采样点。后者含两端，编号从 0 开始。可用 `"preserve":"side"` 或 `top` 固定其他平面，`"allow_shorten":true` 放开平均长度约束。正交坐标保持不变仍可能发生可见遮挡变化。

## 夜希的分层短发

[夜希配方](examples/hair/nyxie.json) 使用 `layered_bob`。它读取头部中心、半径、下巴和眼部位置。三次样条描述主发束，卷尾按入口切线接圆弧，宽度、厚度、扭转和收尖比例沿弧长变化。原始工程只链接头脸、猫耳和月亮发夹三个集合。建模尺寸以毫米计。可以从另一个项目目录重建同一设计。

| 造型 | 参数和检查 |
|---|---|
| 交叉刘海 | `recipe.layered.cross_mm` 是每侧向另一边跨过分线的距离，`sweep_mm` 平移交叉中心，`opening_mm` 控制眉上开口。主刘海启用 `keep_front`，避让前额时只动深度。 |
| 贴脸卷发 | `cheek_tiers` 控制两侧各有几层，`cheek_step_mm` 决定每层高差，`cheek_reach_mm` 是卷尖到头部中线的目标距离，`cheek_turn_deg` 决定卷曲角度。`profile_clearance_mm` 调整鬓发在眼角的退让，`jaw_depth_mm` 控制发尾向脸颊回卷的深度。 |
| 后发和碎发 | `back_pairs`、`back_cross_mm` 控制背面交叠。顶层的 `recipe.nape` 指定后颈内层数量，`layered.nape_raise_mm` 控制内层上提。外卷的伸展和回勾由 `loop_reach_mm`、`loop_turn_deg` 控制。分支的 `root_inset` 取 0 到 1，越大越靠近主束中心。 |
| 呆毛与配色 | `tuft_height_mm`、`tuft_span_mm`、`tuft_width_mm` 和 `tuft_direction` 控制呆毛。`recipe.finish` 的 `tip` 和 `fringe` 分开染色，染色与高光高度使用相对头部中心的 Z 除以头部半高。`portrait` 开启白光人像预览。 |
| 配饰 | `recipe.mounts` 以独立配饰集合为键。先按 `x_mm`、`z_mm` 和 `tilt_deg` 移动和倾斜，再沿正面视线测量各部件下方的头发表面，按 `gap_mm` 统一移动实例。深度估计使用每个网格的采样分位数，需从斜侧检查小挂件。 |

## 从直发裁片到交叉造型

[夜希日光版配方](examples/hair/nyxie-daylight.json) 在 `recipe.dress` 中指定裁片和交叉。

每条 `crossings` 指定外侧的 `over`，再用 `under` 指定另一束，或者用 `under_group` 指定整层。下面让右侧刘海在最后 31% 压过左侧刘海，同时让后发细束露在外层之上。

```json
[
  {"over":"A.R","under":"A.L","view":"front","start":0.69,"gap_mm":0.9},
  {"over":"D.L1","under_group":"veil","view":"back","start":0.53,"gap_mm":0.36}
]
```

工具按依赖顺序计算遮挡。在 `over` 的指定区间内找投影范围重叠的截面段，沿视线平滑调整深度，并在恢复段长后复测。`front` 朝 −Y 为外侧，`back` 朝 +Y 为外侧。`measured_mm` 是重叠截面包围盒之间的保守间距，容差 0.005 mm。未投影重叠会得到 `null`，间隙不足、未重叠和循环依赖都会阻止应用。该判断不覆盖其它发束。`audit.tail_pair_count` 另统计两束各自末段 30% 的网格面相交对数，包含刻意叠放的分支。

内层卷尖太密时，先调 `curl_fork_spacing_mm` 错开分支高度，再用 `curl_fork_scale` 调整露在外面的分叉粗细。`temple_turn_mm` 指定鬓角向脸颊回拢的距离，`guide_smooth_mm` 控制引导线平滑距离，`tier_spacing_mm` 控制内外层距离。`finish.sun`、`rim` 和 `translucence` 分别调整受光面的暖光、轮廓反光和发梢透亮感。

## 从原画识别走向和局部遮挡

先选定本次允许用的底图。用户只要生图工具标走向时，从带箭头的生成线稿读图。`hair_atlas` 整理已有标注，执行这一步不会生成三维模型，也不会替你识别图中每一束。

在 `guide` 顶层可给 `"matches":{"H22":"B04"}`，表示斜后方 H22 与背面 B04 是同一束。两者必须是已登记的不同视角编号，全部别名直接指向主编号。HTML 点开这束可跳到另一视角。`visible_runs` 是可见段数，`root_not_seen` 列出没标出起根的编号。按可见方向拆开 `visible` 数组，隐藏段不要接成一条实线。交点看不清时保留 `over:null`。

进入三维时，`hair_recipe` 读取图集里与本批路线有关的同束关系，另一侧的虚拟镜像仍可在 `change.atlas.matches` 中声明。主编号和别名不能各生成一件，配方和图集矛盾时会报错。新编译的背面、侧后单束保留可见根段。只有起点确实是根才标 `root:true`，裁去起点的片段从露出处接回头顶。`hair_check` 用 `full:true` 看 `matches` 与 `direction_checks`。其中 `run_count` 记录分段，方向采样不会跨越断口。旧的已编译配方保留旧起形方式，需要重新读图集才会取得这些标注。

`hair_trace` 接受单张 `image`、引导参数 `guide` 和新的 `out` JSON 路径。`hair_atlas` 使用线稿目录、五视图标注和新 JSON 路径。两者都会输出同名的 HTML。用 `hair_recipe` 的 `flow` 读取识别结果，单视图可以同时传 `flank`。五视图的 `change` 需要包含 `atlas` 对应表。

```json
{"op":"hair_recipe","base":6,"flow":"Nyxie-Atlas.json","change":"form3d/examples/hair/nyxie-atlas-weave.json"}
```

打开分析结果 JSON 旁边的同名 HTML 就能在原画上看箭头。点一组编号看转向，点交点看两条边，取消显示走向可直接查看原图。移动原画后需要维持相对路径。原画上的分发点和头顶最高处是两个位置。

- `part_px` 标分发点，`bounds_px` 限制找线范围，`section` 和 `extra_sections` 指定横向扫描线的左端、纵坐标和右端。坐标从图像左上角起算。扫描线只给出找线的范围。工具在亮度低谷寻找起点，沿局部方向向两端追踪。虚线表示图像证据不足的段。`sweep_px` 记录可见路径首尾和显著横向转弯。只追踪向发梢逐渐下降的可见段，回钩和隐藏的发根仍靠造型推断。
- `selection` 用覆盖率、纵向跨度和末端高度筛选主要边线，合并重复线。有多个交点支持时会保留一部分可见度偏低的局部边线。发顶到下缘的距离为 `H = hem_y - crown_y`。末端高度 `(y - crown_y) / H` 达到 `liner_start` 的组归入内层，这是两层短发的造型假设。需要人工指定时可用 `bundles` 替换 `selection`，按边线编号指定 `kind`、`level`、`members` 或 `width`。
- `crossings` 另外记录交点两侧的连续度和局部方向吻合度。两种判断一致且证据足够时才写入 `over`、`under`。两边都连续、弱线条或相互矛盾时保留 `unresolved`。只把双方都入选且有顺序的交点放入三维约束。此顺序只在交点附近生效。

背面用 `u = (x - center_x) / H`、`v = (y - crown_y) / H`。默认横向中心取分发点。设头模发型高度为 L，背面主束的横向坐标为 `part - L*u`，高度为 `top - L*v`，深度由头部椭圆截面、分层间距及交点附近的抬升共同决定。边线作为整组的走向参考，宽度由相邻线距估算。小束跟随主束弯曲，到后段才分离。`flank` 可选，用于有同方向斜后方参考的耳后区域。此处按相对背面 42° 放置，`F.` 来自图中可见侧，`M.` 镜像到另一侧。两个视角独立选区，避免同一发束生成两遍。它们不用于三角测量。旧配方中独立的 D、W 发束和对应的裁剪、交叉规则由本例的变更文件停用。

`layer_checks` 对造型后的实体截面投射正交射线，同时核对所有发束和仅保留主束时最靠外的一组。遮挡对象缺失或被其它组挡住时不能应用。此项只验证指定交点。用 `hair_check` 的 `lock:"G.S07"` 或 `hair_check` 的 `full:true` 获取 `direction_checks`，其中 `reversed_or_flat` 统计原画中横向移动超过发高 2.8% 的采样段里，投影反向或变直的数量。这只衡量引导线传递到模型的情况。要判断读图是否正确仍需核对原画，查看发尾相交可用 `hair_blender_audit`。Blender 实体上的 `hair_bundle` 和 `hair_primary` 可对应到识别结果。

### 纠正接错的发束

第 5 版用[背面引导参数](examples/hair/nyxie-back-lines.json)和[斜后方引导参数](examples/hair/nyxie-flank-lines.json)复现标注。这里的引导点是原画坐标。截图有缩放或留白时先对齐原画。旧的第 4 版和两个初次识别结果仍然可用。

在引导文件里设置 `lineart: true`，HTML 允许在原图和从原图提取的线稿之间切换。`ribbons` 的键对应初次找线的候选编号，改动扫描线后要检查编号是否还对应同一条线。每个条目的 `via_px` 从靠近发根的一端按顺序指向发梢，`width_px` 给出搜寻两侧边线的大致宽度。可设置 `taper_start` 控制何时开始收尖。`kind` 明确选择这个发组所属的层，`parent` 可把背面局部分叉附着到一束已选的主发上。用“修正处”检查浅色区域，打开“旧路径”核对错接处和新路径的差别。

工具沿引导线的法向寻找成对的边缘，并在连续截面之间约束中心位置和宽度变化。浅色纸面上的深发还检查两条边之间的背景空隙。只有双侧均有图像证据的截面参与估宽，中断部分沿同一束插值。`tracks[id].ribbon` 记录两侧边界、引导点和原始路径。`paired_fraction` 是双边有证据的采样比例，不能当作准确率。交叉时 `contacts` 记录边界接触位置和支持方向，只有至少两个有效判断且方向一致才采用。模型里的 `widths` 保存相对发高的逐段宽度。侧面分叉沿父束的深度移动，斜后方仍使用镜像假设。未加引导的区域继续使用原有单线方法。

### 从五视图线稿调整三维发束

夜希第 6 版的输入是 [线稿标注](examples/hair/nyxie-atlas.json) 和 [三维发束对应表](examples/hair/nyxie-atlas-weave.json)。`hair_atlas` 生成的 `Nyxie-Atlas.json` 记录各视图的可见段。不同角度可能画到同一束头发，`routes` 指定哪些段属于同一束，`runs` 可用编号或 `[编号, 起始行, 结束行]`。发根被挡住时沿头模弧面接到发顶。两侧外卷用正背轮廓确定宽高，用侧面走向控制前后弯曲。`mirror` 用于缺少对应线稿的另一侧。

要调整交叉关系，先检查 `crossings` 中由上到下排列的两个编号，再沿发束长度修改 `relief` 的毫米偏移。`taper` 控制从何处开始收尖，`hook` 用半径和转角控制回卷。检查遮挡时同时看背面、两侧斜后方和俯视。

### 成对调整后脑弧线

夜希第 7 版使用[左右成对的后发配方](examples/hair/nyxie-paired-back.json)。用 `hair_recipe` 指定 `base`、`flow` 和 `change`。`zone: pair` 用 `id` 和 `opposite` 关联左右两束。每对只需修改一次 `arch`，工具按头顶分缝镜像整条弧线。相同发束在斜后图中另有编号时，在 `matches` 登记对应关系。比如耳后的 H22 对应背面 B04，检查 H06 的遮挡时仍从斜后方观察。

`root`、`turn`、`end` 分别是发根、最宽处、发尾沿发型高度向下的位置。`span`、`inset` 是最宽处和发尾离中线的距离。五个量都以发型高度为单位。`pitch` 控制起弧的斜度，`sweep` 控制收尾的斜度，`relief` 仍用毫米控制前后层次。用 `hair_check` 的 `full:true` 读 `pair_checks`，查看造型后左右中心线的镜像偏差、是否越过中线、前四分之一的展开距离和发尾回收距离。截面是否相交另看 `hair_blender_audit`。

已编译的成对发束可在 `hair_recipe` 的 `change.recipe.dress.flow.bands` 中修改任一侧的 `arch`。例如 `{"B04":{"arch":{"span":0.33}}}` 会同步 B05 和两侧用于方向检查的中心线。两边同时指定互相矛盾的主弧时不保存。局部浮起量、厚度和梢端微调仍可逐侧处理。若只要一对独立主束或要复查已有实体，见[从分缝起弧与整束遮挡](HAIR-REBUILD.md#从分缝起弧与整束遮挡)。

## Blender 输出和人工微调

`hair_preview` 输出预览图，`hair_build` 输出 Blender 文件。`hair_probe` 用 `pixel` 在指定视角定位发束，`hair_sheet` 用 `lock` 查看导向线和截面，`hair_inspect` 可传 `full:true` 查看设计。输出路径请使用新文件名。

`mode` 可选 solid、cards、fibers、hybrid。混合模式为实体加细线。实体和发片带 Flow UV。各束共用 0～1 的流向空间，适合程序化材质，不是互不重叠的烘焙图集。`"only":["A06","A06.1"]` 只生成指定束。`"turntable":12` 输出 12 张环绕静帧，多视图文件名按顺序和角度自动区分。

在 Blender 打开生成的配方工程，文本编辑器打开并运行仓库的 `form3d/hair/blender_panel.py`。在三维视图侧栏 Form3D 中读取发束、单独显示，调整宽厚与发尾，或选中导向线进入编辑模式。返回物体模式后使用“转为独立路径”，该束原来的生成关系将被当前路径替代。局部修改会重建受影响的部件。直接手工改最终网格不会更新设计参数。

面板编辑的是 Blender 内嵌的 `Form3D Hair.json`。将修改后的工程另存为新文件，用 `{"op":"hair_recipe","base":1,"blend":"edited.blend"}` 读回修改，并检查、应用返回的提案。`base` 应与生成该文件的工程版本一致。已有曲线或网格绑定请通过 Form3D 命令修改。

## 检查头顶和发束交界

先用灰模和截面检查相邻发束的高度与走向。把局部截面放回整头的弧面上看，保留分缝、主束体积和发梢分流。几何连续但换光时仍有亮暗断层，再查法线和材质。

直接生成的三角网格可能没有可编辑的导向线和截面。只清理发缘时，按[生成模型精修](../references/generated-models.md#毛刺锯齿和轮廓修复)处理。
