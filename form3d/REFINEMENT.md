# 服装、五金与五官返修

## 直接编辑原始 Blender 网格

`form3d_model_refine` 每次从指定的 `.blend` 重放图层。工作台和单工程 MCP 都可以直接调用。先用 `form3d_model_schema` 的 `model_refine` 查看参数。最初只传 `source` 和 `inspect`，确认选中的点、边、面、材质和连通片，再添加图层。

```json
{
  "source": "E:/work/source.blend",
  "inspect": [{"part":"Shell","select":{"features":["boundary"]},"limit":6}],
  "layers": [
    {"id":"rim","op":"bevel","part":"Shell","select":{"edges":[18,19]},"width_mm":0.4,"segments":3},
    {"id":"arc","op":"deform","part":"Shell","protect":{"features":["boundary","seam"]},
     "feather_mm":12,"detail_steps":6,"limit_mm":4,
     "handles":[{"at_mm":[15,-20,120],"radius_mm":[20,15,28],"delta_mm":[2,-1,0]}]}
  ],
  "shots": [
    {"center_mm":[0,0,120],"width_mm":120,"size":[512,640],"yaw_deg":0,"before":"E:/work/front-base.png","after":"E:/work/front-edit.png"},
    {"center_mm":[0,0,120],"width_mm":120,"size":[512,640],"yaw_deg":90,"after":"E:/work/side-edit.png"}
  ],
  "inline":true
}
```

示例里的对象名和编号需要替换为工程里的实际值。检查使用最后一层之后的网格。返回的点记录依次为编号和世界坐标，边记录为编号和两端点，面记录为编号、材质槽和顶点列表。`inspect[].picks` 复用镜头参数，去掉输出路径，另给 `pixels`，例如 `[[250,300]]`。拾取只考虑目标网格，使用当前相对形态键的混合结果，位于骨骼和其他修改器之前。渲染走完整场景，有姿势时应先在绑定姿势下选点。

先编辑拓扑，再做形变。已有形态键的物体可以精修轮廓，不能直接增减点。按毫米倒角、卷边、挤出或切割后编号可能改变，后续可用 `near_mm` 定位连通片。它取最近的顶点，适合分离的零件。对互相遮叠的零件，先检查选区再修改。`protect` 与 `select` 用相同写法，多个特征取并集。硬边可按原标记和夹角识别，装饰线可按材质分界、顶点组或连通片保护。

每层的 `enabled` 改成 `false` 即可从原文件跳过该层重放。后续操作依赖被跳过的拓扑时应重新选点。形变还可以在 Blender 里的 `Form3D.` 相对形态键直接调强度。拓扑和材质通过重放开关。几何保护会拦截局部反转和塌缩，但不检验整个动画中的碰撞。

雕刻、重建和精修都会检查另存结果。若工程已经保存，但后续预览或补丁未完成，返回 `partial_output`，`saved` 指向已保存的工程。重试时请避开已有文件。

输出文件需使用未占用的路径。省略 `out` 只在内存里编辑，传入新 `.blend` 路径才会另存。MCP 的 `inline` 可将图片随调用结果传回，顺序是所有 before 再到所有 after。需要在 Blender 查看时，保存含 `source` 和 `layers` 的参数文件，从项目根目录运行下面这行，替换为实际路径。这个入口只将图层应用到打开的原工程，不自动保存。

```powershell
blender --disable-autoexec "E:/work/source.blend" --python form3d/blender_refine.py -- "E:/work/layers.json"
```

先确定本次沿用的模型、要改的部位和要保留的部位。一个试验版可以只采用眼形，嘴型仍沿用旧版。用户要求恢复时按部位找回原参数，别把试验版的头发、饰件或光泽一同带入。版本号最大不能说明已经认可。

## 运行示例

在 character-3d 根目录用 PowerShell 执行。输出放在新的任务目录，避免同名预览互相覆盖。每个示例独立启动，省略 `--db` 使用内存工程。

```powershell
$root = (Get-Location).Path
$out = Join-Path $root "artifacts/.temp/form3d/refinement-demo"
New-Item -ItemType Directory -Path $out -Force | Out-Null
$previous = $env:PYTHONPATH
Push-Location $out
try {
    $env:PYTHONPATH = "$root;$previous"
    python -B -X utf8 -m form3d --file "$root/form3d/examples/paired-frill.json"
    python -B -X utf8 -m form3d --file "$root/form3d/examples/cuff-review.json"
    python -B -X utf8 -m form3d --file "$root/form3d/examples/hoop-light.json"
} finally {
    Pop-Location
    $env:PYTHONPATH = $previous
}
```

| 示例 | 输入 | 看什么 |
|---|---|---|
| [短裙双层褶边](examples/paired-frill.json) | 参数生成 | 左图移除下层，右图保留两层。再改收口和主褶相位，检查前后两版的自交、层间穿插 |
| [只镜像小褶](examples/cuff-review.json) | 独立腕口样件 | 看 `diff.channels` 是否只有新件，灰模正面与斜上方核对翻向和根部 |
| [等粗圆环与材质取回](examples/hoop-light.json) | 参数生成 | r1 改环丝和材质，r2 只取回原色和粗糙度。看正面、斜面与不同光照 |
| [正面原画与模型](examples/nyxie-front.json) | 夜希播放版与原三视图 | 将 `image` 指向当初标点的 1536 × 1024 三视图 `turnaround.png`。换图后重标两眼 |
| [外裙遮挡](examples/nyxie-coverage.json) | 夜希播放版 | 对比隐藏外裙、完整外裙和标线，另查两侧局部面片、底色与法线 |
| [左右袜环](examples/nyxie-rings.json) | 夜希播放版 | 从合并网格中各取一个环身，排除挂钩与星饰，读四向尺寸 |

夜希示例读取已登记的 `Fusion10-Lite-R1`，不会切换播放版。坐标、部件名和标线与该版本的机位配套。样件只演示结构，具体配色、密度和宽度由角色参考决定。

## 对图雕刻

用 `form3d_model_canvas` 读取重建用的 JSON 文件，或用 `rev` 读取已打开的 Form3D 工程版本。工具支持直接传入 `design`。先用 `only` 选中要看的部件，在 `views` 固定机位和原画裁区。像素原点在左上角，坐标指向像素中心。手工描出的 `guides` 只用于对照，不会自动吸附表面。原画中两个角度若比例不同，可用各自的 `align` 点对拟合平移和等比缩放。每对按视图 x、视图 y、原图 x、原图 y 排列。用 `mirror_x_mm` 指定通过镜像看到的部件，返回的位置仍属于编辑中的主面。

