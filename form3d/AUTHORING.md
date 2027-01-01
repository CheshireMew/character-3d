# Form3D 参数建模、同机位选型与 Blender 回写

用 PowerShell 运行 `'{"op":"schema"}' | python -X utf8 -B -m form3d` 查询操作。命令行、常驻 JSON Lines 和 Python Session 使用同一套操作。单位为毫米，Z 向上，负 Y 是正面。原画中的宽度取自选定正面，侧面提供深度，遮挡处记录假设。模型参数用本角色的测量值。

当前角色与工作流程见[夜希静态分层审查](NYXIE.md)。原画配准、参数脸、手指、衣料、动作和 GLB 回读见[角色建模与播放检查](CHARACTER.md)。修改已有 Blender 角色仍按下文快照与回写流程保留控制器。

## 两个可以直接运行的示例

在 character-3d 根目录打开 PowerShell。使用 [requirements.txt](requirements.txt) 中的依赖。需要在本机登记好夜希 `Fusion10-Lite-R1`。每次使用新的任务目录，图像输出不会覆盖已有文件。

```powershell
$root = (Get-Location).Path
$py = 'D:\Tools\Python310\python.exe'
$dest = New-Item -Type Directory -Path .\artifacts\.temp\form3d\design-study
$original = $env:PYTHONPATH
Push-Location -LiteralPath $dest.FullName
try {
    $env:PYTHONPATH = $root
    & $py -B -X utf8 -m form3d --db eyes.f3d --file "$root\form3d\examples\eye-design.json"
    & $py -B -X utf8 -m form3d --db outfit.f3d --file "$root\form3d\examples\garment.json"
} finally {
    Pop-Location
    $env:PYTHONPATH = $original
}
```

[眼睛和头发](examples/eye-design.json) 分开检查虹膜与头发遮挡。[衣装和胸饰](examples/garment.json) 检查外裙、内层、短裙和胸前红宝石。两组相机使用本角色的实际尺寸。图片上的 `r0` 指当前检查工程的初始几何。

## 在固定拓扑上修改截面

```json
{"op":"create","sources":[
  {"kind":"profile","id":"head","source":"Illustrative cross-section study, mm",
   "sides":224,"steps":8,"sections":[
     [-79,4,6,6,-53,2],[-74,18,14,14,-47,2.2],[-60,37,36,34,-32,2.5],
     [-36,56,67,72,-9,3.3],[-16,64,81,84,0,4.2],[0,68,82,87,0,5],
     [28,70,86,90,0,4],[62,65,77,85,3,2.8],[92,47,58,62,3,2.4],
     [105,24,30,32,3,2],[109,4,6,7,3,2]],
   "ridge":[[-55,0,11],[-38,1,10],[-29,9,9],[-19,5,9],[1,0,10]]}
]}
```

- 每行 `[z, half, front, back, cy, power, cx?]` 依次为高度、半宽、正面深度、背面深度、中心 Y、前半圈超椭圆指数和可选中心 X。正面中点在 cy−front，后脑在 cy+back。power 为 2 时截面呈椭圆，变大时面中变平，太阳穴转折更陡。背面始终是椭圆。
- `ridge` 每行是高度、向前凸出的距离和影响半宽。鼻梁到人中的中线从侧面描，向左右平滑减弱。负 lift 表示内收。两端通常回到零。保持正面轮廓时仅改中线或眼高附近的 power，观察 35° 至 55° 的远眼留白。机位相同、单次改变一类量，定位根因后才组合。
- 相邻层按高度做保形插值。steps 是每段的间隔数，sides 是每圈点数，需为 4 的倍数。急转弯处要有足够的截面和周向采样。只有固定的采样位置会落成顶点。轮廓尖峰落在两层之间时，在创建前给尖峰补控制层。
- `reshape` 按从 0 开始的 row 改截面，或按 ridge 改中线。set 的值为目标值。位移检查采用 limit_mm。修改前后的参数化表面之差叠加到网格，保留此前笔刷位移。大幅换形时复查手工修形是否还合适。拓扑与采样密度在工程创建时固定。

## 固定相机批量比较

```json
{"op":"variants","base":0,"views":["front",45,"side"],"mode":"studio",
 "camera":{"center_mm":[0,0,10],"width_mm":220,"size":[380,380]},
 "choices":[
   {"label":"眼周更圆","edits":[{"op":"reshape","part":"head","row":5,"set":{"power":3.6},"limit_mm":12}]},
   {"label":"眼周更平","edits":[{"op":"reshape","part":"head","row":5,"set":{"power":6.5},"limit_mm":12}]}
 ],"out":"section-study.png"}
```

一列可以传 edits，或用 rev 放入已有版本。前者从共同基线新建提案，后者复用历史。选择内容用 only。每一行共享一台相机，不同视角使用同一宽度。references 可选，按行给原图路径或 null，按比例补边展示，精确配准仍用 [原画曲线工具](../scripts/reference_overlay.py)。报告里的 columns.x 与 rows.y 是每格左上角，拾取时减去它们再把相机原样传给 probe。相同可见几何、法线和样式的重复候选会跳过。锁定或超过移动上限时在 rejected 里看原下标及原因。没有可用候选会失败。不会替用户打分或启用。

单次最多 20 个候选、36 个机位，整张图限制 6000 万像素，按任务选视角。预览风格 anime 的样式只影响出图，渲染对比时有样式变更自动用 anime。`style` 编辑的 set 对现有字段增量修改，eyes 内字段可单独改，传空值 null 清除整组样式。diff.styles 单独列出样式差异。自建眼型的参数见[本地眼部绘制](eye.py)。夜希使用模型自己的眼部网格与贴图。

## 衣片和配件沿同一表面变化

