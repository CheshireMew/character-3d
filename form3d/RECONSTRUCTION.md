# 从测量数据生成模型并核对外观

## 从已有参数开始

在 character-3d 根目录运行。下面的[全身示例](examples/measured-fusion06.json)用本机留存的 Fusion06 静止拟合说明用法。它不会寻找其他版本、加载原 GLB、运行目录中的脚本、启用镜头修正或登记到演播室。这个案例不表示当前出镜版就是 Fusion06。

~~~powershell
& D:/Tools/Python310/python.exe -B -X utf8 -m form3d --file form3d/examples/measured-fusion06.json
~~~

默认在内存中创建和验证。需要保存时，给命令加 `--db 新工程.f3d`，给 JSON 顶层加 `"out":"新模型.glb"`。请在任务目录下选新的文件名。第一次生成完整工程包含数百万个三角面和材质检查。如只想研究重建器，可改用 `create`，只传 `sources` 和 `design`。只试月牙和底座时，在这个来源里加 `"only":["m071_0","m072_0"]`，其余配置保持不变。

省略 `only` 生成测量表全部条目。在 `build` 结果中，`reconstruction` 记录来源、条目总数、实际选择、分组、曲面类型、颜色和 UV 情况。核对身体和各配件分组。仅凭 `all_in_manifest` 无法判断测量表是否漏掉了母版对象。`build_status.current` 会检查测量表、系数文件和外观对照文件是否已变化。已存工程保留上次的几何，重新拟合后用新工程复建。

示例给月牙生成了新的 UV 和拉丝纹理，其余部件保留已拟合的颜色及基础材质。它演示如何给指定部件补充外观，不能还原从未输入的原作贴图、表情、骨架、头发动力学、定制着色器或合成效果。

## 测量表约定

`kind: "measured"` 的 `path` 指向一个目录。需要两个数据文件。

- `measurements.json` 的 `units` 为 `mm`，可给 `source` 版本说明。`parts` 每项给唯一 `key`、`group`、`type`、拟合密度 `n`，可给 `region` 指明用途。点坐标为 X 向右、Y 向上、Z 朝前。进入 Form3D 后变为 X、−Z、Y。
- `surfaces.npz` 只读数值数组。键名由部件 key、下划线和字段组成。`loft` 的 `section` 是逐截面采样点，闭环时是各坐标的实数与虚数傅里叶系数。表内给 `res`、`ring`、`flip`，可设置 `loop`、`cap`、`wall` 或 `pole`。`quadratic` 用 `loft` 高度表和 `poles`、`arcs`、`cells`、`bow` 计算共享边的二次曲面。原拟合密度可用 `embroidery` 和 `split0` 等数组细分窄边。
- 可选 `key_color` 为单行或逐顶点 8 位 sRGB 三列颜色，`key_uv` 为逐顶点两列坐标。仅有颜色时不会伪造 UV。已有 UV 时保留密度与点序。改变密度会重新采样颜色，不能沿用旧顶点编号。
- `density` 为 1 至 5 的整体覆盖值，省略时逐件沿用原密度。`adjustments` 用原 key 指定 `offset_mm`（Form3D 坐标）、放样的 `span` 或二次曲面的 `curvature`。可用 `prefix` 区分多套来源。仅对缺少 UV 的部件使用 `unwrap`，按 key 指定 `resolution` 和 `padding`。新接缝会拆点，完成后重新取检查索引。
- 默认 `generic` 不解释角色专用控制。案例适配器 `nyxie_fusion06` 仅接受同名来源，`controls` 可覆盖表里的发长、脸宽、衣摆、背夹偏移等参数。不同角色的高度和部件号不得混用。

数据生成阶段仅需要测量表和系数。首次反求仍需原工程及其取色资料。安装环境按本机 Form3D 配置，出现 Three.js 检查时还要有它使用的 Node 与依赖。公开的 character-3d 技能本身不附带这些本地数据。

## 材质与灯光

`design.materials` 用最终部件名索引。已有手绘资源沿用 `base`、`normal`、`orm`、`emissive` 路径。底色与自发光按 sRGB 读，法线和 ORM 按数据读。ORM 依次使用红色遮蔽、绿色粗糙度、蓝色金属度。用 `emissive_factor`（线性 RGB）、`normal_scale`、`occlusion_strength` 调整强度。材质需要预先有正确的 UV。

