# 用一份角色资料调用 Form3D

直接比较已保存的原画与渲染图用 [pixel_compare](../references/pixel-compare.md)。它与角色技能共用测量代码，不需要新建工程。请求示例 `{"op":"pixel_compare","reference":"D:/work/art.png","model":"D:/work/front.png","out":"D:/work/check01","profile":{"regions":{"eyes":{"box":[180,320,520,424]}}}}`。返回 `viewer` 可离线逐像素查看，`overview` 是五视图总览。

已有 Blender 工程可直接用 `blend_review`、`blend_clean` 和 `turn_sheet`。它们使用本项目的 [Blender 工程工具](../references/delivery.md)，不需要导入或新建 .f3d。需要插画静帧再用 [studio_illustrate](studio/README.md#通用插画静帧)。控制正面发束与耳部交界用 [visible](HAIR-REBUILD.md)。

在角色资料中加入 `modeling` 数组，可以在原有编辑之后、自动装配与复查之前执行[结构建模](MODELING.md)。[通用示例](examples/modeling.json)演示从空场景建立头部、发型和保护规则。`form3d_model_build` 自 MCP 2.3.0 起接受同一份资料。当前版本见 [Designer](DESIGNER.md)。

已有 AnyHair 毛发要查刘海、发饰和发根时，用[细发投影与遮挡](HAIR-LINES.md#细发投影与遮挡)。它只读现有发丝和指定参照面，不启动角色生成。

只试头发生成方法，或只看生成前的中轴与切口时，用[独立生成入口](DESIGNER.md#从分组中轴生成连续发面)，不必建立或更新角色。已有角色继续使用指定的工程版本。

已有角色只要看差异时，直接用 [`clay_compare` 看两个 GLB 或工程修订](REFINEMENT.md#原模和现版只看灰模)。[按部件返修](REFINEMENT.md#按本轮取舍限制修改)先确定生效参考、可改的面与保留件，按需用 `mirror_trim` 复制翻褶、`compose` 取回旧件。三版用 `diff` 的 `previous` 区分恢复和沿用。上述候选与只读检查不会启用新版本。下文的 `build` 会推进工作修订。

在 character-3d 目录运行。示例会复用本机已登记的底模。工程路径应为新文件。

~~~powershell
& D:/Tools/Python310/python.exe -X utf8 -B -m form3d --db Mira.f3d --file form3d/examples/automatic.json
~~~

[示例](examples/automatic.json)只描述头身、服装、胸针及材质。省略 op 等同于 `build`。同一请求可从命令行、常驻进程或 `Session.call` 送入。除显式文件路径外，所有结果都留在工程内。用文件工程时还会在旁边保存 PNG。若需要落盘 GLB，在资料顶层指定新的 `out` 路径。

没有本机底模也可以直接使用以下参数角色。只有一套参数身体和头部时，自动按头骨绑定并检查颈口。复杂装配应提供准确的中心位置、比例与绑定。

~~~json
{
  "sources": [
    {"kind": "body", "id": "nova"},
    {"kind": "head", "id": "face"}
  ]
}
~~~

## 输入和自动步骤

已有测量数据时，可[不加载母版重建全身并核对外观](RECONSTRUCTION.md)。该页也给出锁定正面、检查睫根、折点、发夹和挂坠的请求。

| 有哪些资料 | Form3D 会做什么 | 需要由建模者决定的内容 |
|---|---|---|
| `sources` 或 `capture` | 读入底模、参数件或 Blender 快照，建立可恢复工程 | 用哪个来源。底模可用 `select` 指定选择条件。采样需要对象名和新的 npz 路径 |
| 部件、形态键和骨骼 | 从来源、绑定和资料映射区域，识别合在身体网格里的左右手，补齐可判断的接触和衣层关系 | 不明确的区域和自定义控制名。显式接触规则优先，内部搭接会查是否外露 |
| `design.references` | 按登记机位测轮廓、标记、开口、局部图样或法线。对可修改的网格或分缝发束试拟合 | 提供原画、分区、相机和目标。用 `usage: "holdout"` 留出不参加拟合的视图。没有有效复核依据时保留提案 |
| `hair_review` | 在实际修订上检查实面、留白、遮挡、外缘和保护段。`front` 指定两层，`visible` 查前景切换。`arch` 和 `exposure` 分别查[成对起弧和整束可见面积](HAIR-REBUILD.md#从分缝起弧与整束遮挡) | 按[实面检查](HAIR-REBUILD.md#用同一组标记复查)传 `checks`。比较旧形状时传 `base`。要在双边拟合时锁定已有曲线的投影，用 [preserve_view](HAIR-REBUILD.md#按线稿做双边发束) |
| `fit_review` | 在试修后的当前修订检查完整表面、自交、接缝或两层相交，结果在 `checks.fit` | 提供[部件名、范围和动作样本](REFINEMENT.md#检查完整网格和动作)。独立检查已导出的 GLB 时用只读操作 `fit_review` |
| 骨架、表情、眼口结构 | 做静止、表情、姿势和可用的压力检查。参数眼睛额外测开、半闭、闭眼的正侧斜三机位 | 缺少的控制会列入 `unavailable`。导入的单片脸网格需要额外定义眼口区域才能做同类检查 |
| 可修正的异常 | 为底模的形变、权重，或原播放版的指定表情与局部压缩生成提案。复查有改善且未发现新增问题才采用，记录前后版号和未采纳原因 | 可用 `repair: false` 关闭试修。锁定和保护区域保留，未能判定的接触和原贴图需复核 |
| 服装和 UV | 自动检查穿衣关系，对新增且无原画 UV 的部件制作交付图集，保留底模原 UV。褶皱着色满足条件时自动烘焙 | 只有显式声明 `wardrobe.*.cut` 才允许在交付副本裁隐藏区域。减面需要给面数目标或比例 |
| 已有动作或 `speech` | 生成回放计划，根据可用部件设置固定取景。通过独立静态复审后才实际回放，检查接触、出框、物理和跳转 | 提供动作、表情曲线、必要的映射和真实复审身份。没有物理驱动时不会虚构弹簧参数 |
| 交付 | 自动出多角度对照，在内存生成并回读 GLB，默认用 Three.js 读回材质并比较两机位三方向光 | 有文件目标才保存 GLB。传入现有 VRM 才检查 VRM。回写副本和本机演播室登记须有指定目标且总状态允许 |

导入骨架有完整的五指链、明确的父子关系和可测掌面时，每只手自动增加张开、握拳、指向和捏合。捏合会从蒙皮识别拇指与食指末节，检查两块表面的相交，并向张开的方向调整到不相交的位置。`fingertips` 给出交叉的三角面数量与顶点到对侧三角面的采样间距。该间距只描述识别出来的两组表面。

## 换角色时改什么

优先把原始模型、参考图、裁片等放入 `sources` 和 `design`。自定义映射用 `profile`，可为 JSON 对象或其文件路径。建模时会把实际使用的资料留在工程记录中。内置底模与特定播放角色的映射放在 [actor_profiles.json](actor_profiles.json)。不会把其他人的顶点号、形态键或动作清单借给新角色。Nyxie 专有的舞台表演仍依赖其适配器。

~~~json
{
  "profile": {
    "regions": {"bang": "hair", "mask": "face", "dress": "clothing"},
    "bones": {"LeftHand": "hand_l", "RightHand": "hand_r"},
    "controls": {"mask": {"blink": "CloseBoth"}},
    "face_map": {"vowel": "aa"},
    "limits": {"dress": {"pose_limit_mm": 12}}
  }
}
~~~

以上是字段示意，需替换为该模型真实部件和骨名。`controls` 适用于导入底模，按最终部件 ID 指向原形态键。`profile.design` 提供可复用的分组、材质、约束或动作。任务里的同名设计优先。`profile.clips` 指定先检查哪些已有动作，`profile.framing` 设置镜头及边距。单独的操作仍可用于精调，例如显式 `op: "create"` 只建立初版，兼容已有任务。

## 接口清单与文件约定

运行 `{"op":"schema"}` 可查询当前版本全部操作、来源和编辑字段。看 `commands` 查操作，看 `workflow` 查自动流程内嵌选项，看 `source_fields` 查各类来源允许的字段。不同类型的参数不必全填。文件路径按启动目录解析。

| 顶层输入 | 用途 |
|---|---|
| `sources`、`rig`、`chains` | 新建时的来源、骨架、附加链。用已有场景时省略 |
| `capture` | 新建时替代 sources。填 source、out、parts，可指定 frame、frames、anchor、uv、blender。快照自动接入其余流程 |
| `design`、`profile`、`edits`、`if_rev` | 设计或增量、角色资料、明确要求的修改和预期当前修订。明确要求的 edits 会生成并启用新修订 |
| `repair`、`review` | 是否试修与检查设置。可给 poses、expressions、uv、resolution、padding、atlases、views、wardrobe |
| `speech` | 原生角色使用 face_track，可传 face_map、name 与 keys。keys 是按秒排列的 [时间, 已登记姿势名]。可用 [示例轨道](examples/speech.face.json)，把 vowel 映射到 aa。仅处理已有表情曲线，不生成音频 |
| `runtime` | clips、fps、views、seek、framing、area_candidates。保留原播放场景的角色用 clips 内的 name、times、face 或 face_track、face_map、tail。超长口播可选 hold 或 report |
| `preview`、`authors` | 指定新的预览路径或 false。待独立复审时，持久工程给出真实作者列表可自动挂接整体验证图 |
| `feature_check` | 按名字给 checks。front 需给 base。用最终修订测量，超出指定限值时阻止本次交付 |
| `delivery`、`out` | atlas、lod、cameras、wardrobe、budget、bake、look、appearance 与独立的 GLB 输出路径。look 检查通道，appearance 回读成品。预算与固定减面比例二选一。原播放场景保留模式不重排拓扑和 UV |
| `benchmark`、`vrm` | 自动记录每步时间。给 benchmark 传 true 或测量参数可检查重复性。vrm.path 指向已有的自包含 VRM 1.0 |
| `writeback`、`studio` | 新副本路径与回写模式，或本机角色名 character、版本 version 和母版 master。已登记版本不会自动激活 |

## 脸型和眼神

按[正面测量与局部试改](FACE.md)使用 `face_review`。单独调用只读，在 `build` 里指定时检查最终修订，结果在 `checks.face`。它分开量原图和高清重绘，保留同一组双眼与整头裁框。试改原生分层眼睛用 `propose` 里的 `eye_detail`。工作底稿按轮次向前走，累计对照保留原起点。见[完整内存示例](examples/face-detail.json)。

## 检查控制网覆盖

通过 `control_audit` 只读检查控制网与显示网格。按需传 `rev`。网格可用工程部件名，或用 `{"npz":"mesh.npz"}` 读现有导出。全用外部文件时可以省略 `--db`，此时不要传 `rev`。所有坐标使用同一静置空间，单位毫米。NPZ 的 `v` 为顶点，`f` 或 `q` 为三角形或四边形，亦可用 `l[i]` 还原三角形顶点索引。

```json
{"op":"control_audit","control":"BodyCtrl","expected_components":1,"tolerance_mm":4,"surfaces":{"Body":{"mesh":"Body","binding":"bind0.npz"},"Hand.L":{"mesh":"Hand.L","binding":"bind1.npz"},"Hand.R":{"mesh":"Hand.R","binding":"bind2.npz"}}}
```

每份绑定表的 `ix` 和 `w` 都为显示顶点数 × 影响数，分别是从零开始的控制点索引与非负归一化权重。缺映射时 `missing_bindings` 列出未查项，距离合格也只返回 `geometry_only`。检查结果中的 `unused_vertices` 仅对所列显示网格有效，不要漏掉共用控制网的部件。

距离按显示顶点及三角形重心到控制面的最近点计算。按厚度、控制精度和部件用途填写容差。查 `gaps.largest` 的面积、包围范围和展开后的三角形号。另查映射距离与权重，防止相邻表面挡住缺口。出现 `review` 要先分辨有意悬空、隐藏旧件、缺片和权重错投。此检查不执行变形或自动补面。

## 复查和继续

从已登记的播放版查比例或风格，先分清用户要看的基准和待看版。[转头比较模型与上色](studio/README.md#转头比较模型与上色)按同一机位和时刻分别检查两版模型、两种上色或一项视角处理。默认只读计划，不切换启用版。

使用 HairDeck 时，按[原生发片与主发线](HAIR-LINES.md#原生发片与主发线)把发片 JSON 或多视角双边放入同一工程的 `sources`。看 `checks.hairdeck` 区分原生几何、头皮和实际宽边投影。查旧发线用 `hair_guides`，不会触发建模、补丝或模拟。对照外部 GLB 用 `hairdeck_check`。

`detail_check`、`live_fit`、`studio_compare` 的 `ok` 表示调用成功。显式给了间隙、保护或版本验收条件时，看候选的 `passed`。条件未满足会返回 `state: "fail"` 或写入前的错误，命令行退出码非零，批量调用停止执行后续步骤。只量数值时 `passed` 为空，基准版超差不影响候选结果。

已有成品先按问题选入口。查轻量版的棱角、眼口细长面、带子悬空或扣环连接，用 [`detail_check` 量局部](REFINEMENT.md#查局部密度和贴合)。需要在动作里贴合时，给 [`live_fit` 指定保护身体、衣物可收回的距离和验收间隙](PLAYBACK-FIT.md#让衣料贴近身体)。合并或只调金属材质时，用 [`studio_compare` 核对分区和外观改动](studio/README.md#清点共享网格和检查光泽)。静态网格、播放时实际位移和最终着色各自回答不同问题。

本机发型操作随 Form3D 使用同一工程和版本。普通建模结果中的 `hair` 按已识别的来源给出每束的构造、拟合记录和可测根区。只有提供 `hair_review` 才会出现 `checks.hair`。未满足指定条件时，`issues` 列出 `hair_check`，状态为 `fail`，保留工作修订，阻止本次交付。切换修订后重新提供对应的检查和基准。输入或输出的控制线误差不能代替实面复查。

已有发束用 `hair_connectivity` 只读检查。只改外缘或浅层纹路用 `hair_sculpt`，需要换拓扑才用 `hair_rebuild`。两者生成候选，检查不符不会写入新修订。用 `hair_compare` 进行同机位比较，`top` 是正顶，`high` 是 55° 斜俯。调用方法见[局部修线](HAIR-REBUILD.md#在现有实面上修线)和[内存示例](examples/hair/visible-lock.json)。

导入整块头发后，先用 [`hair_split_plan` 评估是否需要分片](HAIR-SPLIT.md)。主动选择区域才调用 `hair_split`。用 `hair_split_check` 和 `rest` 回查合拢结果，`hair_compare` 可在查看时轻拉开。普通 `build` 不自动切发或替换已有驱动。

新建时省略本无必要的操作。后续在同一个 `--db` 上给 `{}` 继续，或给 `{"if_rev":2,"edits":[...]}` 修改后检查。继续时沿用仍有效的检查、回放和交付配置，外部写入路径需要重新指定。上次结果用 `{"op":"build_status"}` 查询，历史记录可加 `run`。可通过 `restore` 恢复后再运行，旧结论不会自动应用到新修订。

- `ok` 表示请求是否执行完成。看总状态 `state` 和 `issues` 判断下一步。只有 `measured` 表示所选检查没有待处理项，仍须看覆盖范围。GLB 的 `verified` 只说明回读一致。
- `review` 会保留供查看的模型和证据，禁止自动回写与登记。`pending` 表示尚待独立静态复审。通过真实的 `review_verdict` 后继续，变更后的版本要重新检查。`fail` 会阻止后续正式交付。数组遇到上述三种状态会停止，`remaining` 给出未执行的请求数。发生错误、检查失败或仍有请求未执行时，单次 CLI 进程以非零状态退出。
- `assembly`、`controls`、`coverage`、`unavailable` 说明识别了什么、哪些未测。`before`、`repairs`、`after`、`cases`、`checks` 可追到提案、部件和姿势。`current` 核对修订、已登记的参考和材质文件、所记录的口播源与 GLB。预览、播放、回读和独立复审分别记录。
- 预览失败时，`build_status` 保留已写入的修订和 `preview.resume`。用它继续构建，按需重新指定输出文件，避免重复应用修改。材质回读明确失败时不写出 GLB，也不产生新的交付记录。
