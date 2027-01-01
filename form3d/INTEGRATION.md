# 从参考图到播放版的整体验证

日常建模请从[自动建模流程](WORKFLOW.md)开始。下文保留分步操作，用于单独调试、检查特定动作或比较候选版本。

同一个 `python -m form3d` 入口、同一份 `.f3d`。修改先存为提案，仍使用 `apply`、`restore` 和独立静态复审。工程有可用的头部或身体时先看[已有模型](BASES.md)。参数身体和参数脸用于确实需要新建的部分。

```powershell
& 'D:/Tools/Python310/python.exe' -X utf8 -B -m form3d --file form3d/examples/body-review.json
```

[完整示例](examples/body-review.json)在内存里创建参数身体、头部和一段外衣，调整腰宽后做动作检查、裁剪、减面、烘焙和播放器回读。示例是结构样件，未制作完整角色服装。另有[分缝与面部动画示例](examples/character.json)。可用 `schema` 查询参数。各环节共用[角色资料与版本](CHARACTER.md)。

## 先对准相机

每个视角把图和相机作为一个 `design.references` 条目保存。合图用 `crop:[x0,y0,x1,y1]` 选择原始像素，随后按相机的 `size` 缩放。排除区域 `ignore_px`、有效区域 `valid_px`、开口 `opening_px`、标记点都用缩放后的像素。原画有猫耳或发饰时，选纯发型图或明确排除这些区域。透视图只能用于观察。法线图须与该相机逐点对应。

`fit_reference` 将同一部位的多机位标记联合求解。矛盾的顶点不参与变形，全部冲突时返回 `reference_conflict`。整体平移、轮廓宽度、遮挡者和标记矛盾在 `agreement` 内分开。小步回退只根据参与拟合的机位选择步长，留出机位只用于最后检查。看到 `retain_base` 时保留当前版，查看 `regressions` 的具体机位和指标。候选仍可以查看，不会切换当前版本。

### 分缝发型

参考条目用 `role:"hair"` 和 `extract:"outline"`。侧面和背面可以用 `layer:"isolated"`。要检查脸侧留白的正面和斜面应带头模使用 `layer:"visible"`，需要精确限制脸颊时用 `opening_px`。以 `kind:"parted",id:"hair"` 为例，登记相机后提交以下请求。

```json
{"op":"fit_reference","base":1,"part":"hair","references":["front","side","back","top"],"limit_mm":6,"radius_mm":17}
```

从可见边界及笔画推断每个截面的位移和宽度变化，沿发束长度平滑，保留发根、既有接缝与人工编辑。调整结果写入原分缝配方的 `flow.measured`。在 `hair.candidate` 查看每个视角各束的根、最宽处、转折和尖端，以及前方遮挡部件和开口占用量。遮挡排序来自模型的深度投影，线稿本身无法确定被遮住的曲面。发束内部可搭接，头部和另行声明的眼睛等净空单独检查。没有改善时保留原网格。通用发型仍走[已有编辑流程](HAIR.md)。

用 `retrace` 的 `set.profiles` 调整成对的发束。例如 `{"profiles":{"frame":[[0.3,0,0,0,0],[0.68,6,4,2,-0.14],[1,1,0,2,0]]},"edge_shade":0.53}`。每排依次填写从发根到发尖的相对位置、向外、向后、向上的毫米数，以及半宽的相对变化量。左右镜像，根部保持不动。未指定发尖时，变化量到发尖回到零。`edge_shade` 单独控制边缘明暗。选版本时将头顶轮廓与两侧脸颊的遮挡分开比较，留意整体拟合改善时局部遮挡是否增加。

## 身体与表情

`body` 提供躯干、肩窝、裆部、膝肘支撑环、手腕和手。默认身形采用毫米值，`scale` 为整体系数。肩、腰、髋宽和臂长按未缩放模板填写。成套调整用 `anatomy` 指向身体 ID。通过 `character` 查看 `bones` 的对应关系。默认头部中心为 `[0,0,1470]`，颈口用两边同名的 `neck` 环声明接缝。独立头部在改变身体整体位置或比例时需同步调整。

新建 `head` 默认沿唇缘开口，口腔由内壁、牙列、舌面和下唇组成。以 `face` 为例，支持 `face.open`、`face.round`、`face.aa/ih/ou/ee/oh`、`face.smile`、`face.surprise`、`face.blink`、`face.blink.L/R`、`face.lookLeft/Right/Up/Down`。先查 `character.design.expressions`，导入模型按实际控制量工作。每个控制遵守已有的互斥关系及叠加上限。旧条带嘴保持原索引，重新编辑旧工程时不强制换成新拓扑。

```json
{"op":"character_review","rev":1,"stress":true,"uv":false,"expressions":false}
{"op":"character_review","rev":1,"runtime":{"clips":["explain",{"name":"turn","times":[0,1,2]}],"fps":24,"seek":true}}
```

第一条按可用骨骼和表情生成抬臂、弯肘、腕部、迈步、坐姿、转头、转腰、眨眼组合和元音等。未提供的控制在 `unavailable`，部分可测的组合带 `.partial`。保留手型、接缝、口腔和局部翻面检查。缺少指定的碰撞对时，未测部件列入 `coverage.untested_contacts`。

第二条用于**已通过独立静态复审**且确有相应片段的工程。使用 `local.json` 的 `modules` 及已有 Node、Three.js。重放时复用通用弹簧、布片或夜希专用驱动，检查三维变形和接触，分别给出内嵌轨道与实际驱动结果。支持夜希片段的 `face` 表情值。默认选起止、中间、通道极值及回退、跳转，指定 `times` 可重点复查异常区间。相机相关的顶点着色器、合成和屏幕特效没有计入几何距离。原有 `clips` 用来单查动画轨道和时序。质量报告不授予独立复审结论。