下面的请求可以直接交给 MCP。它用同一网格演示点选、加密和从侧面压出折线，并保持正面投影。

```json
{
  "design": {
    "materials": {"fabric":{"color":"#a9a3c9"}},
    "pieces": [{"name":"Panel","donor":"Support","material":"fabric","steps":[20,8],
      "rows":[[[-30,-12,40],[0,-17,40],[30,-27,40]],[[-30,-12,0],[0,-17,0],[30,-27,0]],[[-30,-12,-40],[0,-17,-40],[30,-27,-40]]]}]
  },
  "views":{
    "front":{"camera":{"view":"front","center_mm":[0,-17,0],"width_mm":100,"size":[500,500]}},
    "side":{"camera":{"view":"side","center_mm":[0,-17,0],"width_mm":100,"size":[500,500]}}
  },
  "actions":[
    {"part":"Panel","kind":"detail","level":1},
    {"part":"Panel","id":"fold","view":"side","kind":"drag","path_px":[[241,90],[239,235],[242,360]],
      "to_px":[[243,90],[251,235],[244,360]],"radius_mm":10,"limit_mm":3,"preserve_view":"front"}
  ],
  "picks":[{"view":"front","pixel":[285,230]}],
  "sections":[{"part":"Panel","axis":"z","at_mm":0}],
  "image":{"view":"front","mode":"clay","compare":true}
}
```

`picks` 按远近给出选中网格的交点和它们在各视角的位置。笔触的 `layer` 从指定部件的最近一层开始数，第一层为 0。半径和最大位移都用毫米。笔触沿网格传播，可用 `pins` 固定顶点，或为开放曲面用 `lock_rim` 固定边界。对称控制网可指定 `pair_axis`，把位移映射到另一侧对应列。压痕、隆起和拖动会记录真实位移，接近翻面时会缩小幅度，结果中的 `applied_fraction` 表示实际应用比例。

重建曲面支持按顺序添加笔触。先做粗形，再用 `detail` 加密。需要改结构时，可用 `cut` 切掉矩形网格内的面，`reface` 沿四条边界重新铺设内部顶点。范围用 `grids` 返回的网格行列编号。完成细分后用 `stud` 贴合小饰钉。可用 `toggle` 和笔触 ID 开关单层，检查改动。若调整控制网的排列，需要重新附着笔触和饰钉。

设定 `checks` 后，未通过的结果不会写出重建 JSON。轮廓抽查按所列部件投影的左右极值计算，不含遮挡、厚度和材质。用 `out` 保存通过检查的参数，交给 `form3d_model_rebuild` 在原场景中渲染。原生工程通过检查后可将结果中的 `model_edit` 对象作为 `form3d_model_edit` 的参数，在相同工程上先预览，再将 `preview` 设为 `false` 保存候选。结构重建与饰钉只适用于重建曲面。

可在视图中提供 `reference` 和 `rect`、原场景的 `before` 和 `after` 图片路径，并用 `html` 指定新的对照页。图中选点始终对应雕刻后的建模曲面。对照页支持叠加原画、切换灰模与线框、放大选点和追踪不同视角。底层原物体的压低效果要在原场景渲染中检查。

### 布长、褶位和下摆

重建参数中的 `rows` 和 `rings` 都能用 `drape`。它根据每个截面多出的布长求褶深，保留各褶从固定处到自由边的走向。适合静态造型，不包含随动作求解的布料碰撞。可以用 `changes.pieces` 修改造型，也可以给 `form3d_model_canvas` 传入下列操作。使用 `spec: null` 能撤下该部件的这层造型。

```json
{"kind":"drape","part":"Panel","spec":{
  "stations":[[0,1,0,0],[0.5,1.12,1,0.01],[1,1.23,3,0.03]],
  "count":6,"limit_mm":8,"hang_phase":0.25,
  "hem":[[0,1],[0.52,-0.5],[1,2]]
}}
```

每行截面依次指定纵向位置、布长比、下垂毫米数和转过的圈数。布长比 1.23 表示比未收褶截面长 23%。若底模已经做过周期褶，先把不需要的径向和轴向振幅归零。用 `pleats` 替代 `count` 可逐个设置褶位，每行依次填写横向位置、相对褶深、末端横移和下垂权重。位置和横移用横向全长的比例表示。环形截面的首尾相接，不能重复填写末点。

`hang_phase` 决定下垂点与褶峰之间错开多少个褶距。`hem` 用横向位置和下垂修正量控制不对称下摆。`gravity` 指定重力方向，默认沿负 Z 轴。透明面料可在材质里分别设定正视的 `opacity` 和斜视的 `grazing_opacity`。在 `grids` 的 `drape` 里能检查实际布长比和最大误差。这组数字测量的是加褶这一步的结果。后续轮廓约束和手工修形可能再次改变截面。

### 甲片、板缝和刻槽

开放控制网可以先雕刻再用 `plate` 分片。已有的浮动饰线和饰钉需先移除。下例适用于横向两个控制间隔、纵向两个控制间隔的面。路径与 `tracks` 一样，使用控制网的列、行坐标。

```json
{"kind":"plate","part":"Panel","spec":{
  "axis":"u","thickness_mm":2.5,"bevel_mm":1.2,"bevel_depth_mm":0.5,
  "splits":[{"path":[[1,0],[0.9,1],[1,2]],"gap_mm":0.8}],
  "panels":[{},{"lift_mm":0.4,"profile":0.8}],
  "grooves":[{"path":[[0.1,0.4],[0.65,0.8]],"width_mm":2,"depth_mm":0.45,"tone":0.15}]
}}
```

`axis: u` 沿列方向切分，分割线从首行走到末行。选 `v` 时分割线从首列走到末列。每条分割线按曲面上的实际距离留缝，分别生成正面、背面和侧壁。第一片沿用原名，后续片名追加 `.panel2`、`.panel3`。每片可单独设置材质、厚度、抬高量和倒角。窄转角可以用 `outward` 指定朝外方向，内壁沿相反方向挤出。若不同板面朝向相差过大，先拆成不同片再分别设置。

没贯穿整块板的短线用 `grooves` 做下凹刻槽。需要窄槽时应在分片前调高 `detail`。边缘明暗和嵌色用 `bands`，例如 `[{"sides":["bottom"],"width_mm":1,"feather_mm":0.3,"material":"trim"}]` 会把已定义的 trim 颜色混合到下沿顶点上。甲片厚度和倒角会出现在灰模中，材质与布料透光效果要看原工程渲染。

