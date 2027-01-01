# 结构建模

同一份 `.f3d` 保存几何、装配、参考线、发型和布料配方、动作与部件取舍。工作台、命令行和 MCP 共用版本号。长度用毫米，时间用秒，角度用度，Z 向上，正面朝负 Y，索引从 0 开始。

## 第一次使用

在工作台打开工程，进入「结构」。选择部件后，直接在模型上点选或取消控制点。调整参数后先看预览，满意再保存版本。「版本」可以查看旧造型并恢复。恢复会产生新修订，历史记录仍在。没有捏脸滑杆的普通网格也能打开。

在 character-3d 根目录运行[通用头部与发型示例](examples/modeling.json)。文件名可自定，新建时不要使用已有工程名。这个示例只有头部，自动复核可能提示缺少全身动作的骨骼。查看 `model_audit` 可单独确认本次的结构约束。

```powershell
& D:/Tools/Python310/python.exe -B -X utf8 -m form3d --db Example.f3d --file form3d/examples/modeling.json
'{"op":"model_view","mode":"material","views":["front","three","side","back","top"],"out":"views.png"}' | & D:/Tools/Python310/python.exe -B -X utf8 -m form3d --db Example.f3d
```

普通 `build` 会依次处理来源、原有编辑、`modeling` 数组、装配推断和检查。可在已有工程上继续建模。完全由程序生成时，用 `sources: []`，第一步选 `head`、`pattern`、`groom` 或 `panels`。需要骨架时沿用带骨架的来源。数组内可用 `{"kind":"edit","edits":[...]}` 和 `{"kind":"design","patch":{...}}` 混合已有几何命令和角色资料。

## 预览、候选与取回

先用 `model_state` 读当前 `head`。下面假设当前是 2。每次 `model_edit` 里的步骤共用一份临时场景，任一步失败都不会写出部分修改。传 `preview:true` 只查看，不传则保存候选，传 `activate:true` 才直接启用。普通 `build` 会推进当前版本，已有工程的早期步骤和后续检查仍按原流程分别记录。

```json
{
  "op":"model_edit","if_rev":2,"preview":true,
  "steps":[
    {"kind":"groom","id":"cut","patches":{"sector02":{"twist_deg":12,"fines":2}}},
    {"kind":"diagnose","part":"cut.sector02.0","limit":3}
  ],
  "image":{"mode":"geometry","views":["front","three","top"],"size":384}
}
```

用 `apply` 启用同基线候选，`merge` 合并同基线且依赖互不冲突的两个候选，`restore` 取回历史版本。接手项目时可按 `section`、`id` 查询 `guards`、`choices`、`traces`、`links`、`recipes` 和 `motion`。用 `model_audit` 检查当前约束，也可用 `rev` 与 `against` 对照另一版的标准。

| 步骤 | 用法 |
| --- | --- |
| `guard` | 为部件或顶点组命名约束。可保护投影、最大位移、边长变化比例、顺序特征线的最大转角，或指定通道。接触间隙用 `against` 与 `min_gap_mm`、`max_gap_mm`，方向选 `outside`、`inside`、`nearest`。 |
| `remember` | 指定 `part`、`id`、`channels` 和 `status`。采用 `accepted` 会保护选中通道。试验 `trial` 只记录。否决 `rejected` 的来源不能通过 `inherit` 取回。可在 `note` 写理由。 |
| `inherit` | 按 `id` 取回。可选通道为 `shape`、`normal`、`uv`、`material`、`rig`、`expression` 或单独的 `whole`。跨拓扑迁移时显式传 `remap:true` 和 `max_distance_mm`。 |
| `release` | 用 `section` 和 `id` 明确解除记录。恢复旧版本也会检查当前仍生效的保护。 |

已有部件默认以操作前的版本为准。需要认可本次结果时，`guard` 用 `baseline:"result"`，`remember` 用 `rev:"result"`。新部件默认使用结果版。冲突会指出规则、部件及相关顶点或通道。修改已认可的内容时，可在同一个步骤数组里解除旧规则、修改并重新确认。

## 原画和曲面

`trace` 将一个部件的有序顶点和多个机位关联。可用 `pick` 替代顶点数组，提供固定相机、`points_px` 和 `mode`。线用 `line`，圈选用 `area`。用 `registered` 读取已登记参考图，或给出完整的 `camera`。精确线用 `points_px`，方向提示用 `delta_px`。像素原点在左上角。标为 `shade`、`decoration`、`occlusion`、`area` 的内容只展示。自动寻边优先使用外轮廓和部件交界，明确的凹槽可指定 `groove`。