夜希已有的口播可在片段上提供 `face_track`，例如 `{"name":"thanks","face_track":"现有口播.face.json"}`。逐通道读取 `mouth` 和 `add` 并按帧率插值，在峰值处复核，返回口型形变和超过该片段范围的帧数。普通角色复用演播室的表情控制，名称不同的通道用 `face_map` 映射，缺少对应控制时列出缺口。下面展示已有 `greet` 动作和 `face` 头部的工程如何使用[口播示例](examples/speech.face.json)。

```json
{"op":"character_review","runtime":{
  "clips":[{"name":"greet","face_track":"form3d/examples/speech.face.json","face_map":{"vowel":"face.aa","blink":"face.blink"}}],
  "framing":{"close":{"camera":{"view":"front","size":[480,540],"center_mm":[0,0,1450],"width_mm":320},"parts":["face.mouth","leftEye","rightEye"],"margin_px":8}}
}}
```

`framing` 逐个检查部件或分区在固定正交镜头中的四边余量，负值表示越界。部件被遮挡时仍量几何范围。动作异常条目中的 `views` 则按诊断机位列出三角面中心的投影、最前面的部件和该点的可见性。该点被挡住时，还需从其他角度检查其余位置。音频同步和最终合成使用原演播室的成片审查。

口播比动作长时，默认 `tail:"report"` 仍报告越界帧。要在检查中延续口型，使用 `{"name":"thanks","face_track":"现有口播.face.json","tail":"hold"}`。身体停在末姿，表情时钟继续。对照 `outside_clip`、`held_frames` 和 `unplayed_frames`，并按原音频时长另查同步。这项设置不会改写原片段。

## 修整导入角色的动作形变

先查复现时间和部件，再用 `propose` 生成可单独复核的修正版本。播放版可以从指定片段采集表情组合，限制单个表情目标的顶点偏移。

```json
{"op":"propose","base":0,"edits":[{"op":"stabilize","part":"NX_Lids","clips":["turn","explain","one","yes","thanks"],"limit_mm":0.32}]}
```

若插值时仍有局部挤压，在通过独立静态复审的播放版工程中给 `character_review.runtime` 加上 `area_candidates:0.35`，重点采样前后相邻时间。该比例用于收集候选面，原来的异常判定不变。按部件把返回的面号交给该版本的下一次 `stabilize` 编辑，填写 `part`、`triangles` 和 `limit_mm`，省略 `clips`。面号只适用于相同拓扑。再次回放、跳转和回退，查看实际位移及是否仍有未修复的面。表情修正随模型写出，逐帧的额外修正需要支持 `form3dLiveFit` 的播放器。

对于普通导入底模，参考 [Sick 动作与表情示例](examples/sick-motion.json)。先映射实际可用表情，再检查关节。只有同时给定 `weight_limit` 和 `pose_limit_mm` 才调整已有骨骼的权重，分别限制权重变化和动作中的位移。坐姿裙摆等大位移区域仍需看修前修后画面。

## 穿衣、减面和材质

- `design.wardrobe` 引用身体和遮盖层。关系为 `sewn`、`fitted`、`layer`、`clear`。缝边用 `seams` 另作逐点检查。必须为不透明的贴身或叠穿层明确指定 `cut:true` 才能自动裁剪。用 `preserve` 列出额外保护区。检查多个方向的深度、局部朝向和衣缘留量，在静止、姿势、动作中取共同安全区，保留一圈过渡，再比较整装投影。发现洞会放弃自动裁剪。只修改导出副本。若衣物有驱动，用已复审的动作工程导出。
- `rig_export.budget` 为候选部件试算多个三角面档位。指定近景和半身 `cameras`，用 `triangles` 设整件预算，`error_mm` 限制几何偏差，`changed_px` 和 `depth_mm` 限制机位内的局部变动。按可见轮廓、分件边界、深度、法线与动作中的最坏变化选取组合。保留原始面角 UV、接缝、标记、受保护区、形变和权重过渡。达不到预算时返回 `quality_limit` 及实际面数。精确指定部件比例仍用 `lod`。
- `bake` 将基色、顶点色、程序褶影和透明度烘到现有 UV 或显式指定的新增 `atlas`。RGB 以 sRGB 保存，透明度线性，按 `padding` 向岛外扩色。原有法线、金属粗糙度、遮蔽和自发光通道保持独立，法线贴图配套切线。原 UV 越界、重叠处颜色相互冲突时停止烘焙，保留原绘制。原始演播室母版不允许隐式裁剪、重排或烘焙。
- `appearance:true` 使用 Three.js 独立读取通道和纹理采样，并用同一台 Form3D 相机比较导出副本与母版的正光、侧光、逆光。若要另一个渲染器真实成图，先导出 GLB，再在 `rig_check.appearance.blender_out` 提供现有输出目录。Blender 后台导入、按相同正交相机和方向渲染，保留 PNG 和按部件的差异。渲染器明暗不同不能直接判定贴图有误。描边沿用 Form3D 扩展，通用播放器可以略过。

```json
{"op":"rig_check","rev":1,"path":"actor.glb","appearance":{"blender_out":"artifacts/.temp/form3d","cameras":[{"view":"three","size":[360,420]}]}}
{"op":"character_profile","rev":1,"runs":2,"pose":"speak"}
```

`character_profile` 比较固定版本的分段耗时、进程峰值、重复执行后的几何和投影。Windows 内存按当前 Form3D 进程生命周期的工作集峰值计算，显存和外部播放器单独看。性能判断应同时看样本规模、最慢环节和几何变化。