## 按原画重建曲面

`form3d_model_rebuild` 在原始 Blender 工程的基础姿势上生成独立网格。输入是 `source` 和 `design`。省略 `out` 时所有更改只存在于当前进程，给出新文件名才另存工程。命令行参数增加 `"op": "model_rebuild"`。MCP 的 `form3d_model_schema` 返回 `model_rebuild` 字段说明。配准点由建模者依据原画标注。

保存 MCP 参数为 JSON 后，在项目根目录执行以下 PowerShell 命令，可以打开原工程并在内存里重建，检查后可用 Blender 的另存为保留结果。

```powershell
$job = (Resolve-Path -LiteralPath "重建参数.json").Path
$source = (Get-Content -LiteralPath $job -Raw -Encoding UTF8 | ConvertFrom-Json).source
$blender = python -B -X utf8 -c 'from form3d.bridge import blender_path; print(blender_path({}))'
& $blender $source --python "form3d/blender_rebuild.py" -- $job
```

### 对照原画

`design.drawings` 中每个视图组用 `origin_px`、`origin_mm` 和 `px_per_mm` 配准。原画左上角为原点，向下为正。侧视图在同一世界原点的横坐标为 `side_px`，`side_scale` 为世界 +Y 方向每毫米对应的有符号像素数。建模时使用已经对齐高度的视图。

每个 `pieces` 条目指定新网格名 `name`、权重来源 `donor` 和材质名 `material`。需要另一侧时指定 `mirror_x_mm`，可用 `mirror_donor` 独立指定另一侧的绑定来源。新网格根据基础姿势的近邻顶点插值权重。原物体通过 `hide` 列表隐藏。合并网格中需要让出前方空间的区域可用 `recess` 做成形态键，原来的截面修形命令也可以放在 `edits` 中。

| 控制项 | 作用 |
|---|---|
| `rows` | 每一横排有相同数量的控制点。未指定原画时用世界 XYZ 毫米，指定 `drawing` 后用正面 x、正面 y 和世界深度 Y。再指定 `side: true` 以侧视图 x 代替世界深度。 |
| `rings` | 逐截面给出中心 x、y、z，半宽、半深、倾角、径向褶深、轴向起伏和相位，单位为毫米和度。`folds` 是一圈不等深的径向与轴向系数。 |
| `steps` 和 `tension` | 分别控制横向、纵向的采样密度与插值。硬折线可用 0，圆滑曲线可用 1。 |
| `thickness_mm`、`bevel_mm`、`edge` | 控制厚度、倒角和截面边缘的独立材质。 |
| `tracks` | 沿控制网的列、行坐标铺设贴面饰线。允许小数，可指定宽度、抬高距离和材质。 |
| `contours` | 在标注高度上切取实际网格，再按左右轮廓点调整横向位置和宽度。可用 `side` 约束深度，`fade_mm` 和 `limit_mm` 控制过渡与最大位移。 |
| `tones` | 开放面按列调明暗，环形面按截面调褶皱明暗强度。`shadow` 和 `tint_shadow` 分别调表面颜色与透射色。 |

`checks` 可另外挑选未用于拟合的高度，给出 `drawing`、`y_px`、目标 `span_px` 和前后两组网格名 `before`、`after`。返回基础网格在该高度的投影左右端点和带符号偏差。只核对指定几何范围，不包含遮挡、厚度修改器或材质效果。用与下节相同的 `shots` 输出匹配机位的前后图，另看层次、转折和透光。绑定的动态表现需要单独检查。

## 截面塑形与形态键

用两端截面标出保留原形的位置，在中间调宽度、厚度与截面中心的偏移。布料褶皱和盔甲棱线用同一组截面控制。截面的中心是变形基准，实际平移由 `offset_mm` 指定。坐标用世界毫米，默认轴向为 +Z，横向为 +X，正面为 -Y。

在 Form3D 工程中，`form3d_model_edit` 的 `steps` 可用以下步骤。每个编辑指定一个 `part`，遵守锁定和位移限制。要对齐多个网格，给它们相同的截面与棱线。

```json
{
  "kind": "edit",
  "edits": [{
    "op": "profile_sculpt", "part": "panel", "limit_mm": 12,
    "sections": [
      {"center_mm": [0,0,0]},
      {"center_mm": [0,0,40], "scale": [0.92,1.08], "relief": 1},
      {"center_mm": [0,0,80]}
    ],
    "ribs": [{"angle_deg": 0, "width_deg": 24, "height_mm": 4, "shape": "edge"}]
  }]
}
```

`axis` 与 `right` 用于指定方向。截面中心在轴上的投影须依次递增，首尾保持原形或给出端部过渡长度 `fade_mm`。每个截面的 `scale` 分别控制横向和深度，`roll_deg` 旋转截面，`sweep_deg` 改变棱线走向。`relief` 默认 0，取 1 时达到设定高度。棱线从正面向右计角，`width_deg` 为半宽，负高度压低表面，`shift_mm` 沿轴移动，`shape` 可取 `soft`、`round` 或 `edge`。用 `radius_mm: [内半径, 外半径]` 限制范围，在两半径间逐渐收弱。给出 `mirror_x_mm` 时只需指定对称平面右侧的截面。

对已有 Blender 工程，使用 `form3d_model_sculpt`。传入 `source`、以上示例的 `edits` 数组和可选的形态键名 `key`。这里还能用 `parts` 数组代替 `part`，让外层、里衬和饰条共同修形。按基础网格及对象的世界矩阵计算，保留相对形态键和绑定。共享网格、绝对形态键和重名键会被拒绝。命令行使用同一份参数加上 `"op": "model_sculpt"`。通过 `form3d_model_schema` 的 `profile_sculpt` 查看字段。

省略输出路径时只返回各部件的变化。要保存修改，`patch` 指向新的 `.npz`，或用 `out` 另存 `.blend`。可按需传入 `shots` 数组，每项指定 `center_mm`、画幅宽度 `width_mm`、像素尺寸 `size: [宽, 高]` 和 `before`、`after` 中至少一个新 PNG 路径。两个路径都给时使用同一机位和原场景灯光。用 `yaw_deg` 和 `elevation_deg` 调整方向。

用下面的 PowerShell 命令在 Blender 中打开原工程并载入补丁。将路径换成相应文件，原工程不会自动保存。各选中网格的同名形态键值为 1 时显示修形，0 时显示原状。