```json
[
  {"kind":"trace","id":"edge","part":"panel","vertices":[0,1,2],
   "views":{
     "front":{"camera":{"size":[512,512],"center_mm":[0,0,0],"width_mm":160,"view":"front"},
              "role":"direction","delta_px":[0,0],"priority":2},
     "side":{"camera":{"size":[512,512],"center_mm":[0,0,0],"width_mm":160,"view":"side"},
             "role":"direction","delta_px":[4,0],"priority":1}
   }},
  {"kind":"fit_trace","part":"panel","traces":["edge"],"preserve_view":"front","radius_mm":24,"limit_mm":2}
]
```

`fit_trace` 优先满足高优先级约束，同级按权重求解。默认在矛盾超过 `tolerance_mm` 时停止。指定 `allow_conflicts:true` 可查看折中结果及残差。`holdout` 只参与检查。图像变化后需重新登记。轮廓移动导致可见顶点变化时，检查 `visible`、`self_occluded` 和 `occluders`。

`deform` 的 `handles` 可以用 `vertex`、`vertices` 或 `at_mm` 定位，再给出 `delta_mm` 或 `to_mm`。用 `pins`、`vertices`、沿表面的 `radius_mm` 限制区域。`features` 约束有序特征线，`smooth` 控制光顺，`rigidity` 保留局部结构，`fairing` 和 `detail` 控制原有曲率。`scales` 可传 `[{"passes":2,"gain":1},{"passes":8,"gain":0.6}]`，保留细纹并减弱更大尺度的起伏。结合原有 `section_fit` 或[曲面雕刻图层](RELIEF.md)调整截面。

## 发型、头部和光影

- `head` 在原生头部上生成连续面部曲面、联动眼睑和双眼皮。通过 `anatomy` 调整头部、眼睛与口腔。已有头部用 `face`，可改额头、眉弓、眼眶、颧骨、脸颊、下颌、下巴、鼻和唇。每项可传前凸毫米数或分侧的前后、左右、上下位移。截面用 `sections:[{z_mm,rays:[[角度,半径],...]}]`，0° 朝前，90° 朝右。混合身体的大网格请指定头部 `center_mm`、`size_mm` 和选区。独立眼周部件用 `follow` 列表联动。
- `groom` 使用 `scalp` 与 `layout` 自动分配发根、底发和外层发束。也可给出 `parting_mm` 及自定义 `groups`，每组可用绝对 `paths_mm`，或发根与相对 `flow_mm`。`layer` 由内到外排列，`obstacles` 指定避让物。发束可调截面偏心、扁边和局部脊线，`ridges` 的 `gain` 为负时形成沟槽。按 `flow → panel → branch → fine → finish` 切换。每次保存可单独查看、恢复。用 `patches` 修改组，用 `lock`、`unlock` 保护或释放指定组。

  换了头部后用 `rebuild:true` 重新规划未锁定的自动发流并重算避让，保留按组指定的调整。自动发束若在急弯处自交，会尝试局部收窄再检查。`tapered` 列出发生调整的发束和最窄处相对原截面的比例，完整比例保存在该束的 `section_scale`。发流间距按引导线和截面估算，紧密交叉处仍要检查实际网格。
- `bundle` 读取从发根到发梢的三维细线，使用 `distance_mm` 聚类。直接传 `paths_mm` 或读取含同名字段的 JSON、NPZ。随后用同一个 `id` 执行 `groom`。`panels` 可把工作台的 `axes_rev` 或完整 `document` 变成正式部件。需要共享发面、底层和发面间相交检查时用带 `layout` 的中轴草稿。
- `shade` 以 `reference.image` 和 `crop` 采样亮、中、暗色。`flow` 沿 UV 做发流和高光，`zones` 可按顶点或参考线调整阴影、局部描边、艺术法线。`material` 使用原有贴图、材质效果与描边字段。`diagnose` 返回几何折角、艺术法线偏差、侧光影响、顶点色和 UV 异常位置。再用 `model_view` 的 `geometry`、`normals`、`checker`、`material` 同机位对照。

### 从多个视角重建发束

已有网格用 `hair_fit`。把原始描线和旧网格配对，预览整头变化，再决定是否采用。保留同一条发束的多角度描线时，也可以让 `groom` 直接生成一个新的实体。分层造型在 `groom.layout` 中指定 `layers` 和 `layer_gap_mm`。新建自动发型默认两层，可用一到四层。`count` 是每层主束数，分缝短束和细发另计。下层支撑上层，发根沿分缝展开，各层发梢错开。返回的 `layers` 按组给出层号，`tapered` 标出为处理自交而收窄的部位。单束检查不保证所有相邻发面都彼此分离。

