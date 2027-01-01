# Form3D 角色建模与播放检查

继续使用 `python -m form3d`、同一份 `.f3d` 和原来的 `Session`。已有模型从[底模选用和回写](BASES.md)或[夜希分层检查](NYXIE.md)开始。需要自己建的部分可以和已有身体、服装及绑定一起放进 `create.sources`。从 Studio 登记的播放文件原样回写时有专门的拓扑限制，见文末。

## 直接运行

在 character-3d 根目录运行[角色示例](examples/character.json)。它创建参数脸和颈口，复用[夜希分缝配方](examples/nyxie-parting.json)，加衣领、滚边和挂饰。然后修改眼角，检查睁眼、半闭眼、闭眼、张嘴和转头，最后只减外套的面，并在内存中构造和回读 GLB。这个示例用来演示控制关系，没有使用夜希正式角色的脸、表演或验收结果。

```powershell
$py = 'D:/Tools/Python310/python.exe'
& $py -X utf8 -B -m form3d --file form3d/examples/character.json
```

需要继续编辑时，在同一条命令中加 `--db` 和**新工程**路径。示例用第 0 版创建母版，修改保存在第 1 版提案里，尚未应用。要保留同一会话可以使用 `--serve`，每行一个 JSON 请求。下列操作可以在该工程中单独调用。距离和位置都以毫米计，正面朝负 Y，Z 向上，像素原点在左上角。相对路径按启动目录解析。

```json
{"op":"character","rev":1,"part":"hair.cascade.L","triangle":641}
{"op":"render","rev":1,"pose":"half","mode":"material","camera":{"view":"three","size":[600,700]},"out":"half.png"}
{"op":"character_review","rev":1,"poses":["turn","closed"],"expressions":false,"uv":false}
{"op":"rig_export","rev":1,"cameras":["leftEyeFront",{"view":"three","size":[480,540]}]}
```

## 角色资料跟着工程走

`create.design` 记录角色资料。后续使用 `propose` 的 `design` 修改，可以与几何编辑同时提交。每次只替换指定名称的完整条目，传入 `null` 移除该条目，其他条目继承原版本。通过 `diff`、`merge`、`apply` 和 `restore` 比较、合并、启用或恢复。改了三角面编号时，引用旧编号的分区、接缝、标记和形变必须重新指定。换一份材质不会自动使旧面号重新有效。

| 资料 | 设置与用途 |
| --- | --- |
| `roles` | 名称指向 `parts`。每项是部件名或 `{"part":"coat","faces":[[12,40]]}`。区间包含 12，不含 40。支持 `region`、`side`、`parent`、`source`、`use`、`driver`。左右与参数来源冲突时会报错。未映射和来源不足的项可在 `character` 查看。 |
| `protect`、`hidden`、`mirror_uv` | 放在对应的角色分组内。分别用于自动拟合与减面保护、检查本应被遮住的区域是否露出、标注有意复用的 UV。隐藏声明不会删除母版网格。手动改动仍可用 `static_review.protect` 复核。 |
| `references`、`structure` | 给每张原画或线稿设定机位和区域。`structure` 条目通过 `registered` 引用同一机位，形体检查沿用 `structure_audit`。 |
| `contacts`、`seams` | 指定两个部件或分区的接触关系。接缝可用两部件间的 `pairs`，也可用 `rings` 选取顺序一致、点数相同的截面，创建时展开保存。 |
| `materials` | 按部件指定 `base`、`normal`、`orm`、`emissive` 的 PNG 或 JPEG 路径。支持线性 `color` 四分量、金属度、粗糙度、双面、`OPAQUE/MASK/BLEND` 和 `cutoff`。描边用 `outline.width_mm` 和 `outline.color`。 |
| `bones`、`targets`、`expressions` | 保留原骨名，语义名指向已有骨骼。目标以 `part` 和 `deltas` 指定顶点编号及位移。参数脸、导入底模会登记已有的控制。`bind` 将一个表情映射到多个目标，`excludes` 声明互斥控制。 |
| `poses`、`motions`、`drivers` | 姿势用 `rotate` 的 XYZ 角度、`translate` 的毫米位移和 `expressions` 的强度。动作 `keys` 按秒关联姿势。驱动组使用演播室已有的 `springs`、`fabrics` 和 `colliders`，这里沿用播放端米制、Y 向上。一个受驱动骨骼只能有一个运动来源。 |

## 参考图与局部拟合

机位要同时写明 `view`、`center_mm`、`width_mm` 和 `size`。原画可以只供观察，透视图使用 `projection:"perspective"` 和 `usage:"display"`。正交测量用 `usage:"fit"`，至少有一个角度可以留作 `holdout`。只有参与拟合的图会改变形状。原图可通过 `reference_read` 研究颜色或线稿，确认范围后在 `references` 中填写 `image` 与 `extract`，也可以直接使用单通道 `mask` 或 `polygon`。用 `valid_px` 和 `ignore_px` 排除耳饰、猫耳、文字及裁切边缘。`source` 记录图的来历或版本。文件大小或修改时间变化后，需要重新登记对应条目。

