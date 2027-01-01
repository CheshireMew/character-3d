# 从整块网格拆出实体发束

已有分区控制时，头发可以在同一块网格上分区运动。先确认镜头里需要分开的部位。模型已经有独立发束时，用 [hair_connectivity](HAIR-REBUILD.md) 检查，不再切一遍。这个入口处理导入的静态实体，普通建模不会自动切发。

从 character-3d 目录可运行[带双尖留白的完整示例](examples/hair/split.json)。示例在内存里创建一个三分区发片，单独拆出左支，保留其余部分并检查合拢结果。

~~~powershell
python -X utf8 -B -m form3d --file form3d/examples/hair/split.json
~~~

文件工程在同一命令加 `--db` 和工程路径。已有工程只提交所需操作，不重复 `create`。Python 与常驻进程使用同一组 JSON 请求，字段见 `schema` 的 `hair_split`、`hair_checks` 和 `commands`。只有实际切分需要 TetGen，本机验证使用 Python 包 tetgen 0.8.4。可安装在解释器的包目录，或用 `FORM3D_MESHCORE` 指向包含 tetgen 包的目录。默认也查找 Python 安装目录旁的 `form3d/meshcore`。

## 只读评估和定位

~~~json
{"op":"hair_split_plan","rev":0,"part":"fringe","goal":"speech"}
~~~

`inspect` 只看结构。`speech`、`turn` 建议先调现有网格的分区运动，`contact`、`separate` 建议试相关局部。`goal` 表达使用目的，不触发模拟或改模。查看 `controls` 中本工程记录的蒙皮、形态键、目标和驱动，以及 `channels` 中的 UV、法线与材质来源。快照不一定带有母版或播放版的控制和材质。未读取的内容不能推断成原版没有。

要识别候选凹槽时加 `regions`。定位某个像素可加 `picks`，每项返回最先命中的物体和指定头发下的原面编号与候选区域，射线没有碰到头发时编号为空。要分色图才给 `preview` 新 PNG 路径，`highlight` 用于突出已知编号。分色图单独框选头发，`picks` 使用提供的工程相机。

~~~json
{
  "op":"hair_split_plan","rev":0,"part":"fringe","goal":"contact",
  "regions":{"threshold":0.30,"min_area_ratio":0.0006},
  "picks":[{"camera":{"view":"front","size":[201,201],"width_mm":20,"center_mm":[0,0,0]},"pixel":[68,137]}]
}
~~~

分区沿面邻接关系寻找凹槽。`threshold` 越大，越容易跨过浅沟。`min_area_ratio` 参照包围盒最长边的平方，约束种子区域面积。候选可能只是一束的局部，也可能连着多束。只有一个区域时先核对沟槽和面序，不强行凑数。

有人工分区时用 `labels` 代替 `regions`。可传按原三角面顺序的整数数组，或 `python -m form3d.hair_regions` 生成的 NPZ 路径。文件方式会核对记录中的源网格顶点和面序，原路径需可读。0 表示未分配，可检查但不能切。颜色、屏幕位置和编号并无固定对应关系。

## 生成候选

`blockers` 列出当前来源不适合直接切分的原因。只处理未锁定、没有绑定或原始索引依赖的 `mesh`、`file` 和 `processed` 静态网格。要求一个闭合、面朝外、没有自交和退化面的实体。开口、原始自交、重叠孤岛应在副本上逐区查明，确认哪些面本来就缺失，哪些是故意保留的空隙。不能偷偷焊死独立细丝、填平发缝或丢掉绑定。快照与正在驱动的角色可用于只读定位。

`file` 读取几何。要带入绘制数据可用 `mesh` 的 `normals` 传每顶点法线，在 `paint` 里传 `uv` 或 `corner_uv`，两者择一。前者为每顶点两个值，后者按三角面顺序逐面给三对 UV。可另带 `rgba` 和工程材质。外部着色器、分裂法线和其他 UV 层没有进入该数据结构时，应留在原工具逐面传递并复查。

