# 曲面雕刻

对已有三角网格局部修形。头发、眼睑、衣褶和硬表面都用同一套操作。Form3D 保存曲线、截面、视图约束和每层的位移。Blender 里每个图层对应一个几何节点修改器，可以单独开关或调整强度。精确修改控制点时，在 Form3D 更新对应图层，再另存一个 Blender 文件。

## 打开白发骑士示例

在 character-3d 根目录运行以下 PowerShell 命令。示例工程只收录两对侧发和发卡，完整角色在同目录的《白发骑士-曲面雕刻.blend》。画面左侧的主发束对应 main，画面右侧的 pair 由 main 镜像生成。

```powershell
$db = 'artifacts/白发骑士/身体移植/Form3D曲面雕刻/侧发雕刻.f3d'
'{"op":"surface_layers","part":"main"}' | & D:/Tools/Python310/python.exe -B -X utf8 -m form3d --db $db
```

以下请求只预览关闭一层对几何的影响，不改工程。基线编号取自上一步返回的 rev。去掉 preview 会保存候选版本，使用 `{"op":"apply","rev":3,"if_rev":2}` 采用对应版本。也可在提交时指定 `activate:true`，只有基线仍是当前版本时才会生效。

```json
{"op":"surface_sculpt","base":2,"part":"main","preview":true,
 "layers":[{"id":"中段薄边","enabled":false}]}
```

## 使用自己的模型

1. 已有 Blender 文件可直接捕获。GLB 先执行 `{"op":"surface_import","source":"panel.glb","out":"panel.blend"}`，从返回的对象列表里选取需要的网格。导入使用 Blender 的 glTF 导入器，合并可合并的同位置顶点。后续索引以导入后的网格为准。
2. 在新工程里依次执行下面的请求。对象名与实际文件一致，部件名自定。建议捕获整个对象，到工程中再限定区域。接触物也可一起捕获并设为 locked。
3. 用 surface_guides 恢复局部曲线，用 surface_sculpt 提交调整。已有工程可从这一步开始。
4. 对快照工程执行 `{"op":"surface_blend","rev":1,"out":"panel-sculpt.blend"}`，按实际候选版本号另存。直接用原文件中的材质、UV、形态键和骨架。源文件需保持原路径和捕获时的状态。所有输出都使用新文件名。

```json
[
  {"op":"capture","source":"panel.blend","out":"panel.npz","frame":1,"uv":true,
   "parts":{"panel":{"object":"geometry_0"}}},
  {"op":"create","sources":[{"kind":"snapshot","path":"panel.npz"}]}
]
```

也可用 `python -m form3d --db panel.f3d --file job.json` 运行请求或请求数组。MCP 对应 form3d_surface_import、form3d_surface_guides、form3d_surface_sculpt、form3d_surface_layers、form3d_surface_blend。form3d_surface_start 合并捕获和建工程两步，参数与 capture 相同，用 snapshot 指定快照路径。已启动的旧 MCP 进程需要重新连接才能发现新工具。

## 从网格恢复曲线并修改

坐标和距离统一用毫米。region 可用 faces、vertices、box_mm 选取三角片，再用 seed_mm 选择连通区域，radius_mm 限制沿表面的距离。切口处共享顶点固定，border_mm 指定过渡宽度。axis 从起点指向终点，across 从一边指向另一边，厚度正向取二者叉积。省略时按主轴估计。range_mm 是沿归一化 axis 投影的起止坐标。截面中出现多个环或分叉时，缩小选区，分别处理各分支。

```python
from form3d.session import Session

region = dict(axis=[0,0,1], across=[1,0,0], box_mm=[[-4.1,-5,-8.1],[4.1,5,8.1]], border_mm=1)
with Session("panel.f3d") as s:
    guides = s.execute(dict(op="surface_guides", part="panel", rev=0,
                            region=region, steps=9, samples=49))
    arc = guides["bezier_mm"]["center"]
    arc[len(arc)//2][1] -= .15
    mid = guides["sections"][4]
    mid["profile_mm"][24][1] -= .04
    proposal = s.execute(dict(op="surface_sculpt", base=0, part="panel",
        limit_mm=.8, region=region, layers=[
            dict(id="弧面", tool=dict(kind="reshape", rail="center", bezier_mm=arc)),
            dict(id="中段截面", tool=dict(kind="section", stations=[dict(t=0),mid,dict(t=1)])),
            dict(id="压线", tool=dict(kind="groove", bezier_mm=guides["bezier_mm"]["valley"],
                                     width_mm=2, depth_mm=.06, ends=[.2,.3]))
        ]))
    print(proposal["rev"],proposal["delta"])
```

五条引导线为 lower、upper、center、ridge、valley。前两条是横向两端，后两条是截面厚度方向的极值。reshape 移动中线会带动整个截面，调整单边时对侧保持原位。建议直接修改返回的三次贝塞尔控制点，每段依次为端点、出柄、入柄、端点，相邻段共享端点。