```powershell
$blender = python -B -X utf8 -c 'from form3d.bridge import blender_path; print(blender_path({}))'
& $blender "原工程.blend" --python "form3d/blender_shape.py" -- "形态键.npz"
```

## 原模和现版只看灰模

同一命令可读两个自包含 GLB、同工程两份修订或各一个。下例数值只演示如何沿用首次导入时的比例和取景。先确定来源、当前实物和原有变换，替换成自己的数据。在文件夹已存在且输出文件名未占用时，将 JSON 保存为任务文件，用 `python -B -X utf8 -m form3d --file 对照.json` 调用。只读 GLB 无须 `--db`。比较修订时加 `--db` 并把相应的 `path` 换成整数 `rev`。

```json
{
  "op": "clay_compare",
  "base": {"path":"import.glb", "label":"首次导入", "scale":1.53},
  "candidate": {"path":"current.glb", "label":"当前工作版"},
  "camera": {"size":[960,760]},
  "shots": [
    {"label":"上身", "camera":{"center_mm":[0,-46,1121],"width_mm":840},
     "views":["front",45,"side",135,"back",225,270,315]},
    {"label":"腕口", "camera":{"center_mm":[263,-52,975],"width_mm":206},
     "views":["front",{"yaw_deg":96,"elevation_deg":-12},"back"]}
  ],
  "out":"comparison.html"
}
```

每版按默认场景读取未压缩三角形、节点变换和原法线。没有法线时用几何法线。先将 glTF 米制坐标换到 Form3D 毫米制、Z 向上，再按 `scale` 等比缩放、`yaw_deg` 绕 Z 旋转、`offset_mm` 平移。只读静态基础网格，不求值动画、形态键、蒙皮或实时贴合，不使用贴图、透明度和金属反光。保留穿戴关系，可直接取景于没有名称的合并网格，不猜两版顶点对应关系。

各组沿用顶层 `camera` 和 `views`，可分别覆盖。不填 `shots` 时只有一组，省略画框时按两版共同范围取景。输出 `.png` 为并排图，`.html` 为单文件离线对照，支持左右键、同步缩放、拖动和滑动对比。返回值列出实际输入、比例、三角面数及机位。不提供材质或运行时结论。要看已登记两版的材质或真实线框，用 `studio_compare`。

## 按本轮取舍限制修改

参考有分歧时，在 `design.reference_choices` 为部位、视角和用途登记选择。例如 `"bow.back":{"use":"dress.back","study":["bow.detail"],"retired":["bow.long"],"reason":"用户按三视图更正尾片"}`。用 `references` 登记各自的图号、部位、来源、相机和用途。采用图号必须存在，推定图只允许 `usage:"display"`，废弃编号不再参与登记。用同一条 `propose.design.references` 增量将撤下的旧条目设为 `null`，原文件和旧修订仍在。相同原图用于多个问题时分别登记图号。这里只校验声明，工具不会看图替你选稿。

```json
{
  "op":"propose", "base":0,
  "editable":["lace.upper"], "protect":["lace.lower","band","arm"],
  "edits":[{"op":"reshape","part":"lace.upper","set":{"curl_deg":31},"limit_mm":4}]
}
```

`editable` 只放可改部件，`protect` 放要保留的部件。二者可单独用，也可组合。用基准版对象名或 `design.roles` 定义的区域名。对象名指整件，给局部选区取独立名字，如 `"small":{"parts":[{"part":"cuff","faces":[[8,26],[48,60]]}]}`，面序号从零开始，右端不含在内。跨边界的共用顶点也受保护。拓扑、整件材质和构造参数无法在共用面区上单独放行。

保护在联动、跟随与权重更新后，写入修订前检查。违规返回 `protected` 及受影响的部件、字段。例如改主褶相位会联动另一层，用上例范围会被拒绝。检查覆盖部件数据和材质覆盖项，不替代对灯光、动作、外部贴图内容与最终画面的判断。范围随本次请求结束，重做时显式沿用。可用于 `propose`、`fit_reference`、`compose`、`merge`、`apply` 和 `build`。后者会自动启用已完成的修订，单独试改请先建候选。

### 镜像复制并外翻

```json
{"op":"mirror_trim","base":0,"source":"lace.upper","id":"outward",
 "center_mm":[0,0,2],"axis":[0,0,1],"flare_deg":18}
```

以腕带中点和指向复制侧的轴定义镜面。源面须全部在另一侧。只选一个网格或它的一个区域。保留原面，反射副本并校正绕序、法线和面角 UV，保留源顶点对应、顶点色、可用的贴图及蒙皮权重。`flare_deg` 默认 0，增大时以靠近镜面的根边为起点向径向展开，角度小于 90°。返回新修订和最大外翻量，不改变当前版本。要换角度从同一基准另做候选。

适用于围绕局部轴的独立装饰，生成后不会随源件再次参数化重建。带形态键或导向线的源件、要求保持播放版拓扑的工程不能这样加件。实际接触与遮挡仍须复查。若纱袖被保护，只改复制件，不为露出新褶改袖身。

## 先确定比较对象与角度

用户要正面时，设 `views: ["front"]`、`columns: ["reference","candidate"]`。要同时看修改前才加入 `base`。要看歪头，保留对应姿态的原画和模型，单独出图。仅转相机无法代替脖子相对肩膀的转动。

`references` 每个机位一项。只展示局部时，用 `image` 加 `crop_px: [左,上,右,下]`，右下边界不含在内。需要对齐时换用 `image_anchors`，给出两对 `[原图像素, 模型三维毫米坐标]`。用眼心比眼形，用稳定的脸部点比眼距。只进行平移和等比例缩放，角度不符会报错。不能把已经用来对齐的距离再当作独立的还原证据。普通插画仅供并排查看，计算轮廓差异需同机位二值遮罩。

程序脸的 `style.eyes.roundness` 范围是 −0.8 到 0.8，默认 0。它改眼角和眼中之间的弧度，保留两端位置和中心开口。先只改这一项，再判断是否调整 `opening`、`iris` 或睫毛。夜希播放版使用独立眼部网格，可通过 `split_iris` 分开看眼白、虹膜和遮挡，程序眼参数不会改写它。发型看不到差异时，保留选定的版本，固定刘海，分别检查侧后轮廓、发束间隙和反光。

## 正面尺寸与配件平移

在 `character-3d` 根目录运行。单条请求可用管道送给 `python -X utf8 -B -m form3d`，也可用 `--file`。对已有工程加 `--db 路径.f3d`，将下文的修订号、部件和坐标替换成实际值。入口说明在 `schema` 的 `refit`。