以下是 `form3d_model_edit` 的步骤。先导入重建目录中的同版网格，导入方式见下文。原清单的 `frozen` 若已指向原始描线目录，可省略 `drawings`。

```json
{"kind":"hair_fit","id":"style","source":"E:/Models/reconstruction",
 "drawings":"E:/Models/vector","rounds":2,"spacing_mm":19,
 "passes":6,"radius_mm":46,"limit_mm":18,"max_stretch":0.34,
 "rebuild":true,"details":true}
```

原始描线目录需要一份 `*-Boundaries.json`。有 `*-Links.json` 和 `*-Tree.json` 时会读取高可信跨视图关系和合并后的发束编号。普通工程可直接使用下列格式。坐标均按发根到发梢排列。每个机位依次给出水平角或视图、画面中心像素和每毫米像素数。标记用二维描线编号，前后两束须在同一机位。

```json
{"kind":"hair_fit","id":"style","parts":["lock"],
 "center_mm":[0,0,0],"cameras":{"a":[0,256,256,2],"b":[90,256,256,2]},
 "curves":{"a1":{"view":"a","points_px":[[230,140],[213,201],[221,267]]},
           "b1":{"view":"b","points_px":[[241,140],[248,201],[243,267]]}},
 "tracks":[["a1","b1"]],"rounds":0,"passes":0}
```

提供 `mapping` 作为旧对应，`fixed` 固定已知关系，`tracks` 表达跨机位的同一束。每次配对同时考虑完整发流、前后层次、可见性和同一机位的其他发束。可用 `match_mm` 限制候选曲线偏差。对弯曲较大的普通网格，可把 `parts` 写成 `{"lock":{"vertices":[1,4,8,12]}}` 指明有序中线，或用 `axis` 给根到梢的方向。未指定时按主轴划分截面并保留对应顶点。

`rounds` 控制整头联合拟合轮数，`spacing_mm` 控制位移随空间位置变化的平滑范围。`layers` 可按部件指定相对头部中心向外的位移目标，例如 `{"outer":1.5}`。用 `passes` 控制原标记的局部修正轮数。从第三轮开始同时拟合前后两层，并重新检查已确认的位置。`rebuild:true` 对仍有疑问的发束重新计算三维中线，沿新中线搬移截面，固定发根。完整重建若不可行，会缩小位移并重测。候选须改善中线投影，符合位移和边长限制，不翻面、不与其他部件相交，也不能破坏已确认的遮挡。结果见 `rebuild.outcomes` 和 `rebuild.parts`。

若只想生成独立的发束候选，使用 `{"kind":"groom","id":"trial","groups":[{"id":"piece","reconstruct":{"fit":"style","part":"lock"},"width_mm":12,"thickness_mm":3}]}`。也可在 `reconstruct` 内直接传 `center_mm`、`cameras` 和单束的 `curves`。至少需要两个能区分纵深的视角。重建沿描线顺序对齐采样点，再联合求解三维曲线。用 `smoothing` 调整平滑程度。`projected_px` 给出放置后的中线回投误差，不代表截面、轮廓和遮挡都正确。新部件不会自动替换旧部件。

用 `before`、`assigned`、`flow`、`after` 分别查看原始、配对后、整体调整后和最终的遮挡结果。`original_mapping_after` 在最终网格上沿用输入时的旧对应。两者都要看。`uncertain_hits` 列出符合原位遮挡但配对仍待复查的标记。`failed_marks` 为未通过的标记。两列均从 0 编号。`details:true` 返回逐点的命中对象、候选和偏差。缺少第二个可行候选或对应优劣接近时，系统会保留复查提示。

只看对应时用 `rounds:0`、`passes:0`、`rebuild:false`。只读试算可调用 `form3d_model_inspect`，设置 `operation:"hair_reconstruction_review"` 并在 `query` 里传入 `source` 和 `flow` 对象。保存候选后，配对和描线随 `recipes` 下的 `hair_fit.style` 保存。再次传相同 `id` 即可复用，指定 `match:true` 可重新匹配。`form3d_model_audit` 会按当前几何重测并在 `hair_fit` 中列出结果。总约束通过仍可能有待复查的配对。

## 网格精修与模型融合

`regions` 根据沟槽估算分区，返回原面区间、接缝和分界强度。确认后用相同参数或逐面 `labels` 执行 `separate`，用 `select` 选择区域号或 `"all"`。实体拆分需要闭合、无自交的网格和 TetGen。外表面按原三角面回传，内部补壁。无法明确归属的跨面区或接缝须先重新指定。