下面两条请求先把示例的一个点登记为正交标记，再单独生成提案。像素坐标只演示语法，实际制作时要用本人原画量得的点。

```json
{"op":"propose","base":1,"design":{"references":{"chin":{"role":"face","usage":"fit","layer":"isolated","camera":{"view":"front","size":[400,400],"center_mm":[0,0,1470],"width_mm":300},"landmarks":{"mid":{"part":"face","vertex":960,"pixel":[200,330]}}}}}}
{"op":"fit_reference","base":2,"part":"face","references":["chin"],"limit_mm":1.2,"radius_mm":18}
```

`static_review` 和 `character_review` 返回每侧偏差、误差所在像素、最前面的部件、标记偏移与遮挡。正数表示轮廓向外。用 `layer` 区分 `visible`、`isolated`、`opening`、`iris`、`sclera` 和 `lashes`。眼部报告含眼角、弧线、厚度和虹膜比例。几何眼睛可计算虹膜自身的可见比例。指定 `motifs` 的 `box`、RGB `color` 和 `tolerance` 可对照徽章、发夹、眼部亮点的面积、方向、位置、颜色和对比度。

`fit_reference` 默认只拟合标记。明确加入 `contour:true` 才会使用遮罩边缘。可靠的相机坐标法线图可放在 `normals`，用 RGB 表示相机向右、向上及朝观察者的分量，透明区不参与。打开 `normals:true` 后，保护轮廓、颈口、已标记接缝和参数眼口的贴合区。结果同时提供修改前与提案的各机位测量，保留未拟合版本。若主视角变好而留出角度变差，先查相机、遮挡和图稿间的冲突。

## 灯笼袖与褶边

运行 `python -B -X utf8 -m form3d --file form3d/examples/puff-sleeve.json`。这个[独立袖子样件](examples/puff-sleeve.json)把手臂、薄纱、披肩、肩下褶边和腕口分开。查看透明叠色用 `mode:"material"`，检查实体轮廓用 `clay`。双面衣片的前后表面都会影响最终透光，`opacity` 是单个表面的不透明度，取值大于 0 且不超过 1。

- 闭合 `wrap` 的 `puff` 控制袖身。沿衣片从下往上，`peak` 指定最蓬处的位置，`bulge_mm` 指定向外增加的最大距离。用 `count`、`pinch`、`twist_deg` 和 `phase_deg` 分别控制褶数、收紧程度、沿袖转向和起始相位。保留两端的缝合位置，纵向至少 12 段，每道褶横向至少 12 段。
- 多排 `sewing` 褶边用 `lift_mm` 控制主褶，`gather_mm` 增加靠近缝线的细抽褶，`scallop_mm` 控制自由边的高低错落。整圈和 `interval` 指定的局部都能用。可把裙边的参数用到肩下和裙侧，根据缝线长度调整褶数。两层布要分别检查间隙。
- `fold_shade` 从 0 到 1 调整褶谷和根部的深浅，默认关闭。褶影和透光会跟随褶线变化，导出 GLB 时保存为顶点色和材质透明度。用 `reshape` 修改参数时，`puff` 按完整对象替换。修改颜色和透光不会消除真实的几何穿插。

## 可继续修改的结构

* `head` 用 `jaw`、`chin_mm`、`nose_mm`、`lip_mm`、`sockets_mm` 和 `neck_mm` 控制头型。眼睛分为眼白、虹膜、瞳孔、高光、睫毛和眉毛。用 `anatomy` 编辑尺寸或眼角，保留原先的局部修形。新头型沿唇线开口，内壁、下唇、上下牙列和舌面随口型变形，旧工程沿用旧拓扑。支持单侧眨眼、视线、微笑、惊讶与五元音。详见[整体验证](INTEGRATION.md)。
* `body` 从躯干连续生成肩窝、髋口、四肢和脚，默认连接双手。使用 `anatomy` 修改肩宽、腰宽、髋宽或臂长，腕部与对应的骨骼随之更新。
* `limb` 用 `joints_mm` 和双轴 `radii_mm` 安排截面。`hand` 用 `wrist_mm`、`side`、五指长度、掌宽、指蹼和拇指对掌角来建。手的 `side` 取 1 或 -1。`articulate:true` 或父骨名可生成腕骨与指骨，自动提供 `open`、`fist`、`point`、`pinch` 姿势。
* `bind` 可以是骨名、允许的 `bones` 列表配置，或从 `from` 表面按三角形插值。可以同时限制 `faces`、`axis`、`side` 和 `max_mm`。放样用 `ends` 使上下端的权重精确落到指定骨骼。衣片和滚边会随母片重新贴合。
* [原有发型配方](HAIR.md)继续用 `kind:"hair"`。`locks` 的相邻裁片使用同一条边，支持加厚后的两面共边。`parted` 直接使用分缝和发束走向。`flow.joins` 声明两侧边编号 0 或 8，`split` 到 `free` 平滑分开。光照法线在共边处共享，末端独立。
* `sewing` 既能走 `line`，也能用 `edge` 配合 `interval` 指定一段裁边。`layer:"inner"` 选择双层裁片内侧。`detail:"ruffle"` 的 `phase_deg`、`turn_deg`、`lift_mm` 和 `count` 控制相位、翻折、幅度与褶数。多排卷边可用 `rows` 和 `curl_deg`，沿用 `reshape` 修改。