~~~powershell
'{"op":"front_measure","reference":{"sole_y":1000,"chin_y":200,"crown_y":40,"hair_x":[100,300],"cheeks_x":[162,238],"eyes_y":124},"model":{"sole_y":500,"chin_y":100,"crown_y":12,"hair_x":[45,155],"cheeks_x":[80,120],"eyes_y":60}}' | python -X utf8 -B -m form3d
~~~

输入是从两张正面图读出的像素坐标，向下为正。主体发顶不含头饰。两边用同一组测点，发宽、可见脸宽和眼线可省略。上例把鞋底到下巴定为 100，得到头高和发宽各大 10%，`absolute_height` 为假。只有两图各有可信标尺时，才分别加 `mm_per_px`，此时会多报身段并以毫米比较全高。`delta_pct` 以原画为分母，`scale_to_reference` 是当前值变到原画值的倍率。命令只计算，不读图、不改模型。

~~~json
{"op":"translate","base":0,"parts":["bow","tails","pendant"],"top_mm":930,"limit_mm":15,"editable":["bow","tails","pendant"],"protect":["body","dress"]}
~~~

`top_mm` 指第一项在绑定姿势下的最高点。改用相对位移时把它换成 `"delta_mm":[0,0,4]`，表示向上 4 毫米。`limit_mm` 限制整个位移向量的长度。列出的部件或区域共享同一位移，返回实际 `delta_mm`、前后顶高和各坐标分量最大偏差 `max_component_error_mm`。锁定、受保护、依赖导向线或在同一网格中与未选区相连的选区会被拒绝。动作枢轴、约束和物理挂点不会随此命令改写，有此类依赖应改源控制器。

## 只改贴身衣片的蒙皮

先在 `design.wardrobe` 中声明例如 `"sock":{"body":"left_leg","cover":"left_stocking","relation":"fitted"}`。身体与衣片须各来自一个独立部件。优先限定同侧的来源面，近距离重叠时先确认最近的表面属于正确关节。

~~~json
{"op":"garment_weights","base":0,"wardrobe":"sock","center_mm":[62,-35,510],"core_mm":15,"radius_mm":45,"mix":0.8,"max_distance_mm":4,"protect":["left_leg"],"editable":["left_stocking"]}
~~~

在绑定姿势用最近三角面的重心坐标取身体权重。中心区按 `mix` 混合，到外缘平滑降为零，合并同骨影响，取前四项归一。任一点超过来源距离上限会拒绝整次操作。返回改动点数与最远取样距离。登记的播放版需同一蒙皮、四影响、浮点权重与原顶点映射。只改权重无法消除静置穿插，请在原始人体上调整衣片余量。

两条修改命令均按 `base` 另存候选，不自动切换当前版。用返回的 `rev` 复核，避免检查到旧版。重放原有动画或导出保留绑定的 GLB 时也使用候选权重。

## 检查完整网格和动作

~~~json
{
  "op":"fit_review",
  "glb":"artifacts/midnight-cat/Nyxie-F10-Fit02/Nyxie-Fusion10-Fit02.glb",
  "checks":{
    "wrist":{"kind":"seam","part":"NX_Body","against":"NX_Hands","bounds_mm":[[240,-90,925],[315,-15,997]],"tolerance_mm":0.01},
    "hand":{"kind":"self","part":"NX_Hands"},
    "knee":{"kind":"pair","part":"NX_Body","against":"NX_Hosiery","bounds_mm":[[1,-150,450],[145,50,695]]}
  },
  "clips":[{"name":"think","times":[1.625]},{"name":"walk","times":[1.3333333333]}],
  "skinning":"linear"
}
~~~

示例坐标只适用于这份夜希文件。直接读取自包含 GLB 时，指定唯一、无局部变换的场景根网格名，需要单图元、未压缩的连续索引三角网格，默认形态权重为零。工程内改用 `rev` 代替 `glb`，传部件名，原生绑定可另加 `poses`。在 `build.fit_review` 只传 `checks` 及需要的动作选项，自动使用试修后的工程修订。裁面、减面后的文件应按实际交付版本另读。

选框按绑定姿势确定三角面或边，随后跟踪同一组面或边。坐标为 Form3D 的 Z 向上毫米制，对应 glTF 米制的 `[x,-z,y] × 1000`。选框留出关节两侧的活动余量。自交检查只比较框内选中的面。接缝检查先合并重合的 UV 拆点、取完整网格开边，再限到窗口，双向量顶点到对方边线段的最大距离。选框内要排除无关开口。

### 整段动作和装配

在 MCP 中调用 `form3d_model_inspect`，设 `operation` 为 `motion_review`。下面是三种独立的 `query`。CLI 直接在对象中添加 `"op":"motion_review"`。检查只读，不改原文件。

~~~json
{"rev":0,"clips":["walk","turn"],"links":[["buckle","belt"]],"max_bind_mm":5,"tolerance_mm":2}
~~~

工程模式检查动作中所有轨道关键时刻的并集。帧号从 1 起，对应 `key_times_s`。默认检查全部部件的顶点数量、坐标和位移，也可以用 `parts` 或 `exclude` 限定范围。每组 `links` 在首帧抽取至多 4096 个顶点，选择距支撑网格顶点最近的至多 16 对，逐帧测同一对的距离增量。超过 `max_bind_mm` 的候选点不参与绑定。刚性配件可用这个方法筛查松脱，活动眼球、手指关节等要结合原动作判断。此处的工程蒙皮结果不包含演播室的播放修正。

~~~json
{"source":"outfit.blend","pairs":[["skirt","leg"],["skirt","belt"]],"links":[["buckle","belt"]],"follow":[{"part":"skirt","against":"belt","radius_mm":4,"fade_mm":12,"limit_mm":8}]}
~~~

Blender 模式逐帧读取场景起止帧之间的求值网格。默认选择可见且参与渲染的网格。`pairs` 按三角面统计相交，`initial` 包含首帧原有接触。若任一侧的相交面没有共用该侧首帧接触顶点，计入 `new_area_frames`。这是定位线索，不能直接推断穿透深度或可见性。可选的 `follow` 在指定半径内按支撑三角形的局部坐标保持初始偏移，在外侧过渡区逐渐恢复原动作。比较 `raw_contacts` 和 `contacts` 评估试算效果，`limited_frames` 表示出现翻面或面积异常而限制修正的帧数。

~~~json
{"character":"actor","version":"v2","clips":["walk"],"mode":"correct","strain_mm":15}
~~~