~~~json
{
  "op":"hair_split","base":0,"part":"fringe",
  "regions":{"threshold":0.30,"min_area_ratio":0.0006},
  "select":[1],"fair_steps":8,
  "checks":[{
    "kind":"rest","name":"tips","part":"fringe",
    "camera":{"view":"front","size":[201,201],"width_mm":20,"center_mm":[0,0,0]},
    "path_px":[[40,137],[160,137]],"limit_mm":0.01
  }]
}
~~~

用本次基准、同一分区参数和实际编号替换示例。`select` 明确给编号数组或 `"all"`。局部切分保留未选区在原名对象里，选中的对象名追加 `.split.编号`。全拆时最小编号沿用原名，见返回的 `pieces`。区域给出体积分配的种子，切边可在交界的原三角面上细分，合拢后外表面坐标不动。

只有新增内壁参与 `fair_steps` 次平顺，默认 8，0 可看初始切面。相邻发束共用同一面，取相反的面序。内壁穿出时局部减小位移，仍不安全就退回原始切面。`fairing.limited` 和 `reverted` 分别记录收小位移和完全复原的点数。每束复查闭合、朝向、自交、面角来源、材质和内壁配对，再运行指定描线。失败不写候选，成功只返回新 `rev`，`head` 不变。

## 合拢后按原件复查

~~~json
[
  {"op":"hair_split_check","base":0,"rev":1,"part":"fringe"},
  {"op":"probe","rev":1,"camera":{"view":"front","size":[201,201],"width_mm":20,"center_mm":[0,0,0]},"pixel":[68,137]},
  {"op":"hair_compare","rev":1,"view":"front","out":"fringe-compare.html"}
]
~~~

- `hair_split_check` 重读指定修订，核对所有发束。`direct_area_ratio` 按每个子三角形占原面的实际比例汇总。多算的面不能抵消缺面。`interfaces` 查配对、反向面的最大距离。`pieces` 列出每束的位置、UV、顶点色和法线差异。`passed` 为假时返回 `state=fail`，命令行停止后续请求。面数比值只表示几何变化。
- `rest` 可放在 `hair_split`、`hair_split_check`、`hair_connectivity` 的 `checks` 或普通 `build` 的 `hair_review`，需要原始 `base`。自动合看同源分片，另有命名时 `joined` 只列主件以外的部分。可加 `"against":["face","clip"]` 按两版实际遮挡物比较。原件和候选中都被挡住的采样记为 `hidden_both`，不能用来证明被遮住的弧线完好。
- `opened`、`filled`、`shifted` 分别表示新开口、原空隙被盖、沿视线的表面移动超过 `limit_mm`。出现偏移时 `depth_delta_mm` 为负表示更靠近相机。用 `first_failure_px`、`worst_px` 和 `probe` 查具体点，`split.triangle` 给原外表面的面号，`split.interface` 标明内壁编号。需要看后方露出的实际对象时另用 `visible`。
- `hair_compare` 读取原法线和静置位置。滑条只在对照页临时平移发束，恢复全貌会归零。页内分色和统一底色用于形体诊断。使用 `compare` 的 `material` 模式对照 Form3D 材质，依赖 Blender 节点的高光应回原渲染场景检查。动画另用同一段头部动作和播放版验证。

旧版 `panels.npz` 可在 `hair_split_check` 里用 `"archive":{"path":"panels.npz","offset_mm":[0,0,0]}` 代替 `rev`。按实际坐标提供从存档原点到工程原点的平移，存档 `v+c` 为米，平移为毫米。单独调用只统计直传面积、坐标偏差、投射面和内壁，不判断整个候选通过。可提供多条 `rest` 线，`against` 来自同一基准场景。此时 `passed` 只针对这些线。不会将旧存档当成工程修订，不会替换母版或播放资产。