下例改动一束后发的半宽，发根仍跟随分缝。多视角引导可以给同一个 `at` 写多个带 `registered` 与 `pixel` 的锚点。位置沿发束从 0 到 1 递增。编辑会更新共边邻束，保留不相关的手动修形。

```json
{"op":"propose","base":1,"edits":[{"op":"retrace","part":"hair.cascade.L","set":{"anchors":[{"at":0.3,"half_mm":16.1}]},"limit_mm":1}]}
```

## 检查、导出与回查

[动作和图集检查](MOTION.md)说明如何按指定时段核对脚底、比较接缝两侧的位移与旋转变化、在实际分辨率下查跨部件 UV 冲突。减面结果按部件返回 `target`、`after` 和 `reached`。有保护点时可能达不到目标。蒙皮权重按骨骼编号对齐，超出简化器属性通道的影响点会被锁定。

`character_review` 同时检查静止、选定姿势和表情。用 `baseline` 对比同拓扑修订，用 `views` 检查本应隐藏的表面。接触模式 `clear` 要求留空，`fit` 量贴合距离，`allow` 保留设计接触，`internal` 检查交点是否外露。隐藏采样只代表已检查视角。`coverage` 说明范围，未登记的部件对没有接受碰撞检测。`measured` 表示产生了测量，`review` 需要看图，`fail` 表示存在确定的异常。刻意闭眼也可能使眼白三角面显著缩小。

`render`、`compare` 和 `static_review` 可使用 `clay`、`wireframe`、`projection`、`checker`、`material` 等模式。棋盘格的灰色表示无 UV，红色表示越界。`material_reel` 在固定机位下移动光源。姿势用 `render.pose`，动作采样用 `clip` 和 `seconds`。独立静态复审后，`character_review.clips` 可按动作名或 `{"name":"greet","times":[0,0.6,0.94]}` 检查指定帧并报告首次和最严重的问题。内嵌轨道采样不含演播室实时物理。

`rig_export` 在内存里导出并回读。指定 `out` 才写新的 GLB 和工程发布记录。含动画的实际导出须沿用工程已有的静态复审流程。贴图使用原始 UV，`atlas` 只给无 UV 的部件展开。`lod` 按部件设 `ratio` 和 `error_mm`，保护局部分区、接缝、形变顶点及关节过渡。减面时默认检查正面、斜面、侧面、背面和留出的机位。`cameras` 可以指定相机对象或已登记的名称。回读逐关键帧核对蒙皮位置和表情，再看 `verification.projections` 中的轮廓、遮挡及接缝。两边都没有看到目标时，最大误差为空。`verified` 指数据回读一致，视觉和独立复审的结论另外保存。

```json
{"op":"rig_check","path":"actor.glb","rev":1,"cameras":["leftEyeFront",{"view":"side"}]}
{"op":"character","path":"actor.glb","rev":1,"part":"hair.cascade.L","triangle":641}
```

导出三角形可查回分区、源顶点、关节和附近的发束控制点。减面后重新连接的三角形可能没有唯一原面，此时返回 `triangle:null`。登记 `studio_publish` 时传入 `project` 与 `rev` 即可核对导出记录。外部母版也可单独登记。演播室在播放期间合并同材质、同绑定且无需独立控制的发束，`sourceTriangle` 可将合并后的面号还原成上述查询参数。

通用演播室支持 `--expressions` 传入 JSON 权重，`--hide` 传入逗号分隔的整件道具或特效分组，`--no-outlines` 关闭描边。通用播放器可读取标准几何、材质、蒙皮、形变和动作。描边、分组开关和实时动力学由 Form3D 演播室解释。夜希专用口播、视线、耳朵和布料保持原有控制。

从 `kind:"studio"` 创建的工程保留原播放场景，只按原始映射回写选中部件的几何、法线和必要的切线，未选择的网格、动画和贴图随原文件保留。此模式不能混入拓扑变更、重排 UV 或替换角色控制器。Blender 母版继续使用 `capture`、`writeback`，输出为新的可关闭形态键。