section 的 stations 以 t 从 0 到 1 递增。任意位置均可指定局部二维折线 profile_mm 或二维三次曲线 bezier_mm，以原截面中心为原点，从横向最小处开始，闭环先沿厚度正向行进。保留返回的 center_mm 可以直接改局部轮廓或平移中心。也可给 scale 宽厚倍率、offset_mm 平移和 twist_deg 旋转。两站之间平滑过渡，站点范围以外保持端站的变形量。端点不动时给出 t 为 0 和 1 的空站。

## 笔触、保护与图层

每层都有唯一 id。tool.kind 支持 raise 隆起、groove 压凹、flatten 削平、narrow 收窄、sharpen 锐化和 bend 定向弯曲。三维 bezier_mm 投到表面，width_mm 是完整宽度，depth_mm 是深度或最大修正量。direction 默认沿法线，bend 必须指定方向。ends 是两端渐变占笔触长度的比例。snap_mm 限制控制线离表面的最大距离，默认半宽。细节受原网格密度限制。

首版给出总位移上限 limit_mm。region 可按层单独指定。层内 span 与 fade 控制沿选区轴向的作用区间及两端渐变。protect 可指定 vertices 或 parts、radius_mm 和 fade_mm，按顶点到保护物表面的距离衰减。整体保护和层内保护同时生效。

mirror 例如 `{"part":"pair","axis":"x","offset_mm":-3.7786884}`。省略 part 时在同一网格上镜像，只选一侧并避开中线。需要镜像位置存在一一对应的顶点，默认容差 0.001 mm。保护区在源侧计算，结果同步到另一侧。初始镜像、整体保护和默认选区随工程保存。

所有层从同一个原始网格计算，再按强度叠加。已有 id 只改 enabled 或 strength 时可离线重放。更换曲线或参考图时，提交该 id 和完整的新 tool。预览会检查合成后的最大位移和三角面翻转。其他操作若改变同一网格的拓扑或位置，需从原版本继续。

## 原画校准

以下为一层 tool。正面和侧面共用同一组三维控制点，正面的 weight 较高。marks_px 每项为归一化站位、横像素、纵像素。也可传 image 让系统在指定引导线附近寻找边缘。多个视角需事先对齐相机和画幅。

```json
{
  "kind":"fit","pin_ends":[true,true],
  "views":{
    "front":{
      "camera":{"view":"front","size":[800,800],"center_mm":[0,0,0],"width_mm":32},
      "image":"front.png","weight":6,"snap_px":8,
      "traces":[{"rail":"lower","role":"auto","span":[0.2,0.85]}]
    },
    "side":{
      "camera":{"view":"side","size":[800,800],"center_mm":[0,0,0],"width_mm":32},
      "weight":1,"traces":[{"rail":"center","marks_px":[[0.3,405,490],[0.7,405,310]]}]
    }
  }
}
```

auto 根据投影视线、部件边界和局部明暗推测类型。outline 和 seam 参与轮廓拟合。groove 只有给出 groove_mm 和 width_mm 才会压入。shade 只计数。遮挡与匹配不明确的位置跳过。手工标记用于明确的位置约束，不受自动可见性判定限制。自动判别无法确认原画的美术意图，可显式指定 role。

顶部相机用 top。usage 设为 holdout 时仅测量，preserve_view 设为 front 时这一层只允许沿正面视线移动。pin_ends 分别固定拟合两端。before 和 after 比较同一批观测，自动线按法向偏差计，手工点按平面距离计。结果只代表所选线条。

Blender 写回在修改器栈末尾追加静态位移，并检查原始点序、开关效果和捕获姿势的落点。上游改变拓扑、重排顶点或丢弃必要属性时会停止。工程里的数值适用于捕获姿势，未对其他姿势进行变形补偿。

## 固定原画与保护投影

用同一份 `guide` 作为 `look_study.guide` 和各自同机位 `fit.views.front.guide` 的值。角度或画幅变化时重新定点。图已经对齐则省略 anchors，只给排除区。以下坐标仅演示数据格式。

```json
{
  "anchors": {
    "left": [[100, 200], [250, 400]],
    "right": [[300, 200], [550, 400]],
    "neck": [[200, 400], [400, 700]]
  },
  "max_error_px": 2,
  "exclude": {
    "错误的发拱": [[150, 30], [250, 30], [260, 70], [140, 70]],
    "原画遮挡": [60, 80, 86, 100]
  }
}
```

- 每一对按原画、机位排列。原画坐标从原图左上角起算，fit 有 crop 时按裁后图。只做等比缩放、旋转和平移，所有候选复用一次配准。仅两对时没有独立残差可验证比例。给出 max_error_px 时，任一固定点超过上限就停止。透视差异需先换合适的机位。
- exclude 按原因给原画矩形或多边形。自动找边会避开无效采样区，连续凹槽在遮挡处断开。显式 `traces[].marks_px` 仍用机位坐标，落在无效区的点跳过并计入 excluded。只有已核实的线才传 marks_px，手绘方向提示只用于选择轨道和范围。排除区不锁定顶点，样条仍可在该段平滑过渡。
- 对 fit 层，before 取该栈的原始几何，current 取本次请求的 base，after 取所有层合成后的候选。worst 给轨道、沿程位置、投影和目标坐标。mode 为 normal 时只量法向偏差，point 量两点距离。