硬质配件可在 `follow` 里使用 `"method":"rigid"`。每块连通网格沿用原动画的姿态，根据靠近承托面的顶点算出统一的平移量。用 `raw_links` 对照 `assembly.links`，检查固定点间距是否改善。若承托面也参与了 `pairs` 或 `follow`，固定点间距增量超限时还会报告这些点到当前承托面最近位置的最大距离 `surface_gap_mm`。该值无法区分表面内外侧。柔性部件默认使用 `surface`。出现无法消除的局部翻面风险时，`rejected_frames` 会记录放弃该部件修正的帧数。

演播室模式使用已登记、可播放的版本。省略 `version` 时使用当前版本。`detect` 只测量，`correct` 逐帧运行网格求解器。可选的 `strain_mm` 单独限制拉伸修复的最大位移，连续片段首帧确定边长，切换片段时重置。若修正后任意一组的相交数或嵌入点数超过原始值，会先固定相交的局部再算，其次降低强度，必要时该帧只做碰撞修正。演播室 CLI 对应参数为 `--continuous --mesh-contacts correct --strain-mm 15`。

`mesh.strain.raw` 是拉伸约束前的相交次数，`mesh.before` 是进入碰撞求解时的次数，`mesh.after` 为最终残留。`mesh.byPair` 定位部件和峰值帧。相交次数按三角面对逐帧累加，同一片接缝可能贡献很多次。结合 `clothStretch`、`warningSamples` 和 `needs_review` 判断结果。

#### 多层衣料随关节弯曲

在演播室检查的 `query` 中加入 `bend`。同一对象也可作为演播室 CLI 的 `--bend` JSON 参数，配合 `--continuous --mesh-contacts correct --strain-mm` 逐帧预览。直接使用 `MeshContacts` 时设置 `strainMM` 和 `bend`，使用 exact 求解器。

~~~json
{
  "support":"body", "parts":["lining","sleeve","trim"],
  "chains":[{"points_mm":[[0,300,0],[0,150,0],[0,0,0]]}],
  "radius_mm":80, "half_mm":100, "fade_mm":20, "anchor_mm":35,
  "limit_mm":45, "arc_deg":30, "clearance_mm":1,
  "directions":[["trim","sleeve","inside"]]
}
~~~

三点依次是近端、关节中心和远端。使用同一绑定空间的网格，按 glTF 的 Y 向上方向填写毫米坐标。支撑网格在关节前后都要有足够的非共线采样点。`anchor_mm` 限定支撑采样半径。`radius_mm`、`half_mm` 和 `fade_mm` 控制衣料的影响半径、轴向半长和过渡距离。每条链都可用 `plane:[nx,ny,nz,offset_mm,fade_mm]` 把影响限制在指定半空间内。法向量归一化后，投影距离不超过偏移量的顶点不参与关节弯曲。

`arc_deg` 保留靠近两段轴线的刚性角区。求解时分开处理屈伸和扭转，按相对转角补偿关节附近的半径损失。`clearance_mm` 可选，为远端开口增加余量。`limit_mm` 限制关节映射的位移，拉伸约束和最终碰撞修正各有独立上限。`directions` 只用于已经登记的开放衣层对，按外层、支撑层、投影方向填写，可选 `inside`、`outside`、`nearest`。方向只影响修正，所有层对继续测量。

`mesh.bend` 汇总任一侧涉及所选衣层的检测结果。`after` 为相交面和嵌入点总数，`residualFrames` 是有残留的帧数。发生残留时，会尝试取消相关衣层的上一帧预测、缩小刚性角区或降低扭转补偿。只有目标接触减少且每对网格的相交和嵌入都未增加，才会采用新结果，计入 `restarts`。其余衣层仍由 `mesh.byPair` 报告。拉伸风险另见 `clothStretch`。

#### 缝合边与相邻衣层

演播室的 `motion_review` 支持在 `query` 中设置 `drape`。它与 `bend` 可以独立使用，也可以同时使用。两者都需要 `mode` 为 `correct` 并指定 `strain_mm`。演播室 CLI 支持 `--continuous --mesh-contacts correct --strain-mm 15 --drape`，最后一个参数接同样的 JSON 对象。

~~~json
{
  "unfold_seams": true,
  "pairs": [
    {"part":"shell","against":"panel","move":"against","side":"outside",
     "radius_mm":20,"limit_mm":3},
    {"part":"trim","against":"stocking","side":"outside","gap_mm":0.4,
     "radius_mm":15,"limit_mm":4}
  ],
  "sample_frames":[18,32]
}
~~~

`unfold_seams` 使用资产已登记的缝合关系处理相交面。如果没有登记接缝，可以只指定 `pairs`。每对网格中，`part` 是原有碰撞顺序中的外层，`against` 是支撑层。按层对指定的 `gap_mm` 是求解目标间隙，不能用来改变相交判定。帧内普通碰撞求解后仍有残留时，`move` 指定局部移动哪一侧，默认移动 `part`，也可让 `against` 退让。`side` 指定外层相对于支撑面法线的方向，取 `outside` 或 `inside`。已有确定方向的层对可省略此项。

`radius_mm` 是局部修正半径，`limit_mm` 限制每次局部修正，累计位移同时受原衣层上限约束。固定点和缝点保持约束。每次修正后会复核被移动部件的所有邻接层，目标相交数须减少，任何一对的相交或嵌入都不能增加。连续动作可对受阻的部件从当前姿势重新求解，跳帧或切换动作会重置历史。

`mesh.drape` 返回检查帧数、层对数、残留数量及帧数和重算次数。`sample_frames` 可选，从 1 起逐动作取样，短于对应帧号的动作跳过该采样。即使没有拉伸告警，`mesh.drape.samples` 也会列出各活动衣层中边长比最大的边及其首帧和当帧长度。与拉伸告警相同，只计算参考长度在 3 至 40 毫米的边。切镜后采用新片段的首帧。整段动作仍需看 `mesh.byPair` 和 `clothStretch`。

#### 环状开口和独立硬质配件

以下是 Blender 的两种 `follow` 规则，部件名使用场景中的实际网格名。

~~~json
[
  {"method":"tuck","part":"panel","against":"band","inner":"body",
   "axis":[0,0,1],"clearance_mm":3,"inner_gap_mm":0.4,"limit_mm":25},
  {"method":"socket","part":"fittings","against":"glove",
   "radius_mm":3,"fade_mm":8,"limit_mm":10,"stiffness":0.5}
]
~~~