父件声明在前。wrap 可依附 profile、loft 或上一层 wrap 的外面。span 是 [u0,u1,v0,v1]。u 从正前方向 +X 走一圈，封闭表面可跨零。v 从底排到顶排按网格行数归一化。开放衣片的 u、v 都在 0 到 1 内。它们是材料上的位置，不保证对应固定的世界高度或等弧长。腰带需固定在身体腰线时直接依附身体，或在换下摆时重新给它定位。

- wrap 的 samples 是横纵段数，closed 为 true 时环绕完整一圈。gap_mm 是内侧沿法线的偏移，thick_mm 为厚度。外层顶点在前，内层按相同顺序在后，边缘封闭。薄层应检查局部弯折处的碰撞。层间配对可用于 [layer_weights](../scripts/skin_tools.py)。
- drape 把 input 的 XY 平面范围放进 span，局部最低 Z 加上 gap_mm 确定底面，其余顶点保留相对浮雕高度。可用 mesh、file、sculta 或 processed。薄的徽章、刺绣适合弯曲，硬质大扣件要检查变形。不要把只有四个角的大面直接折到圆柱上，先加密。
- 用 reshape 改 span 或 gap_mm，wrap 还可改 thick_mm。改变上游网格会依照父子顺序重算下游贴合，编辑结果的 linked 列出实际位移。遇到锁定、超过限额或面翻转，整笔修改拒绝入库。这个检查不代替完整碰撞检测。动态服装仍需骨骼或模拟。

## 新建连续实体与裁口

```json
{"op":"create","sources":[
  {"kind":"processed","id":"collar",
   "input":{"kind":"field","cell_mm":2,"bounds_mm":[[-60,-60,-65],[60,60,75]],
    "shapes":[{"center":[0,0,0],"radii":[52,48,54]},
              {"start":[0,0,24],"end":[0,0,55],"radius_mm":17,"smooth_mm":8}]},
   "refine":{"edge_mm":1.2,"center_mm":[0,0,49],"radius_mm":26},
   "trim":{"point_mm":[0,0,49],"normal":[0,0,-1]}}
]}
```

field 将椭球和胶囊体按顺序做平滑并集。基于 libigl marching cubes 提取表面，再按场梯度把顶点拉回零等值面。采样框要包住实体，三轴总采样点数上限 300 万。过薄细节可能消失。processed 在新建时对独立静态输入先加密、再裁切，二者可只选一项。可省略定位球做全局加密。按共享边中点选区，细分保持相邻面接合。裁切保留法向一侧，留下开放切口。用 `{"op":"rims","part":"collar"}` 取当前版边线的有序顶点与毫米坐标，首尾相同表示闭合。适合生成滚边路径。拓扑变化只放在创建阶段，不能拿这些顶点编号去覆盖绑定网格。

## Blender 姿势回写

下节说明单姿势的局部修改。已知同一部位在不同姿势下需要不同的修正量时，用[多帧快照和随动回写](MOTION.md)。在原骨架和表情上叠加修正，每个对象可以单独关闭。

```json
[
  {"op":"capture","source":"actor.blend","frame":12,"out":"pose.npz",
   "parts":{"cuff":{"object":"Cuff"},"body":{"object":"Body","locked":true}}},
  {"op":"create","sources":[{"kind":"snapshot","path":"pose.npz"}]},
  {"op":"inspect"},
  {"op":"propose","base":0,"edits":[
   {"op":"brush","part":"cuff","vertex":2,"radius_mm":55,"delta_mm":[0,0.8,1],"limit_mm":2}]},
  {"op":"writeback","rev":1,"out":"actor-cuff.blend","mode":"key","key":"Cuff.Correction"}
]
```

要让间距或附着点随新动作和表情变化，直接用 [live_fit](MOTION.md#跨动作实时贴合)。下文的 capture 和 writeback 适合指定姿势的修形。样例中的对象和顶点需替换为实物。使用 local.json 里的 Blender 或显式给 blender 路径。capture 和 writeback 在后台打开源文件，禁用自动执行脚本。快照可选 anchor 对象，让正交机位与局部坐标一致。若生成依赖未保存的脚本状态，重开不一致会拒绝写入。

1. capture 返回 mapping。inspect 中 origin.binding 为 static、linear 或 readonly。旧快照仍能编辑和比较，回写要从最新源重新 capture。源文件路径、大小、修改时间、场景、视图层、采样帧和锚点用于检查来源。用同一完整对象做目标。选取材质时，跨材质共用顶点会被拒绝。
2. writeback 从第 0 版计算选中 rev 的累计位移。单个线性骨骼修改器按实际权重混合骨骼变换，再反求网格局部位移。只改涉及的点。重算拓扑的修改器、分段柔性骨、保体积蒙皮、共享网格、链接对象和接近奇异的变换均拒绝。不要靠清空修改器绕开检查。
3. 默认 key 在原相对形态键之外增加一个可关闭的修正键，保存时值为 1。它不会自动按表情切换。mesh 模式只允许没有形态键的对象。另存前后都检查采样帧目标对象全部顶点的位置，key 模式还检查关闭修正的结果。默认 tolerance_mm 为 0.002。源文件与已存在的输出不覆盖。返回 verified 只说明该帧的坐标，若重开失败，不采用错误中列出的输出。
4. 只写几何。视角修正、Form3D 预览样式和外部动画不写入。转回原角色用原材质查看，并按用途检查相邻姿势和已有表情。

只验证工具时可运行 `python -B -m unittest form3d.test_authoring form3d.test_patterns form3d.test_static_review`。需要验证 Blender 时，把空的任务目录路径传给 `python -B -m form3d.test_writeback`，生成一个带双骨权重和已有形态键的袖口、一个静态配件和一个只读对象，测试另存并重开。