`remesh` 支持局部一致细分、交换内部对角线 `flip_edges`、`target_faces` 减面或直接给出替代网格。按原三角面迁移 UV、面角、权重、形态键和参考线。带原文件点序的部件先用 `detach` 转成独立网格，该版本失去按原点序写回的能力，原版仍可取回。`cage` 只给 `target_faces` 可查看控制网格，加控制柄后将低模位移和转动传回高模。

`fuse` 指定目标 `part`、来源 `donor`、`channels` 和 `max_distance_mm`。可读其他工程的 `project`、历史 `rev` 或当前场景。用至少三对不共线的 `pairs` 进行配准，每对顺序是来源、目标，均可使用顶点号或三维坐标。可用 `vertices`、`pins`、`feather_mm` 和 `strength` 混合局部曲面，保留既有五官。迁移绑定用 `bone_map`，迁移表情用 `expression_prefix`。UV 和材质按整件迁移。

## 服装、装配与动画

`pattern` 可输入二维 `flat_mm`、`triangles` 和命名 `edges`，或按宽、高、下摆、行列数生成。用 `gather` 收口，`wrap_deg` 围合，`folds` 的正负折角指定峰谷，`flip` 翻转面向。平面原点在上边中点，围合时在轴心。用 `drape` 缝合并求静态垂坠。

```json
[
  {"kind":"pattern","part":"wrap","width_mm":120,"height_mm":80,"hem_mm":200,
   "cols":18,"rows":10,"wrap_deg":360},
  {"kind":"drape","id":"hem","steps":24,"max_seam_mm":0.1,
   "panels":[{"part":"wrap","pins":"top","target_faces":168,"stretch":0.96,"bend":0.4,
              "density":180,"thickness_mm":0.8,"friction":0.35,"bounce":0.05}],
   "seams":[{"a":["wrap","left"],"b":["wrap","right"]}]}
]
```

两边按给定顺序配对，数量需相同。方向相反用 `reverse:true`。`supports` 可依次指定身体、裙撑和内层服装，支撑面法线应朝外。面密度单位为克每平方米。`ease` 控制余量，`drag` 控制阻尼，`follow` 控制跟随量。`self_collision` 使用粒子间距，逐面检查使用 Studio 精确模式。`seam_error_mm` 测量最终网格，`particle_seam_mm` 测量模拟网格。支撑物或挂点移动会重算关联布料，可用 `auto:false` 关闭。

`attach` 通过 `part` 和 `parent` 建立有向依赖，支持固定、贴合、缝合、滑动、悬挂、嵌入和弹性连接。可用 `vertices` 限定从动区域，`parent_vertices` 明确一一对应的点。`bind` 将 `parts` 或整组 `groom` 绑定到现有骨架。`rule` 可给骨骼名或原有权重转移规则。

`ik` 读取 `source` 动作，`joints` 给出每根骨骼三轴角度上下限，`targets` 指定末端骨、有效时段和目标。标记 `support:true` 可约束支撑脚，结合 `root`、`masses`、`balance` 和连续性权重求解骨盆与躯干。重心按指定骨骼权重估算。`tolerance_mm` 可拒绝残差过大的动作。

`corrective` 保存由骨骼角度驱动的局部修正，`animate` 在任意源动作上重用。输入 `cloth` 配方编号、`hair` 发型配置和 `corrections` 修正编号，结果写成新动作和姿势形态键，保留源动作。建议先按原关键帧试算，按需要设 `fps` 加密。形态键开销随采样帧数和参与顶点数增加。重复烘焙同一动作会被拒绝。

`playback` 将 `contacts` 与 `ground` 写入 GLB 场景，沿用 [Studio 接触层](studio/motion/README.md) 和[物理缓存](PLAYBACK-FIT.md)。`backend` 默认 `auto`，可指定 `cpu` 或 `gpu`。交互预览、精算和烘焙各自保留原有检查。正式播放和带动作文件导出仍遵循工程静态复核流程。

## 导入工程的局部修订

轮廓拾取给 `trace.pick` 加 `snap_px`，在线模式下可在指定像素半径内寻找可见顶点，最大 48 像素。对已有雕刻图层的源件做结构变形时，位移写入独立图层，沿用原遮罩、保护区及镜像关系。查看候选时把联动件也包含在可编辑范围内。

导入网格常在贴图接缝处复制顶点。给 `regions` 和 `separate` 传相同的 `regions:{"weld":true}`，只在分析时把位置完全相同的点看作一个点。面朝向相反时可加 `flip:true`。区域 0 代表尚未归类的面。默认 `mode:"solid"` 要求每个面都有归属。开放表面选 `mode:"surface"`，按原面拆出所选区，保留接缝、贴图坐标和法线，不补内壁。未归类的面永远留在原件。需要 `detach` 的网格请先在预览中确认可以放弃按原点序写回。

