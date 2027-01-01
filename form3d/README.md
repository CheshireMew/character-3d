# Form3D

**[结构建模](MODELING.md)**　0.17.0 支持发束跨视图配对、整头发流联合拟合和分层发型。通过 `build.modeling` 或 MCP 2.12.0 的 `form3d_model_edit` 调用。工作台「结构」可调整发型分组和自动造型层数。可从[通用头部与发型示例](examples/modeling.json)开始。

**[通用曲面雕刻](RELIEF.md)**　从 Blender 或 GLB 网格提取局部曲线和截面，按原画多视图调整。支持镜像、保护区和独立图层，可另存为带可调修改器的 Blender 文件。

**[局部原画校准](RELIEF.md#固定原画与保护投影)**　同一组锚点和排除区可用于测量与修形。对完成叠加和镜像后的几何检查指定视角，试色可限定对象。见[白发骑士正面对照示例](examples/knight-front.json)。

**可视化捏人**　双击 [Designer.cmd](Designer.cmd) 或把已有的 `.f3d` 工程拖到启动器上。支持捏脸、量体、局部修形、发束绘制、换装、贴图绘画、姿势与关键帧。可导出 GLB，两套全身模板也可导出 VRM 1.0。[操作和外部 Agent 接口](DESIGNER.md) · [逐项研究与实现对照](research/editor.md)。

**新角色用[自动建模](WORKFLOW.md)。** 把部件、参考图和交付要求放进一份角色资料，在 character-3d 根目录运行下面的命令。[示例](examples/automatic.json)复用本机的 Siroino 身体和 Victoria 头部，另建服装、滚边与胸针。默认生成工程、四视角预览并在内存里导出和回读 GLB。资料里提供新的 `out` 文件名即可同时保存 GLB。

```powershell
& D:/Tools/Python310/python.exe -X utf8 -B -m form3d --db Mira.f3d --file form3d/examples/automatic.json
```

0.15.0 的 [live_fit 联合检查与交付](PLAYBACK-FIT.md#一起交付贴合规则和衣层)可以把局部贴合和衣层规则写入同一份 GLB 或 VRM。按部件对比较初始绑定和动态修正，支持自交、长摆分段跟随与可选的逐面精修。见[夜希完整材质压力测试](PLAYBACK-FIT.md#连续压力测试)。

[整体验证](INTEGRATION.md)涵盖多视角拟合、参数身体和口腔、穿衣后的动作检查、播放端物理复核、按机位减面、贴图烘焙与 Blender 对照。可直接运行[整身样件](examples/body-review.json)。

0.13.0 支持 [GLB 和 VRM 1.0 完整材质连续播放与测速](PLAYBACK-FIT.md#完整材质连续播放)。[动态贴合](MOTION.md#跨动作实时贴合)按模型绑定一次，播放器会根据当前骨骼和表情计算眉毛、上睫毛、袖子等部件的位置。换动作无需重新采样。夜希示例分别适用于 [Blender](examples/nyxie-live-fit.json)、[GLB](examples/nyxie-playback-glb.json) 和 [VRM](examples/nyxie-playback-vrm.json)。

供外部 Agent 调用的本地三维建模引擎。可以从截面、实体脚本、已有网格或角色快照开始建模，按部件合并并恢复。发型配方、发束编辑、约束检查和 Blender 输出均可在同一个 Form3D 任务中完成。工程独立保存，原始输入不改写。

[角色建模与播放检查](CHARACTER.md) · [参数建模、选型与回写](AUTHORING.md) · [夜希静态分层审查](NYXIE.md) · [服装、五金与五官返修](REFINEMENT.md) · [详细研发计划](PLAN.md) · [源码复用清单](SOURCES.md) · [可运行示例](examples/)

**新角色先评估已有模型。** 在 `sources` 里用 `kind: "base"` 配合 `version` 或 `select` 复用合适的身体、头部、骨架和服装。若需要单独研究搭配，`base_inspect`、`base_select` 与 `base_compare` 可供查询和对照。见[底模选用、换头、调形与回写](BASES.md)。

返修已有角色时，先用[夜希分层审查](NYXIE.md)区分脸颊、耳朵和遮挡的头发，再用[局部修形](examples/local-section-fit.json)试改指定高度，检查其他部位是否保持原样。这两个示例读取 Studio 登记的夜希 `Fusion10-Lite-R1`。没有角色文件也可以运行[闭环褶边示例](examples/closed-ruffle.json)，从两个角度检查裙身与花边的连接。下文有固定旧版本的发型研究记录，仅用于复现当时的数据。

从原画量取数据后，用 `profile` 分开调整宽度、前后深度、眼周弧度与鼻唇侧线。用 `wrap` 建有厚度的衣片，`drape` 把平面饰件贴到曲面。用 `variants` 在同一组相机下比较多个独立方案。可从[眼睛](examples/eye-design.json)或[衣装](examples/garment.json)开始。静态网格和部分线性蒙皮对象可从 Blender 读取姿势，编辑后另存为可关闭的形态键。

要从检查进入修改，见[从原画和线稿到静态候选](fitting/README.md)。`reference_read` 检查生成线稿，`structure_fit` 求解并比较不同强度，`structure_audit` 复查其他机位和登记问题，`material_reel` 用移动光源查看实际网格。在当前角色通过独立静态复审后再做动作。

## 在同一工程里制作发型

[直接在模型上标记和试调发束](HAIR.md#不用-blender-也能指明要改哪一束)。用 `hair_workbench` 导出可旋转的离线页面，在三视图中认出同一组发尖，用 `hair_contact` 核对两束在同一高度是否接触，再用 `hair_feedback` 读回选点和试调量。只读回意见不会改变当前模型。

要独立验证发束造型，可用 [HairMesh 示例](examples/hairmesh.json)直接从配方建立曲线，检查插件网格，并从相同机位输出灰模和上色版。插件按请求加载，详见[从独立配方检查发束](HAIR.md#从独立配方检查发束)。要检查半透明袖纱和上下两层褶边，用[灯笼袖样件](examples/puff-sleeve.json)和[衣片参数说明](CHARACTER.md#灯笼袖与褶边)。

新角色直接把 `kind: "hair"` 和头部、身体等其他来源一起放入 `sources`。配方可以是内联对象、JSON 文件或已有版本。Form3D 把配方和网格保存在同一份 `.f3d` 里，后续使用工程自身的版本号。无需先建独立发型项目或启动其他命令行。

在仓库根目录运行[单次建模示例](examples/hair.json)。它读取分叉配方，修改左侧主束，联动末梢，应用并检查修改后的版本。省略 `--db` 时可在内存里试跑。

```powershell
& D:/Tools/Python310/python.exe -X utf8 -B -m form3d --db hairstyle.f3d --file form3d/examples/hair.json
```

在同一任务数组末尾加入 `{"op":"hair_build","mode":"solid","out":"hairstyle.blend"}` 就能直接生成 Blender 发型工程。也可用 `hair_preview` 渲染发型，或用普通的 `render` 查看整个 Form3D 场景。发型输出使用配方内关联的头模与配饰，其他 Form3D 部件用整场景的导出命令。上述输出文件需使用新名称。

### 导入旧发型

旧 HairLab 修订和提案可以[作为来源](#发型来源)读入新工程，也可以通过 `hair_add` 加到已有角色上。旧文件只读，原始 `revision` 只在导入时用于选择来源。导入后用同一套 `rev`、`apply`、`diff` 和 `restore` 管理角色与发型。

[发型模块说明](HAIR.md)包含配方、绑定、线稿、求解与 Blender 微调示例。`schema.commands` 列出操作字段。`{"op":"hair","action":"schema"}` 返回配方参数。`python -m form3d hair --db hairstyle.f3d check` 是同一工程检查操作的简写。

## 从分区线稿生成发线和发片

已有分区和边界时，按[发线与发片示例](HAIR-LINES.md#从分区线稿生成发线和发片)沿线描摹，检查共边、发根与遮挡。指定 HairDeck、看已有主线或比较三阶段时，走[原生发片与主发线](HAIR-LINES.md#原生发片与主发线)。

## 从五视图重画二维头发

按[五视图命令](HAIR-LINES.md#从五视图重画二维头发)从原稿提取线条、重画和检查。

### 跨视角认束与遮挡补线

见[多视图配对与补线](HAIR-LINES.md#跨视角认束与遮挡补线)。

### 判断同束、分叉和遮挡

见[发束关系与判定依据](HAIR-LINES.md#判断同束分叉和遮挡)。

### 从主线和宽度重建每束的左右边界

见[双边界重绘和独立宽度表](HAIR-LINES.md#只用主线与宽度重建边界)。

## 夜希五视图三维重建

在 character-3d 根目录运行 `python -X utf8 -B -m form3d --file form3d/examples/nyxie-internal.json`。重跑时在[原画与两版模型对比配置](examples/nyxie-internal.json)中为 `out` 选一个新目录。依赖见 [requirements.txt](requirements.txt)，其中 Clarabel 用于联合求解。

`hair_reconstruct` 只读 `source` 下的跨视角对应表、分叉树、宽度表和双边界数据。指定 `previous` 后固定上一版的发束编号、对应关系、镜像和父子关系，重新求解全部三维形状。旧 GLB 仅用于测量，旧对比图右栏用于三栏对照。没有旧版时可用[双栏配置](examples/nyxie-reconstruction.json)，此时从二维对应表建立发束集合，数量可能不同。

每台正交相机的四个参数依次为水平转角（度）、头部中心在图中的横坐标、纵坐标（像素）和每毫米像素数。`head` 提供面部、耳朵和衣领，排除旧头发，再生成底发和月饰。对比图左栏优先使用 `artwork` 按视角指定的五张原画，省略时读取 `references` 目录中的线稿。拟合目标仍来自原画上标注的发束。

默认 `overlap: "internal"`。主视角确定发束走向，其他视角补充深度。求解时为分叉根部留出连接空间，保留原稿中已确认遮挡顺序的两束之间的间距。其他发束允许局部共用一部分厚度，随后分两步恢复线稿位置和弯曲。遇到外露交叉时优先限制冲突区段的位移。需要完全分开的实体时使用 [严格模式](examples/nyxie-curves.json) 的 `overlap: "strict"`。

按 GLB 导出精度检查静态网格。单束自交、发束与头模、底发、耳朵、服装、饰品等表面相交都会阻止导出。内部模式对两束相交的线段检查端点和内部采样点，从五个相机方向、对应的左右反向角度和头顶观察，每个采样点前方都要有至少 0.25 毫米的头发遮挡。无法确认的交点按外露处理。`summary.internal_lock_pairs` 记录允许交叠的发束对，`blocked_intersections` 记录不允许的发束交叉。采样只针对这些静态视角，不能保证运动时或任意相机下都看不到交叠。

打开 `index.html` 可切换五个视角，滑动比较原稿与新版或上一版与新版。`Nyxie.glb` 是静态模型，通用查看器的高光与描边可能和 Form3D 渲染不同。`Nyxie-3D.json` 中的 `comparison` 从两版实际网格重新计算，成对数值按上一版、新版排列。每束在主要视图中沿弧长等分为 16 段，比较相邻段转角，排除没有独立原稿的镜像束。`max_turn_deg` 三项依次为原稿、上一版、新版。位置误差统计使用各视角所有已对应的主线。遮挡检查中的 `no_overlap` 表示标注附近两束投影没有重叠，`unresolved` 表示缺少对应关系。

### 复查五视图里的遮挡

在 Skill 根目录运行以下命令可只读复查已有的 `form3d.hair-reconstruction.1` 目录。只需要原始的 `Nyxie.glb` 和 `Nyxie-3D.json`。加 `"details":true` 取逐点记录。若要交互定位，加 `"preview":"新路径.html"`，它引用原目录的五张对照图，不复制图片、不覆盖原页面。静态分缝方案和普通角色工程有各自的输入格式。

```powershell
'{"op":"hair_reconstruction_review","source":"artifacts/.temp/form3d/nyxie-curves"}' | python -X utf8 -B -m form3d
```

新一轮五视图 `hair_reconstruct` 自动返回 `review` 并在对比页加入标记选择器。先看完整画面，再选需核对的关系，同一个圈标出各列相同的位置，可同时放大。三种测量各有含义。

| 结果 | 怎样读 |
| --- | --- |
| `crossings.pair.matched` | 与原有两束检查相同，在原点周围 14 毫米内每隔 1 毫米采样，取最近至多 9 个共同命中位置，看前后深度差中位数 |
| `crossings.matched_any_sample` | 上项中至少一个采样点同时命中两者，且整头最前面确实是预期上束。可能偏离标记位置 |
| `crossings.at_mark` | 在原标记位置查全部实体。预期上束在最前且下束也被射线命中为 `visible`。单独列出第三者遮挡、顺序反转、等深、未同时命中、对应未定。`matched_at_mark` 是原两束检查和原点检查都成立的数量 |

只读复查重新向 GLB 投射视线。覆盖、转角及主线偏差取重建时的记录，优先使用同一冻结输入下的 `comparison`，不要相减两次各自记录的旧误差。若原记录的 `previous` 目录可读，核对机位、发束映射和标记后复测旧模型，列出新增和失去的可见关系。旧目录不可用时返回 `previous_unavailable`。`crown.base_only` 是只靠底发覆盖的射线数。`worse_peaks_deg` 列出比旧版更尖、且比线稿最大转角大 15° 以上的发束，数值顺序为线稿、旧版、新版。

`state: "review"` 表示存在待查看的偏差，批量命令会在该步完成后暂停。单条命令的 `ok` 只表示执行成功。`measured` 也不表示美术验收通过。射线只检查静态实体，不能证明画出来的边、材质、运动和所有角度都成立。

## 角色演播室

在 Windows 上双击 [Studio.cmd](Studio.cmd)，打开 [本机演播室](http://127.0.0.1:8420/)。默认角色为夜希。可在界面切换有声表演、预览动作、修改镜头和导出视频。外部程序可以调用 `python -m form3d studio` 或现有 JSON 会话里的 `studio_*` 命令。

已有 Blender 母版可用 `studio build` 生成播放版。对于可回写的快照工程，`studio sync` 将当前确认的修订写入新母版，重开检查后再生成播放版。详见[命令与角色兼容范围](studio/README.md)。

## 在这台 Windows 机器上运行

从 character-3d 根目录启动。当前机器用 `D:\Tools\Python310\python.exe`，需要 [requirements.txt](requirements.txt) 中的库。渲染需要支持 OpenGL 3.3 的驱动。几何操作不用打开窗口。读写 .blend 需要 Blender，路径从 `local.json` 或 PATH 读取。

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

`build` 按步骤提交。如果后续步骤失败，`error.partial=true` 表示已经写入修订。用 `build_status` 和返回的 `run` 查看 `commits`、失败步骤 `stage` 和最后提交的 `rev`。进程意外中断时，已提交的步骤仍能从 `state=incomplete` 的记录中查到。先核对 `current`，再按需要修正失败步骤。直接提交 `resume` 可从已保存的修订继续检查，预览失败时使用 `preview.resume`。恢复请求保留原来的编辑范围、保护范围和自动修复设置，不会重放造型修改或写入原输出路径。未完成的建模步骤和输出目标需要重新指定。

```python
from form3d.session import Session

with Session("scene.f3d") as engine:
    info = engine.call({"op": "inspect"})
    if info["ok"]:
        print(info["head"], [p["id"] for p in info["parts"]])
```

| 操作 | 字段与含义 |
|---|---|
| `build`（默认） | 用角色资料新建工程，或从现有修订继续。自动装配、检查、试修、复查、预览和交付检查。数组遇到 `review`、`pending` 或 `fail` 会停止后续操作 |
| `build_status` | 查看最近一次建模结论与证据，可传 `run` 读取历史。核对 `current` 判断是否仍适用于当前修订 |
| `schema` | 查看 `commands`、`workflow`、`source_fields`、`design` 和 `edits`。字段清单由当前引擎返回 |
| `create` | `sources` 是输入数组，可选 `rig`、`chains`。建立第 0 版，工程路径不能已经存在 |
| `base_select` / `base_inspect` | 按部件、能力和比例列出候选与排除原因，或读取指定母版及自有 .blend 的实际网格、骨架和有效形态键 |
| `base_compare` | 从 `sources` 和 `shots` 生成 PNG。可固定相机，同一身体上比较不同头模的转头、闭眼和侧面。无需建工程 |
| `propose` 中的 `base_fit` | 用调形键修改体型，默认带动同一来源的配套衣物。用 `character_review` 的 `baseline` 区分已有拉伸和本次新增问题 |
| `sections` | 按 `z_mm` 切开指定部件或分区，测量几何宽深和转角。可用 `axis`、`window_mm` 排除耳朵等干扰 |
| `propose` 中的 `section_fit` | 只沿指定轴修改局部截面，保护中间区域和高度范围外的表面，返回实测位置和残差 |
| `static_review` | 同机位对比 `base` 和 `rev`，通过 `columns` 选原画、着色、白模、透明线稿叠图与分层结果，按需输出 `out` 对比图 |
| `review_open` / `review_queue` | 按 `title`、`parts` 登记问题。按原始顺序查询待改、待审及版本过期的记录 |
| `review_verdict` | 外部审查者提交 `task`、`round`、`rev`、`reviewer`、`verdict`、`note`，返修改回原任务 |
| `character` | 查角色分组、参考与修订，可按母版或 GLB 三角面定位部件和发束 |
| `fit_reference` | 从登记的标记、轮廓或法线生成有限位移的提案，保留未参与拟合的角度供检查 |
| `character_review` | 查看参考偏差、UV、共用图集、表情、姿势、接缝和接触。动作的 timing 可检查循环、根位移与支撑点 |
| `rig_export` / `rig_check` | 导出或回读 GLB，检查材质、骨架、形变、动画及减面轮廓。省略 out 在内存试跑。详见[角色示例](examples/character.json) |
| `vrm_check` | [冷启动回放 VRM 1.0](MOTION.md#检查-vrm-成品)，检查表情位移、复位和弹簧漂移，按需比较优化前后的功能与体积 |
| `capture` | 在后台读取 Blender 快照。可选 frames 一次采集多个姿势、uv 保留参考帧的面角 UV |
| `pose_scan` | 试算指定部件的间距修正或表面跟随，定位首次与最大修正，按需在同一机位查看前后效果 |
| `live_fit` | 为 Blender、GLB 或 VRM 配置定向避让、沿法线避让或固定三角面附着。独立播放另支持关节避让、衣层碰撞和按组验收。默认内存验证，提供 out 另存并重开验证 |
| `writeback` | 还原网格局部位移，另存并重开新的 .blend。传 follow 时生成可关闭的多帧修正并逐个采样帧验证 |
| `variants` | 在 base 上比较 choices 中的 edits 或已有 rev。views 共用取景尺度，返回各候选所在列、修订号和被拒原因 |
| `rims` | 返回 processed 裁切后留下的边界，在所选修订中按顺序给出顶点和三维位置 |
| `inspect` | 按 `rev` 和 `only` 查询部件、来源、范围和锁定状态。读取默认当前版本 |
| `probe` | `camera` 与 `pixel:[x,y]`，返回最前表面和各层命中，包括部件、面、顶点、重心坐标和毫米位置 |
| `measure` | `part`、`against`、可选 `view`，报告前后间距、被挡住的采样点数和最差位置 |
| `propose` | `base`、`edits`、可选 `label`。提案返回 `rev` 供继续修改或预览，不自动启用 |
| `hair_add`、`hair_bind` | 前者从 `base` 给现有工程添加 `source`，后者用曲线、网格或 NPZ 采样新建绑定工程 |
| `hair_recipe`、`hair_solve`、`hair_fit_head` | 从 `base` 改配方、局部平滑或适配头模，结果保存为工程提案 |
| `hair_analyze_head`、`hair_trace`、`hair_atlas` | 测量头部、提取原画走向或编译多视图线稿 |
| `hair` | 查询配方参数、读取旧设计，兼容原有 `action` 写法，字段见 `schema.hair.actions` |
| `hair_inspect`、`hair_check` | 检查工程发束和配方约束，可给 `lock` 或 `full:true`。检查结论看 `passed` 和 `issues` |
| `hair_sheet` | 给出 `lock` 的导向线和截面数据，可用 `out` 输出 HTML |
| `hair_preview`、`hair_build` | 从当前或指定的 `rev` 生成 PNG 或 .blend。可指定 `only`、`mode` 和 `blender` |
| `hair_probe`、`hair_blender_audit` | 在 Blender 输出模型上拾取发束或检查三角面接触 |
| `hair_edit` | 从 `base` 求解一组发束修改 `edits`，返回联动范围、约束、曲线警报与相交变化 |
| `hair_lines` | 读取 `plan`，从发根和发长解算自然垂落、梳理、卷曲三个阶段，写入 `out` 指定的 .npz 和同名离线预览 |
| `hair_relations` | 按材料位置区分融合、贴合和分离。传 `only` 两个部件名可查看分段，`details:true` 可列出全发型问题位置 |
| `hair_groom` | 从 `base` 整理整个导入发型，返回提案、前后冲突统计、形状变化和配方检查结果 |
| `hair_volume` | 只读测量 `rev` 相对 `reference` 的整体体积、外表面变化、头皮覆盖和转角变化 |
| `hair_crown` | 在 `base` 的独立发束上平滑头顶，以 `reference` 为弧面参照，返回可恢复的提案 |
| `hair_contour` | 把参考弧面分配给独立截面，拟合每个轮廓点的高度和相邻发束的侧边宽度。保留材料导向线和网格拓扑 |
| `hair_flow` | 从背面线稿和指定版本重建外层发型，返回工程提案。指定 `out` 时仅导出配方 |
| `hair_fork` | 从母束分出可扭转、可联动的子束，返回工程提案。指定 `out` 时仅导出配方 |
| `hair_flow_check` | 按线稿逐处复查当前网格的遮挡顺序、局部间距和可见性 |
| `hair_seams` | 只读测量 `rev` 头顶相邻主发束的高度差和明暗过渡。比较多版时使用相同的 `reference`、`radius_mm` |
| `hair_audit` | 比较 `base` 和 `rev` 的整个导入发型，可用 `details:true` 列出每对相交和定位点 |
| `hair_section` | 在 `center_mm` 的高度横切 `only` 中的两束头发，省略 `only` 可看整头和配方中的头模。支持 `middle` 中间版。红色表示截面相交，包含允许融合的区域 |
| `hair_export` | 把 `rev` 导出到新的发型配方文件 `out`，包含最终造型层，仍可重新导入 |
| `render` | `out` 是新 PNG 路径，`camera`、`mode`、`rev`、`only` 可选 |
| `compare` | 相比 render 多传 `base`，左边为 base，右边为 rev。可用 `middle` 插入中间版。拾取时先扣除相应的 `middle_offset_px` 或 `right_offset_px` |
| `diff` | `base` 与 `rev` 比较实际变化的部件、顶点数、最大和分轴位移 |
| `merge` | `left` 和 `right` 指定同基线提案，返回新的合并提案。写入重叠或读写关联会报冲突 |
| `apply` | `rev` 为提案，`if_rev` 必须等于当前版本和提案基线。连续的多轮提案须沿父子关系依次应用 |
| `restore` | `rev` 为历史目标，`if_rev` 校验当前版本。恢复产生新的当前版本 |
| `history` | 返回版本来源、修改记录和已启用版本的顺序 |
| `export` | `out` 为新 OBJ 文件，可选 `only` 和 `rev`。写入几何、对象名和已设置的顶点法线，毫米单位 |

### 几何输入

详见[新增几何来源](AUTHORING.md)。profile、panel、wrap、drape 的参数可在 propose 中用 reshape 修改。field 用连续距离场做实体。processed 只在创建新静态网格时执行局部加密和裁切。style 修改独立绘制样式。

所有长度按毫米，Z 向上，正面相机位于负 Y 一侧。一个工程的各来源应已在同一坐标系下。`id` 是唯一部件名。`locked:true` 允许读、禁止移动。`color` 用十六进制 RGB。

```json
{"op":"create","sources":[
  {"kind":"loft","id":"base","sections":[[0,0,0,10,8],[3,0,0,9,7]],"sides":32},
  {"kind":"mesh","id":"reference","vertices":[[0,0,0],[4,0,0],[0,0,4]],"triangles":[[0,1,2]],"locked":true}
]}
```

截面字段依次为高度、中心 X、中心 Y、两个方向的半径，以及可选的绕 Z 旋转角度。相邻截面通过三角形连接。`file` 接受 OBJ、STL、PLY、OFF，需传 `path`、`id`、每单位对应的 `scale_mm`。`sculta` 接受脚本 `code` 与实体名 `part`。这些入口不保留材质网络和绑定。

### 发型来源

从下列两种方式中选择一个放进 `sources` 数组。也可以用 `path` 读取完整修订文件，旧的 `kind: "hairlab"` 继续兼容。`change` 可传入 JSON 合并补丁或文件名，只在创建场景时应用。按项目读取时可指定 `plan`，省略 `revision` 会读取最新版本。

```json
{"kind":"hair","recipe":"form3d/examples/hair/fork.json"}
```

```json
{"kind":"hair","project":"hair-studio","design":"midnight","revision":3,"only":["F01"]}
```

`only` 此处填原始发束名。生成后用 `hair.F01` 查询。使用缺少头部信息的配方时，`head_from` 可指向带头模、眼部标记的发型修订。导入会保留导向线、截面、父子关系及原配方。整头检查请省略 `only`，未导入的束不参与网格检查和联动。多个发型源用 `inspect` 返回的 `origin.collection` 区分。旧工程若只保留了网格，请从原配方新建工程。

`hair_inspect`、`hair_sheet` 等操作的 `lock` 与 `only` 也使用原始发束名。只导入一部分时，输出默认只生成已导入的束，配方约束仍检查整个设计，返回 `check_scope: "full_design"`。需要比较工程中的实体相交时用 `hair_audit`。

### 编辑发型

从仓库根目录复现 [旧版夜希发型实验](examples/nyxie-hair.json)。示例在同一个基线上分别做整头外扩与局部联动，输出文件使用新路径。只需本地 midnight 第 3 个修订，无需 Blender 或脸部快照。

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

默认先按配方的交叠规则调整前后顺序，`weave:false` 可关闭自动调整。无论是否调整，都会重新检查配方的硬约束。普通网格笔刷不直接修改带导向线的发束。工程把导向线与顶点放在同一修订中，恢复时一起还原。导出后的 `styled_guides` 在发型模块完成程序造型后、检查约束前生效。若上游重建改变了原始导向线或滚转，会提示重新造型，避免把旧结果悄悄套到新形状上。

**如何看穿模结果**　`contacts:"report"` 保留用于诊断的提案。`protect` 在出现新相交对、旧对的最大采样侵入加深超过 `threshold_mm`（默认 0.5 mm）或新头皮侵入时拒绝保存。`resolve` 会先根据接触位置带动未编辑的邻束，最多传播三轮，然后执行同样的检查。两束都被指定移动时不会放弃用户指定的目标。失败不写入修订。

网格检查先筛选截面段包围盒，再双向检查闭合网格内的顶点与到最近三角面的距离。没有内部顶点的候选还会用网格边检查穿面。仅边穿面时报告 `edge_only`，不推断侵入深度。分叉和设计上的叠层也计入相交对。新增、消失、加深和减轻分别看 `new/removed/deeper/shallower`。每对的 `point_mm` 可直接传给 `hair_section`。一对发束的峰值不变，局部也可能变差，因此另报同一源顶点与对方发束之间的 `worsened_samples` 和 `hotspots`。头皮使用头模的径向采样面。只检查导入发束之间的静态几何，未覆盖单束自穿、连续运动和其他模型。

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

[夜希整头整理示例](examples/nyxie-groom.json) 接着上面 `nyxie-hair.json` 的局部联动结果运行，输出背面和三个真实横截面的前后对比，以及可重新导入的发型配方。示例工程的第 2、3 版对应夜希工作工程的第 4、5 版，示例保留为提案。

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

这些是可检查的几何启发式规则。局部艺术意图可用 `rules` 指明。可选的 `range` 只约束 `part` 的弧长区间。优先级从高到低依次是显式规则、配方交叠规则、默认判断。配方约束在提交前还会独立复查。

```json
{"op":"hair_groom","base":4,"gap_mm":0.38,"limit_mm":22,
 "rules":[{"part":"hair.C.L2.fine","other":"hair.C.L2","range":[0,0.12],"mode":"merge"}]}
```

`gap_mm` 是分离时的目标间距，`limit_mm` 是单个表面顶点相对基线的硬位移上限。未开启体积保护且无冲突时返回 `unchanged:true`。成功的提案可继续比较、导出或用 `apply` 启用。整头求解只对同一来源中已导入的发束生效。用完整配方导入以覆盖所有关系。

整理保持导向线、裁切长度、滚转及网格拓扑，在每站的局部坐标中另存两个中心偏移、左右半宽及厚度修正。宽度与厚度各至少保留原值的 36%。先共同求解平滑截面及层序，再处理横穿与分叉脱离，最后尝试平滑表面并恢复厚度。检查不通过的提案不会写入工程。导出文档的 `styled_guides` 含有 `fit_layer` 和截面基准，重新导入可恢复同一形状。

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

`radius_mm` 指参考弧面的平滑尺度。`normal_strength` 在 0 到 1 之间，控制相邻发束对齐光照方向的程度，设为 0 可只调整实体形状。`limit_mm` 限制相对基线的表面位移。自定义法线与发束一起保存在工程、发束实体和 OBJ 中。再改一束的形状时，会让该束恢复几何法线。用 `diff` 的 `normals` 查看法线变化，可再次运行平滑操作。

```json
{"op":"hair_seams","rev":7,"reference":4,"radius_mm":10}
```

`mean_step_mm` 是头顶两个相邻方向分别命中不同主发束时，到头模中心的距离差绝对值的平均数。`p90_step_mm` 是同一指标的第 90 百分位。`seams` 统计交界采样次数，同一对发束可能被命中多次。各版使用同一参考区域，实际命中位置随几何改变。该指标反映局部台阶，不能当作两束之间的最短距离。`mean_normal_deg` 单独报告这些点的着色法线夹角，受 `normal_strength` 影响。穿插检查始终使用实体网格。

直接生成的融合网格先按[生成模型精修](../references/generated-models.md)定位毛刺和台阶。

### 按整体曲面设计发束截面

在已完成穿插整理的版本上调用 `hair_contour`。夜希工作工程从第 7 版出发，以第 4 版为造型参考。示例工程接续 [nyxie-crown.json](examples/nyxie-crown.json) 后运行 [nyxie-contour.json](examples/nyxie-contour.json)，对应版本为 5 和 2。

```json
{"op":"hair_contour","base":7,"reference":4,"radius_mm":10,"normal_strength":0.77,"limit_mm":9}
```

引擎从头顶外部向内采样，把弧面目标分配给实际命中的发束。它可以分别调节每个截面的上缘和下缘，在弧面上找出相对的两条侧边，按空间余量分配宽度。每个点都留在原来的截面平面内，发束的根部、导向线和尖端不随曲面改写。细发穿出的位置会保留让路空间。局部高度保存在 `styled_guides` 的 `contour` 中，以毫米记录每个采样点相对原截面的厚度方向偏移。修改导向线时，这组偏移跟随截面的局部坐标系移动。

命令继承基线的接触规则，限制新增搭接，检查截面厚度、分叉连接、网格翻面、分离面、头皮覆盖和总体积。交界平均落差必须降低，第 90 百分位不能变差。检查失败不会新增版本。成功后可用 `hair_section` 横切两束头发，紫色和金色表示独立网格，红色表示两束在这一高度的重叠。体积、覆盖和接触检查沿用静态模型的范围。

### 从背面线稿重建发束

`hair_flow` 读取 发型图集 的 B 视图。请在 [发束设计文件](examples/nyxie-flow-plan.json) 中指定哪些原有发束保留、哪些裁短，以及新发束的路径、宽厚和收尖方式。夜希的 B04 和 B05 各自沿 B14 和 B15 的线条收尾。B07 与 B09 是独立的宽束，交叉处由 B09 压在上方。

在 `character-3d` 根目录可用以下请求从原工程的第 8 版生成提案。发束数量可以变化。用返回的 `rev` 查看结果，通过 `apply` 应用。需要向其他工程传递造型时才指定 `out` 导出 JSON。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie.f3d --file form3d/examples/nyxie-flow.json
```

`origin_px` 是头部中心在背面图上的位置，`px_per_mm` 分别标定水平、竖直比例。`path` 可以引用线稿编号、截取一段可见控制点（如 `B04/1:6` 取第 2 到第 6 点），或用图上坐标补足遮挡区。深度来自头部横截面半径表 `meridian_mm` 或逐束指定的 `depth`。仅凭一张背面线稿无法唯一确定深度。设计文件中的 `lift_axis` 控制三轴避让权重，`profile` 给出相对弧长和宽度系数。每束独立计算截面和法线。

`map` 记录线稿编号和模型发束的对应关系。生成器先铺下层，再按明确标注的前后顺序安排上层，无标注时沿用设计文件中的顺序。遇到循环需要拆分相应发束。每处检查在标注点附近的 `search_mm` 半径内发射背面正交射线。两束必须有投影重叠，上束背面到下束正面的间距在重叠采样处均为正，并且上束至少在一处能被整头视图看到。没有前后标注的接触单独计数。全头穿插和头皮覆盖另用三维网格检查。

`custom` 配方用 `sampled` 逐站保存 XYZ、左右半宽、厚度和滚转角，保留原有分支关系与截面修正。编辑后可以在同一工程上再次执行以下只读请求。它需要原线稿和设计文件，只复核标注处的顺序，整头穿插请用 `hair_relations`。

```json
{"op":"hair_flow_check","atlas":"artifacts/hair-studio/hair/midnight/Nyxie-Atlas.json","plan":"form3d/examples/nyxie-flow-plan.json"}
```

### 发根贴合和内卷

[夜希第 10 版设计](examples/nyxie-flow-v10-plan.json) 仍从原工程的第 8 版保留前发和支撑层。先把原来的内层发尾裁短，沿背面线稿 B41 至 B62 重建后颈的 22 束内卷，再铺外层。以下请求在同一个工程里生成提案，保留其他角色部件。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie.f3d --file form3d/examples/nyxie-flow-v10.json
```

打开 `fit` 后，根部的目标间距从 `root_gap_mm` 在 `root_span_mm` 毫米内逐渐过渡到束身的 `gap_mm`。每束单独平滑避让位移，`fair_mm` 越大，遇到障碍时弯曲的范围越长。除了从外层向内找支撑面，还从内层顶点反查外层，减少发尖落在相邻采样点之间的漏检。可在 `fit.taper_roots` 按组指定裁短发束靠近发根处的收窄比例，发根位置不动。

`fill_mm` 限制单束向内补厚的最大毫米数。只有内侧截面能加厚，正面、两侧边界和尖端保持不动。补厚时会预留 `fit.fill_clearance_mm` 指定的距离，省略时用该束的 `gap_mm`。这些距离是采样时的目标，生成后还会独立检查整头的实际网格穿插、头皮覆盖和标注遮挡。未配置 `fit` 的旧方案仍按原算法计算避让。

### 分叉、扭转与分离

`hair_fork` 在已有三维发束上选择分叉位置。[夜希 V11 请求](examples/nyxie-flow-v11.json) 以 V10b 的第 0 版为输入，针对后脑主束、侧发、刘海和后颈设计了 25 个分叉。如果使用上一步生成的提案，把请求的 `base` 换成对应版本号，并在同一个工程中执行。

```powershell
python -B -X utf8 -m form3d --db artifacts/.temp/form3d/nyxie-rods/Nyxie-flow-v10b.f3d --file form3d/examples/nyxie-flow-v11.json
```

`forks` 的键是新子束的 ID。每条设计用 `parent` 指向输入中的母束 ID，均不带 `hair.`。按母束从根到尖的弧长比例，`at` 指定分叉点，`to` 指定子束跟随母束到何处，默认到 1。`side` 取 -1 或 1，沿母束自身的截面宽度轴选择一侧。`share` 指定该侧半宽逐渐让出的比例，须大于 0 且小于 1。同一次请求中，每束的每一侧可以分出一束。对提案或已应用的版本，可以从子束继续分叉。

`sweep` 从一行全零开始，进度严格递增至 1。每行五列依次为进度、向选定侧展开的毫米数、向外抬高的毫米数、沿母束前进的毫米数、绕子束切线扭转的角度。负值可用于向内回勾、回收或反向扭转。可用 `parent_twist_deg` 调整分叉之后的母束滚转。子束的起点位于母束外表面附近，目标间隙从 0.06 mm 逐渐过渡到 `gap_mm`（默认 0.52 mm）。求解按请求顺序处理子束，后生成的子束会避开先前的几何。

母子束保留各自封闭的网格。配方保存 `parent` 和 `at`，Form3D 的 `hair_edit` 能带着子束移动。返回的 `branches` 逐束报告根部采样点和尖端到母束表面的最近距离。若根部离母束超过 0.2 mm、子束未分开、截面折返、自交、出现新子束穿插、整头违规穿插或头皮新增露出，命令会拒绝写入。可同时提供 `atlas` 与 `plan` 检查线稿标注的遮挡关系。后续大幅度编辑应重新检查相交和遮挡。

### 编辑与观察

- `brush` 和 `arap` 选取 `vertex` 或 `point_mm`（取最近顶点），使用 `radius_mm` 沿网格边传播，`core_mm` 控制整体移动范围。`delta_mm` 是三维位移，`limit_mm` 约束单次操作的最大移动。可用 `preserve:"front"` 只允许前后方向变化。ARAP 需要可移动区域和足够的固定边界。
- `conform` 按 `view` 从相机一端向 `against` 发射射线，只把离目标表面太近的顶点往相机方向推。`gap_mm` 表示最小间距，`limit_mm` 表示最大可移动距离。缺失投影、间距未满足、超过上限或出现局部面翻转会拒绝该提案。采样检查不能代替完整碰撞检测。
- `camera` 包含 `view`、`size:[宽,高]`、`center_mm` 和 `width_mm`。支持 front、three、side、left、back、top 和任意水平角度。渲染返回实际相机，把它原样传给 probe。像素以左上角为原点，从 0 开始。`mode` 可用 shaded、flat、normals、clay、studio 或 anime。透明度、贴图和 anime 的视角修正不参加拾取。

## 重现夜希的压眉样本

本机已保留 `artifacts/.temp/form3d/ef01-226.f3d`，当前版本 3，基础版本 0。可以直接查询，无需重复加载 .blend。

```powershell
'{"op":"diff","base":0,"rev":3}' | python -X utf8 -B -m form3d --db artifacts/.temp/form3d/ef01-226.f3d
```

[nyxie.json](examples/nyxie.json) 指定需要读取的 11 个部件。默认取当前帧，可按[多帧示例](MOTION.md)扩展。`--python-expr` 这一段专门用于本地夜希动作库。下面是从新工作区开始的复现命令。已有快照时跳过第一段，已有目标图片时更换示例里的输出名。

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
