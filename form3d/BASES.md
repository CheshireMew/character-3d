# 从已有模型开始做角色

新角色先按原画和交付用途评估已有模型。优先检查用户提供的工程，再查本机库。身体看比例与关节，头部看正侧轮廓和表情，衣服看绑定与运动空间。只复用许可和造型都合适的部分。比如身体合适但脸型差别很大，保留身体，另选头模或按原画重建头部。局部返修沿用指定工程。

## 选择与比较

在 character-3d 根目录运行。请用新的输出名，已有文件不会被覆盖。

```powershell
$p = 'D:\Tools\Python310\python.exe'
'{"op":"base_select"}' | & $p -X utf8 -B -m form3d
'{"op":"base_select","role":"head","requires":["blink","vowels"],"pixels":{"width":182,"height":200,"eyes":72},"max_error":0.08}' | & $p -X utf8 -B -m form3d
'{"op":"base_inspect","version":"sick"}' | & $p -X utf8 -B -m form3d
```

`base_select` 只查[已选清单](../references/bases.json)与本机 `assets/bases/library.json` 的交集。可用项在 `matches`，其中 `source` 可以直接放进 `create.sources`。缺文件、母版已变、缺能力或比例超限的候选列在 `excluded`，带原因和下载地址。没有本地库时按[原件下载与复建](../references/bases.md)准备，或直接按原画建模。工具不会搜索下载目录、联网拉取模型或改写母版。

| 版本名 | 用途 | 可选部件 |
|---|---|---|
| `siroino` | SiroinoSotai PC 身体 | body |
| `sick` | 原配角色，含服装骨骼 | body、face、scalp、hair.front、hair.back、top、skirt、socks |
| `sick-head` | Sick 脸与后脑 | face、scalp |
| `victoria-head` | Victoria Rubin 头部及独立发型 | face、hair |
| `iris-head` | Iris 无骨架头模 | face、eye.L、eye.R、hair |

`role` 可选 head、body、assembly 或 all。筛脸时从正面图量裸头含耳宽度、下巴到头顶的高度和双眼中心距，等尺度侧图可量深度。用 `pixels` 的 width、height、eyes、depth，后两项可省。也可直接给 `ratios` 的 width_height、eye_separation、depth_height。眼距除以宽度，其余除以高度。身体的宽高取 T 姿势全宽和去头高度，不能把肩宽当作全宽。assembly 的比例取自配套独立头模，能力包含头部与身体。

有测量时按平均相对误差升序排列，`max_error` 约束单项误差。没有测量时沿用清单顺序。工具不从图片猜尺寸。比例接近的候选还要对照侧脸、眼周和角色气质。

```json
{"op":"base_compare","sources":["sick-head","victoria-head","iris-head"],
 "shots":[{"view":"front"},{"view":"three"},{"view":"side"},{"expressions":{"blink":1},"label":"闭眼"}],
 "out":"heads.png"}
```

`base_compare` 在内存中读取底模，每行共用取景尺度，原始高度在 `rows[].height_mm`。也可在每一行提供 `label` 和多个 `sources`，用 `camera.center_mm` 和 `camera.width_mm` 固定所有行的取景。参见[同身体换头和转头对照](examples/base-compare.json)。`mode` 支持 anime、material、studio 和 clay。观察网格时使用 clay，确认贴图和睫毛时用 material 或 anime。

## 直接建工程

```json
{"op":"create","sources":[{"kind":"base","version":"sick","only":["body","face","scalp"]}]}
```

`only` 只导入所选部件，省略则采用表中整套。Sick 的 scalp 补后脑。Iris 的眼球是独立网格，选脸时通常还需要 eye.L 和 eye.R。可用 `locked:true` 固定部件造型。返回的 `reuse` 记录部件、骨骼数、可用表情、调形键和每件受到四骨上限影响的顶点数。用 `inspect` 看部件对应的原对象、尺度、绑定、来源和许可，用 `character` 看角色分区、控制和原始顶点。

只有希望工具替你选定时才用 `select` 替代 `version`，参数与 `base_select` 相同且需明确 role。匹配到唯一候选才创建。多个候选返回 `ambiguous`，没有候选返回 `unavailable`，都不会建立工程。已有明确 `sources` 的任务不注入额外底模。

### 使用自己的 Blender 工程

```json
{"op":"base_inspect","source":"E:/Art/character.blend"}
```

从返回的 objects 核对 Blender 网格名、实际尺寸、有效键、骨架、权重和缺图。按需取用 `source.parts` 映射，去掉辅助控制物体。下面的对象名和键名仅作示例。