已有服装可直接作为 `drape.panels` 的输入。每件用 `pins:{"axis":"z","min_mm":800}` 固定高度达到 800 毫米的点，也可给 `max_mm`。用 `weld_mm` 在模拟网格上连接断点，原件保留点序和贴图接缝。以下参数放在 `drape` 步骤上。

| 参数 | 作用 |
| --- | --- |
| `preserve_view:"front"` | 只允许沿正面视线移动 |
| `couple_mm`、`relax_mm` | 控制层间位移联动距离和成品网格的平滑范围 |
| `prevent_new:[["outer","lining"]]` | 逐面对照输入与结果，只拒绝指定部件对中新出现的相交 |
| `max_surface_strain:0.12` | 限制成品每条边的长短变化在 12% 以内。必要时缩小位移，返回 `displacement_scale` |

自动发型可用 `groom.layout` 的 `sweep_deg`、`curl_mm`、`split_rate` 调整走向、发尾卷曲和分叉比例。组内 `section.curvature_mm` 给出截面弯曲半径。动作中 `animate.hair` 的每项可用 `swing_deg` 限制相对发流的摆角，`follow` 控制跟随量。

五视图重建目录应含同版的 `*-3D.json` 和静态 GLB。用 `form3d_model_inspect` 只读复核旧工程时传入以下参数。省略 `fit` 只检查原件。

```json
{"operation":"hair_reconstruction_review",
 "query":{"source":"E:/Models/reconstruction","fit":{"passes":2,"limit_mm":10,"radius_mm":43,"max_stretch":0.34}}}
```

要保留修改，可在 `model_build` 的 `job.sources` 里添加 `{"kind":"hair_reconstruction","path":"E:/Models/reconstruction"}`，再用 `model_edit` 执行 `{"kind":"crossings","source":"E:/Models/reconstruction","passes":2}`。先传 `preview:true` 和 `image` 看图，确认后保存候选。普通网格可直接传 `parts`、`cameras`、`center_mm`、`marks`。相机值依次为水平角或视图、中心像素横纵坐标、每毫米像素数。每条标记用 `view`、`over`、`under`、`at` 指定机位、前后部件和原图像素。

`crossings` 设 `passes:0` 只测量。`matched_at_mark` 要求原标记处两件相叠、目标前件可见且邻域前后顺序正确。`pair.matched` 仅衡量邻域顺序。`beyond_limit` 列出从输入网格移动到原标记射线所需的最小投影距离已经超限的部件。距离在限额内仍可能受其他遮挡、相交或先前确认的标记限制。加 `details:true` 可查逐点结果。

## MCP

```powershell
& D:/Tools/Python310/python.exe -B -X utf8 -m form3d designer-mcp --library E:/Form3D
```

可把 `--library` 换成 `--db 文件名.f3d` 绑定单工程。项目库模式除能力查询外，给工具传工程名 `project`，不含扩展名。已启动的客户端重连后刷新工具列表。外部 Agent 通过相同的工程接口工作。

| 工具 | 结果 |
| --- | --- |
| `form3d_model_schema` | 可用步骤、嵌套字段、单位、示例、检查命令 |
| `form3d_model_build` | `job` 使用常规 build 请求，继续已有工程需 `if_rev` |
| `form3d_model_edit` | `if_rev`、`steps`、可选的 `preview`、`activate`、`image`、`editable` 和 `protect` |
| `form3d_model_state` | 工程版本、约束、取舍、标记、依赖和配方 |
| `form3d_model_view` | 版本、机位、部件、姿势或动作时刻。省略 `out` 直接返回 PNG |
| `form3d_model_audit` | 约束、超限位置、参考误差和遮挡 |
| `form3d_model_inspect` | 只读。用 `operation` 指定检查项，`query` 传入查询条件 |
| `form3d_model_report` | 保存 `structure_audit`、`face_review`、`hair_reconstruction_review` 或 `rig_check` 的输出。结构检查可用 `enqueue:true` 登记任务 |
| `form3d_model_merge` | 合并同基线的两个候选 |
| `form3d_model_apply` | 检查基线后启用候选 |
| `form3d_model_export` | GLB 导出与回读。省略 `out` 时只在内存中检查 |

原来的 `form3d_history`、`form3d_restore`、复核与 VRM 导出工具继续可用。失败时读取 `structuredContent.code`、`step` 和 `conflicts`，先检查最新基线，再决定是否调整输入。