| 设置 | 用途和边界 |
| --- | --- |
| `pattern` | 根据 UV 生成可平铺法线和 ORM，在 GLB 中嵌入两张图。织物 `weave`、纤维 `fibers`、拉丝 `brushed`。不能与显式 normal、orm 同时使用 |
| `size`、`repeats` | 贴图边长 64 到 2048 的二次幂。每方向周期为正整数，至少留 4 个采样点。比如 256 和 [8,32] |
| `relief`、`variation` | 法线起伏 0 到 2，遮蔽和粗糙度变化 0 到 1。保留原底色，金属度由材质控制 |
| `finish` | Form3D 的 `skin` 阴影柔化、`hair` 高光带、`metal` 亮边或 `cloth` 边缘散射。线性 `color`，`strength` 为 0 至 1。发丝和金属可调 `level` 位置与 `width` 宽度 |
| `design.lighting` | `key`、`fill`、`rim` 分别覆盖主光、补光、轮廓光。用 `direction` 指向灯位（glTF 世界坐标，Y 向上）、`color` 十六进制颜色和 `intensity` 非负强度 |

标准材质和贴图随 GLB 携带。附加效果放在材质的 `extras.form3dFinish`，灯光预设放在场景的 `extras.form3d.lighting`，由 Form3D 演播室读取。通用查看器可能忽略这两项。场景没有预设时沿用原有灯光。本机保留原始播放场景的导出仍不覆盖原材质。

## 检查真实文件

单独检查现有文件时无需建工程。下面是请求格式，替换为本项目的文件和网格名。

~~~json
{
  "op": "look_check",
  "path": "candidate.glb",
  "against": "baseline.glb",
  "requires": {
    "*": ["lighting"],
    "jacket": ["uv","normal_map","tangents","orm","occlusion"]
  }
}
~~~

- `against` 可省略。按默认场景中的同名网格和图元顺序比较，名称或拆分改变时先核对映射。返回实际引用的图片数量、通道、标量和缺项。`details:true` 可列出逐件数据。只查声明，不能据此判断两张贴图内容一致。
- `requires` 的 `*` 逐项要求全场景至少出现一次。指定名称时该网格每个图元都必须具备。可选通道见 `schema.look_check`，`normal_map` 和 `normals` 分别指法线贴图与顶点法线。`unlit` 表示文件明确指定忽略光照，`lit` 表示未启用该扩展，两者都不能证明查看器实际打了什么光。
- 普通流程将 `against`、`requires` 或 `details` 放进 `delivery.look`。单独 `rig_export` 和 `rig_check` 则使用 `look`。缺少硬性要求时返回 `fail`，不写本次 GLB。基准差异标为 `review`，供随后的人工判断。
- `appearance` 用 Three.js 读取材质和灯位，并从实际 GLB 缓冲区解出网格、顶点色、法线、UV 和贴图。已有角色的检查拆件沿用经验证的面和顶点对应。在同机位的正、侧、背三种固定检查光下比较。该步骤没有执行完整的角色渲染与合成，`runtime: "not_rendered"` 不代表成片效果通过。

## 正面保护和局部测量

~~~json
{
  "op": "feature_check",
  "rev": 3,
  "base": 2,
  "checks": {
    "aperture": {"kind":"front","part":"lid","vertices":[4,5,6],"max_shift_mm":0.02},
    "roots": {"kind":"root","part":"lashes","vertices":[0,1,2],"against":"lid","faces":[7,8],"max_gap_mm":0.1},
    "arc": {"kind":"curve","part":"lashes","vertices":[0,1,2],"views":[65.5,90,{"yaw_deg":0,"elevation_deg":20}]},
    "chain": {"kind":"plumb","pivot":{"part":"ring","vertices":[2,6]},"tip":{"part":"star","vertices":[3,7]}}
  }
}
~~~

编号和限值仅示意。普通 `build` 里用 `feature_check: {base, checks}` 检查最终修订。省略限值只报告测量，给出限值且超限时拦下交付，保留修订。

- `front` 要求基准与当前拓扑相同。分别量 XZ 的最大位移、Y 的最大纵深变化。它不检查眼白遮挡或透视。
- `root` 给出到指定三角面的最远采样点和最近面位置。支持指定背夹和发面。距离无符号，穿插另查 `contacts`。
- `curve` 沿有序顶点计算三维和各投影中的最大转折角，可给 `max_turn_deg`。侧视重合的线段列为待看。取点间隔影响读数，应对齐间距并核对实图。
- `plumb` 连接两组采样点的均值，按世界 −Z 测量静止偏角，可给 `max_tilt_deg`。该项不做动态求解。