```json
{"op":"create","sources":[{"kind":"base","source":"E:/Art/character.blend",
 "parts":{"face":"Face","body":"Body"},"controls":{"face":{"blink":"Close"}},
 "adjustments":{"face":{"cheek":"CheekWidth"}}}]}
```

`controls` 绑定动态表情，`adjustments` 绑定静态修形。按部件填写控制名与原相对形态键名称。选用的键应处于零位、未禁用、无顶点组蒙版且有实际位移。默认只读选定控制，其余形态键保留在 Blender 原件中。自有模型的许可需自行确认。FBX、GLB、VRM 0.x 可先用[既有导入工具](../references/bases.md#新增和复建)转为 Blender 工程。

支持静态网格和静置状态的线性骨架。复杂修改器或非静置姿势，可显式给 `geometry_only:true` 只取当前形体，或用 `capture` 做指定帧快照。骨骼在 Form3D 中按静置位置和父子关系重建，旋转采用引擎的 XYZ 度数，不搬运约束、驱动器及 Unity 物理。权重超过四项时取最强四项并归一，原件内的完整绑定保留。已选母版保留首套 UV，接缝只在渲染与导出副本上拆点。外部贴图仍引用本机文件，内嵌颜色贴图合到工程内的纹理图集。复杂节点材质以原工程为准。

### 组合头部和身体

先声明身体，再声明头部。若只需原配头身，直接选 `sick` 的所需部件。换头示例见[Victoria 与 SiroinoSotai](examples/base-mount.json)。

```json
{"op":"create","sources":[
  {"kind":"base","version":"siroino","locked":true},
  {"kind":"base","version":"victoria-head","mount":{"bone":"Head","height_mm":211}}
]}
```

`mount.bone` 为身体上承接头部的骨骼，`from_bone` 默认找 Head 或 J_Bip_C_Head。按 face 网格高度等比缩放，连同眼骨、头发骨骼、权重和表情位移一起对齐。只保留实际承载网格的头骨子树。若未指定目标高度，可在来源上给 `scale`。用 `offset_mm` 微调位置。要导入相互独立且重名的部件或骨架时给 `prefix`。

无骨架头部用原坐标系的 `mount.anchor_mm` 指定旋转支点，整头随身体的头骨运动。对照示例里的 211 mm 取自 Sick 脸高，Iris 的支点为估计值。换头后要看颈部接缝、衣领、转头和头发穿插。挂接不会焊接颈口，也不会自动生成独立发骨。

## 调形、比较和回写

```powershell
& $p -X utf8 -B -m form3d --db artifacts/fit-example.f3d --file form3d/examples/base-fit.json
'{"op":"diff","base":0,"rev":1}' | & $p -X utf8 -B -m form3d --db artifacts/fit-example.f3d
'{"op":"writeback","rev":1,"out":"artifacts/fit-example.blend"}' | & $p -X utf8 -B -m form3d --db artifacts/fit-example.f3d
```

[体型与换装示例](examples/base-fit.json)用 `propose` 中的 `base_fit` 设置 0 至 1 的绝对值。调整 body 默认带动同一母版、同名键的衣物。改衣服默认只影响该件。显式 `follow:false` 关闭联动，`follow:true` 指定同源同控制联动。任一联动部件锁定、超出 `limit_mm` 或出现面翻转，整次提案失败。操作沿用现有的 `variants`、`apply` 和 `restore`。示例保留第 0 版为当前版，候选是第 1 版。

`character_review` 可给 `expressions` 名单和同拓扑的 `baseline` 修订。每组姿势、表情对照两版各自的中性网格。查看 `cases.*.deformation`。新出现的塌边、拉伸超过三倍且相对基准恶化超过 10%、最大位移衰减过半都需检查。以三角化后的边为准。原始 Sick 眼口已有局部拉伸，`regression_free` 只表示未触发新增问题，原有提示继续保留。

`writeback` 将同一母版的几何差异换回原坐标，另存为可关闭的 Blender 形态键并重开核对。回写保留整份原工程，`only` 未选的部件仍在。混合多个来源时，修改不能跨母版一次回写。完整组合用 `rig_export` 输出 GLB，省略 out 可在内存中做导出回读。需要修改原骨架长度、迁移同拓扑表情或适配没有同名键的衣物时，使用[Blender 修形与衣物工具](../references/bases.md#修形与衣物)，再从新版本导入。