`tuck` 从第一帧开始收拢内层，适用于围绕同一轴线的环形支撑。首帧的 `axis` 使用 Blender 世界坐标，随后随支撑面旋转。沿周向和轴向估计内轮廓，`cell_mm` 控制采样间隔，默认 1.5 毫米。用 `inner` 指定身体等内侧障碍。余量是求解目标，实际是否穿插需将内外两侧都列入 `pairs` 核查。若内外侧空间不足或表面不能沿轴线径向展开，应检查残留和翻面保护记录。

`socket` 为每个连通块选择初始距离最小的固定点对，跟随时保留支撑三角形上的局部偏移。整块仅平移，保留原关节旋转。用 `stiffness` 调节原动画和支撑约束的权重，范围为大于零且不超过 1。用 `links` 检查随动前后的固定点间距变化。

在 Blender 中可通过 `form3d.assembly_motion.native(query, consume=callback)` 直接使用修正结果。对当前打开的场景逐帧调用 `callback(frame, points)`。`points` 以随动部件名为键，值为求值网格顶点顺序的世界坐标数组，单位为毫米。MCP 检查只返回统计值，不写回场景。

不传动作时只看 `bind`。动作取秒数，或传 `{"name":"think","all_keys":true}` 查全部通道关键时刻的并集。只传动作名会抽取首尾、中间与部分变化峰值。复现第 40 帧时，若首帧记 1 且为每秒 24 帧，时间为 39 ÷ 24 秒。线性蒙皮与刚体双四元数蒙皮分别用 `linear`、`dual` 运行。两者都只计算文件里的轨道，未包含播放器补面、遮罩、着色或物理。

查看 `state` 和每项 `bind`。开边超差、自交或退化面为 `fail`，两表面相交为 `review`，要分辨正常接触和穿插。`measured` 只适用于本次取样。相交面数不能表示穿入深度，也不能排除整层包在另一层内部的情况。动态的 `affected`、`first` 和 `worst` 分别表示异常样本数、按请求顺序首次异常和最差样本。用 `coverage` 对照采样方式和数量。批量命令在此项失败或待复核时停止，后续操作不会执行。

## 从缝线控制上下两层

```json
{
  "kind":"ruffle_pair", "id":"frill", "parent":"skirt",
  "edge":"bottom", "count":24, "samples":576, "phase_deg":0,
  "upper":{"width_mm":12,"gather_ratio":3,"lift_mm":2.8},
  "lower":{"width_mm":22,"gather_ratio":2,"lift_mm":5}
}
```

父件必须先建好，可沿裙边或袖口使用。生成两个独立实体 `frill.upper` 和 `frill.lower`。主褶数、相位、路径和缝制面由两层共用。对其中一件执行 `reshape` 改这些字段时，另一件同步更新。任一层锁定或超出位移限制会中止整项提案。两层的长度、厚度、卷曲、褶深和细褶各自可调。

- `width_mm` 是沿布面展开的长度，`height_mm` 是布厚。`gather_mm` 控制根部细褶深度，`gather_ratio` 决定每个主褶内有多少细褶。抽褶需要每道细褶至少六段采样。
- 上层短于下层，两层起点留出布厚。缝口合格仍可能在自由端相交。用 `static_review.pairs` 逐对检查，也把每个部件和自身配对检查自交。袖口的体积用父件 `puff` 控制，别靠加厚荷叶边撑开袖子。
- 裙身 `wrap.waist` 的 `band` 是从顶端保留的平整比例，`width` 是从顶端到收褶结束的总比例。两者之间留足采样。`peak` 控制最蓬位置，`fullness_mm` 控制蓬量，`pinch_mm` 控制谷深。细谷比总体蓬量更早消退。腰带另建一片薄 `wrap`，可独立检查腰带是否移位。

## 外裙挡住外侧，靠近腿的一段仍露出

先移除前片确认后面是哪一层。直边旁边像折纸时，沿回折的横截面展开弯曲半径，保持纵向垂线。空间裁片 `panel` 支持 `returns: [{"rail":1,"span":0.85,"smooth":0.8,"tuck_mm":[-0.6,0.4]}]`。褶线从 0 编号，影响范围以相邻褶线的间距计。`tuck_mm` 同时移动腰端和下摆端的 X、Y，Z 保持原值。`mirror` 自动反向横移。开放片最外两条裁边保持原位，贴边过近时缩小范围。二维裁版 `cut` 不适用。

```json
{
  "op":"static_review", "rev":0, "views":["front"],
  "camera":{"size":[540,350],"center_mm":[0,0,758],"width_mm":665},
  "focus":["NX_Ruffles"], "hide":["NX_Train"], "mode":"material",
  "coverage":[
    {"target":["NX_Ruffles"],"cover":["NX_Train"],"line_px":[[127,144],[119,213]],"side":"left","band_px":24,"tolerance_px":2},
    {"target":["NX_Ruffles"],"cover":["NX_Train"],"line_px":[[412,144],[420,213]],"side":"right","band_px":24,"tolerance_px":2}
  ],
  "columns":["cutaway","candidate","coverage"], "out":"cover.png"
}
```

标线从上向下给出，像素原点在单格画面的左上角，扣除截图中的标题、其他列和缩放。多机位用 `view_index` 指定从 0 开始的机位。`side` 表示画面中应遮住的一侧。`band_px` 限定线两侧各自的检查距离，容差内不判漏遮。示例线用于守住现有边界，换造型时按用户标注重定。

在 `rows[].candidate.coverage` 里，青色是前片确实挡住的区域，红色 `leak_px` 是应挡却露出，橙色 `overcovered_px` 是应露却多盖。另有其他部件挡住时计入 `other_blocked_px`。没有足够的可见证据会返回 `insufficient`。结合 `edge_rms_px` 和最大偏移看裁边是否偏离标线。按网格深度判断，透纱的最终视觉效果仍需看材质图。

## 区分暗纹、几何与金属反光

`static_review.columns` 可以同机位排列 `unlit` 底色、`diffuse` 漫反射、`normals` 着色法线、`raking` 侧光材质。底色中已有的暗纹先查贴图、顶点色和透明叠层。换光后才出现的细条再查法线和粗糙度。只改金色时先保留原形、原色相和宝石，拿原光照对比微调结果。发饰月亮从侧面显扁时分别核对安装角、上下跨度和截面，别直接加厚。