在 `surface_sculpt` 顶层加入以下字段可以保护已认可的机位。按需求确定上限。修改侧面时可配合单个 fit 层的 `preserve_view` 使用。

```json
{
  "view_limits": {
    "正面眼角": {
      "camera":{"view":"front","size":[800,800],"center_mm":[0,0,0],"width_mm":180},
      "rev": 2, "max_px": 0.6, "box_px": [180,320,620,520]
    }
  }
}
```

不填 rev 时固定为首次指定该规则时的 base。省略 box_px 时检查整幅。比较同拓扑的源部件及其镜像侧，纳入两个版本中任一个落在区域内的顶点，包括被挡住的点。结果含最大移动量、部件、顶点和起止坐标。它不检测材质、遮挡变化或面间碰撞。预览阶段检查每项 passed，正式写入时超限拒绝保存。后续 surface_sculpt 省略 view_limits 继承整组，明确提供时整组替换，空对象解除。换掉参考原件或排除范围时要重新提交受影响层的完整 tool，只改强度会重放原有位移。

## 材质、灯光与原画对照

这些操作可在无工程时使用。通过 MCP 调用时，操作名前加 `form3d_`，参数省去 `op`。

用 `look_inspect` 传入 `source` 指定的 Blender 文件，获取材质、对象、已命名的节点和灯光。用 `look_blend` 指定同一源文件及新的输出路径。材质按数据块名设置，灯光按对象名设置。以原始文件为起点分别试色可以避免叠加多次修正。

```json
{
  "op": "look_blend", "source": "source.blend", "out": "variant.blend",
  "materials": {
    "Enamel": {
      "tint": [0.99, 0.99, 1.02], "roughness": 0.4,
      "normal": {"direction": [0, -1, 0.3], "strength": 0.05},
      "shade": {"direction": [0, -1, 1], "range": [0, 0.95], "gain": [0.9, 1.02]},
      "outline": {"width": 0.42, "strength": 0.5, "color": [0.2, 0.13, 0.25]}
    }
  },
  "lights": {"Key": {"energy": 50, "color": [1, 0.95, 0.92], "use_shadow": true}}
}
```

颜色使用线性 RGB，方向使用世界坐标。颜色修正支持顶层 Principled、Diffuse 和 Emission 节点。粗糙度只改 Principled 的未连接输入，已有法线连接会阻止法线覆写。使用 `inputs` 列表可直接修改指定节点的未连接输入，每项填写 `node`、`socket` 和 `value`。

默认修改共用材质。局部试色时在 Enamel 内加 `"objects":["Clip.L","Clip.R"]`。这两个对象使用同一份新材质，其他对象仍沿用原材质，网格继续共享。查看返回的 scoped 获取实际新材质名，在新文件上继续修改时按新名调用。该限制只作用于列出的材质，场景灯光仍影响全局。

发面细纹可加 `"flow":{"across":19,"along":1.3,"depth":0.025}`，默认按渲染 UV 排列，也可用 `attribute` 指向沿发束排布的矢量属性。描边默认根据视线夹角衰减，指定 `attribute` 时改用表面到边缘的距离值，宽度单位随该属性。可用 `weight` 指定额外权重属性。局部阴影可加 `"shadow":{"attribute":"occlusion","strength":0.65,"color":[0.5,0.4,0.4]}`，需要网格已带遮蔽权重。

固定相机和渲染设置，依次只改变一个因素再渲染。将已经对齐的图交给 `look_study`。

```json
{
  "op": "look_study", "reference": "ref.png",
  "regions": {"fringe": [531, 289, 718, 599]},
  "stages": [
    {"label": "初始", "image": "before.png"},
    {"label": "材质", "image": "after.png", "change": "增加顺向细纹"}
  ]
}
```

区域使用机位坐标，从左上起算，按左、上、右、下填写，不含右下边界。透明背景按白色合成。coverage 只计有效区，排除边缘留出滤波半径。tone 为 RGB 区域均色的平均绝对偏差，contrast 和 detail 分别表示亮度反差、局部纹理强度与参考的差距。edges_px 是双向最近边线距离的均值，最多计 12 像素，两边都无可检测边线时省略。gain 相对上一步，baseline_gain 相对首版，正值表示更接近原画。多项同时变化时，只能判断合并效果。

需要测量比例时，在请求顶层加 `"marks_px":{"tip":[260,160]}` 表示原画点，每个 stage 同样给出自己机位的实测坐标。所有阶段点名相同，测量点不要再用作锚点。返回 marks 中 offset_px 是模型减去配准后原画的坐标，向右和向下为正。distance_px 是偏移距离，baseline_gain_px 是与首版相比减少的距离。

本机有白发骑士素材时，在 character-3d 根目录运行 `python -X utf8 -B -m form3d --file form3d/examples/knight-front.json`。该例比较历史版本，排除原画发顶的错误拱起。它只读三张已有单图，不写回项目。用于其他角色时请重新选择原图、机位和区域。