`detail_check.surfaces` 每项指定 `part`，可加 `bounds_mm: [最小点,最大点]` 只看三角面中心落在框内的区域。默认统计最小角低于 5° 的细长三角形、相邻面夹角超过 55° 的边、退化面和自定义法线偏差。返回的面号与顶点号用于定位。裁边、接缝与刻意硬边也会触发，不能据此把整个部件自动磨平。

`kind: "hoop"` 使用中心线半径 `radius_mm` 与环丝直径 `wire_mm`，两者单位都是毫米。对导入的合并件，`detail_check.hoops` 可以在环身上指定 `seed_mm`。工具按最近表面取连通区域，测量时合并重合的 UV 分缝点。提供 `center_mm` 和 `normal` 可固定测量基准，缺少时根据选区估算并列在 `estimated` 中。`up` 决定哪一侧是上，需与法线不平行。检查命中距离和面数，确保未选到挂钩。四向截面取三角网格与测量平面的交线，能发现下半圈偏宽，不能证明全周都圆。低面数播放版的测量值不能直接代表 Blender 源件。

## 查局部密度和贴合

`detail_check` 读工程时给 `rev`，可选 `base`，Z 向上。也可以直接读两个自包含 GLB 或 VRM，给 `source` 和可选的 `base_source`，Y 向上。文件使用默认场景中无局部变换、无默认形态偏移、单实例单图元的索引三角网格。两种模式的长度均为毫米，不能把工程坐标直接套给文件。结果的 `candidate` 和 `baseline` 用相同规则，均不执行播放器贴合。

例如在同一高度比较右侧画面里的上臂，先把框放在单根手臂上。各文件的轴向、姿势和比例需事先一致。

```json
{
  "op":"detail_check","source":"candidate.glb","base_source":"base.glb",
  "sections":[{"part":"NX_Body","axis":"y","at_mm":1200,
               "bounds_mm":[[105,1198,-120],[254,1202,171]]}],
  "surfaces":[{"part":"NX_Body","bounds_mm":[[105,1190,-120],[254,1210,171]]}]
}
```

`sections` 用平面截三角形，按线段中点筛框。重合端点按百万分之一毫米归并。看 `segments`、`longest_mm`、`max_turn_deg` 和 `turn_at_mm`，再到白模核对折角。截线会切过三角形对角线，段数不能直接当作一圈的原始布线数。封闭单层截面应有零个 `open_ends` 和 `branches`。窗口裁断或拼接多层时，先看选区。

同一网格内可用 `groups` 给分区起临时名称。读取图元的 `extras.partRanges`，旧文件也支持 `atelierRanges`。每段为左闭右开的顶点区间。按记录顺序从零指定 `index`，省略表示合并该名下所有段。只取三点都在同一段的面。用[播放版本对比](studio/README.md#换版前对比)查实际名称。分区测得的顶点和面编号属于取出的局部网格。

```json
{
  "op":"detail_check","source":"candidate.glb",
  "groups":{
    "ring":{"mesh":"NX_Shoes","group":"garter-loop","index":0},
    "stocking":{"mesh":"NX_Hosiery","group":"stripe"}
  },
  "surfaces":[{"part":"ring"}],
  "contacts":[{"part":"ring","against":"stocking","anchor_mm":0.5,
               "bounds_mm":[[47,725,130],[85,734,166]],
               "against_bounds_mm":[[12,688,81],[105,776,170]]}]
}
```

两侧各选中心在框内的面，省略框就用整个部件。文件内两者须共用蒙皮空间。`pairs` 数相交三角面对。另从选区顶点、边中点和面心采样到承托面，返回 `min_mm`、`median_mm`、`p95_mm`、`max_mm` 和对应点。用 `anchor_mm` 检查扣座至少有一处够近，或用 `max_gap_mm` 限整段的最大间隙。两条规则可各自加 `min_gap_mm`。有相交或超过指定范围时 `passed` 为假，没给阈值时为 null。默认是无符号距离，朝向可靠时可加 `outside:true` 检查最近三角面的背侧，容差 0.002 毫米。采样不能证明连续表面的处处间隙，装回后要复看侧面和动作。

`surfaces` 有对应属性时还给出第一套 UV 的不同坐标数量 `unique_uv`、跨度 `uv_span` 和顶点 RGB 的范围与均值 `vertex_rgb`。只有一个 UV 点时，先查采样色、顶点色和播放端反射。这里不含灯光、贴图像素或着色器的最终颜色。

## 只合并认可的改动

```json
{
  "op":"compose", "base":4, "protect":["hair","mouth"],
  "picks":[
    {"rev":1,"part":"ring","geometry":true},
    {"rev":2,"part":"ring","material":["color","roughness"]},
    {"rev":3,"part":"face","style":["eyes.roundness"]}
  ]
}
```

修订号属于同一 Form3D 工程，可以来自不同分支。上例在 r4 上按来源取回形状、材质字段和表情子项，未选的内容沿用 r4。形状要求对应的拓扑、源映射、绑定和依赖兼容。同步的褶边不能只回退其中一层的相位。材质字段取自 `design.materials`，支持颜色、金属度、粗糙度、透明模式、裁切阈值、双面和描边。原始贴图、UV 和分区不会随之复制。来源没有的覆盖字段会恢复到默认值。

结果中的 `changes.materials` 给出实际变更的材质字段。只改材质时，顶点改动列表可以为空。重复选择同一字段、改受保护件、使用不相容形体都应先解决冲突。新修订只供预览。确认后才用 `apply` 和当前 `if_rev` 更新工程，播放版另行管理。

若用户明确要求整件恢复且拓扑和依赖相容，使用 `{"rev":0,"part":"bow","whole":true}`。此时连同该部件的外观、UV、权重、内嵌纹理和已登记的材质映射一起取回，不带回其他部件、全局参考、动作或未登记的外部文件。不能对同一件同时选择整件与单项。不能按名称直接替换刚重拓扑的衣片。

`{"op":"diff","base":0,"previous":1,"rev":2}` 把固定起点、上一版和本版一起比较。省略 `previous` 仍可从 `channels` 读取相对起点的实际变化。有上一版时，`by_part` 对每个部件给出 `versus_base`、`versus_previous` 和下列状态。

| 状态 | 当前部件数据 |
| --- | --- |
| `matches_base` | 与起点相同，与上一版不同 |
| `matches_previous` | 与上一版相同，与起点不同 |
| `unchanged` | 三版一致 |
| `changed` | 与另两版均有差别 |

数据一致不代表用户已经采用。报告只有 `origin` 变化时先查构造记录。若只改材质，不要根据顶点数量或灰模断言变得更像。
