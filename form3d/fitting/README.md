# 从原画和线稿到静态候选

从原画中找结构，固定相机，分开量外轮廓和遮挡，再对同一份几何试几个改法。正面、背面和侧面要同时约束这份几何。姿势、表情和动作等到静态模型定稿再查。生成的线稿有可能漏画一条飘带、把五角星画成四角、把两层裙摆画成一层。先回看原图，再决定哪些线可以进入求解。

## 用本机夜希复现

在 `character-3d` 目录运行。下列例子需要已经登记的 `nyxie / Fusion10-Lite-R1` 及本机 `artifacts` 中的原画、标注和发束图集。Python 依赖见 [requirements.txt](../requirements.txt)，光照视频还用到本机 FFmpeg。运行时不下载角色、模型或素材。各输出名需要是新路径。

```powershell
$p = 'D:/Tools/Python310/python.exe'
$dir = 'artifacts/.temp/form3d/nyxie-study'
New-Item -ItemType Directory -Path $dir -Force | Out-Null
$db = "$dir/work.f3d"
$OutputEncoding = [System.Text.Encoding]::UTF8
function Invoke-FormStudy($request) {
    $request | ConvertTo-Json -Compress -Depth 60 | & $p -X utf8 -B -m form3d --db $db
}
$read = Get-Content -Raw -Encoding utf8 form3d/examples/nyxie-read.json | ConvertFrom-Json
$read.out = "$dir/drawing.png"
Invoke-FormStudy $read
Invoke-FormStudy @{op='create';sources=@(@{kind='studio';character='nyxie';version='Fusion10-Lite-R1';split_iris=$true})}
$cfg = 'form3d/examples/nyxie-structure.json'
$fit = Invoke-FormStudy @{op='structure_fit';base=0;config=$cfg;out="$dir/compare.png";enqueue=$true} | ConvertFrom-Json
$fit
Invoke-FormStudy @{op='review_queue'}
```

在返回值中读 `rev` 和 `audit.views`。没有安全候选时查看 `actions[].trials` 的拒绝原因。`head` 不会随求解改变。需要单独复查时向 `structure_audit` 传 `base`、`rev`、`config`，可加 `out` 和 `enqueue`。检查文件已存在或审查中断时，改用新文件名复查已有候选，无需重复求解。

```powershell
$shot = Get-Content -Raw -Encoding utf8 form3d/examples/nyxie-light.json | ConvertFrom-Json
$shot.out = "$dir/light.mp4"
$shot | Add-Member -NotePropertyName rev -NotePropertyValue $fit.rev -Force
Invoke-FormStudy $shot
```

独立裁片试样可以在没有夜希资产的情况下运行。它在新的工程中生成三张有厚度的裁片和包边，适合调整褶线。已绑定角色的真实网格用上面的流程检查。

```powershell
$cut = Get-Content -Raw -Encoding utf8 form3d/examples/nyxie-cut.json | ConvertFrom-Json
$cut[-1].out = "$dir/layers.png"
ConvertTo-Json -InputObject $cut -Depth 60 -Compress | & $p -X utf8 -B -m form3d --db "$dir/cut.f3d"
```

## 哪些图能进入求解

1. 用 [reference_read](../examples/nyxie-read.json) 将原画和生成线稿配准到相同构图。`crop` 先裁切，`zones[].box` 在裁后的原画上给出左、上、右、下。`outline` 量轮廓，`ink` 取墨线，`edges` 取明暗交界，`gold`、`lavender`、`iris` 或 `color` 分离色区。`sequence` 横向查双飘带，纵向查吊坠。`cross_px` 用于排除细链，`bridge_px` 容许短断线。只统计可辨识的色块或宽段，图上的说明箭头和高光也可能形成误报。
2. 看旗标对应的局部。两种图都遗漏的部件要用原始视频的静帧或另一视角核实。单张图无法唯一决定后片的深度。外裙后中尖点要能从背面沿包边一直追到侧片。先看分开的内外层，再看前方被遮住的区域。
3. [检查方案](../examples/nyxie-structure.json) 的 `only` 包含会挡住目标的网格，`focus` 指定这项检查约束哪次编辑。固定 `size`、`width_mm`、`center_mm` 和 `view`。`targets` 是每项可接受的下界、上界和可选的误差单位。`protect` 限制相对基准的变化，`watch` 用于越小越好的指标，超过指定增量就提示复查。`usage: "holdout"` 的视图在选出候选之后才参与检查。也可用工程内 `design.structure` 和已登记的参考视图。
4. 至少两个不同方向才能求解。先尝试各个 `strengths`，剔除翻面、新增穿插、接合分离和超出保护范围的结果。按区间外误差选候选，同分时优先小改动。保留所有强度的结果与拒绝原因。`out` 生成原画、基准、候选、投影线和差异图。红色是参考独有，蓝色是模型独有。缺少参考时没有可解释的红蓝差异。

`missing` 为参考线中找不到邻近模型线的比例，`extra` 反向计算。`line_error_mm` 使用参考像素到最近模型线的距离，封顶为像素容差的五倍，再按正交相机比例转成毫米。标注只画了少数几根线时，不能用模型其余全部线条评判造型。这里的毫米指投影平面上的距离。

### 检查生成线稿

作为目标的生成图标记为 `generated: true`，在同一个 `reference` 中给出 `source_art`。求解前会用这一机位实际采用的图和裁切重新检查。缺少原画、数量有误、轮廓差异过大时会返回问题区域并停止该次求解。没有标记的外部图片无法自动溯源。

```json
{
  "image": "bow-ink.png",
  "mode": "ink",
  "generated": true,
  "source_art": {
    "image": "bow-original.png",
    "zones": [
      {"name":"两条飘带","mode":"lavender","test_mode":"ink","sequence":"horizontal","box":[20,120,400,220]}
    ]
  }
}
```

对细链上的吊坠，原画可用 `shapes: "filled"`，线稿用 `test.shapes: "enclosed"`。只对比挂点轴线附近有一定宽度的主体，忽略旁边的发束和细链。凸包角数和填充比例能提示星形与十字轮廓的差异。它不能仅凭四个端点判定四芒星与细十字完全一致。

## 按结构修改

| 问题 | 改动与保护 | 下一轮判断 |
|---|---|---|
| 眼角旁的侧发折弯 | `locks` 从发根到发梢输入导线，固定最上两站，计算重力、拉伸与弯曲并传到整束。`hold` 保护眼睑、头皮和发饰连接。 | 同时检查正、侧面的倾斜、轮廓缺口和新增接触。侧发变直而轮廓仍缺失时，检查分缝、主束宽度和后脑体积。 |
| 外裙鼓起，后片像单独挂上去 | [panel.cut](../examples/nyxie-cut.json) 的 `rails` 从前往后记录方位角、摆高和褶深。`stations` 从低到高记录高度、半径、褶深倍率和后倾角。腰部收拢，沿同一条纵向褶线过渡到下摆。 | 先核对正面开口、背面阶梯和侧面重心，再看连续包边。里层独立设置厚度、宽度和长度，后中尖点属于后片下摆。 |
| 已有裙子穿插 | `drape` 固定腰线和接缝，结合重力、边长、弯曲、长距离牵引和邻层约束。`suspension` 让里外层共享展开和下垂，`support` 控制短裙及荷叶边松弛量，`yoke` 为后腰预留布量。 | `plies` 对指定布片查自身和两两相交。新增碰撞处尝试局部一致的仿射变形，最多修正六次，每次都重查三角面。`contacts` 保护其余部件。保留原有交点数量和新增面对应关系，不能据此宣称原网格无穿插。 |
| 侧面眼白小，睫毛漂浮 | `eye` 在眼区一起调整脸缘、眼白、虹膜和眼睑的前后深度，`tilt` 控制倾角，`sag_mm` 控制弧度，`corner` 改眼尾。`join` 在嵌接处按原交线约束两层位移。 | 看正面眼宽、斜面虹膜中心、侧面可见眼白面积比及中线宽度。`arc_mm` 是可见深度剖面的弓高，`depth_step_mm` 是相邻像素最大深度跳变。`rim_error` 检查可见虹膜两边中段的折角。接缝允许换相邻面，必须同时查原交点残差和接触范围漂移。 |
| 金饰像塑料，里衬被吃掉 | `material_reel` 固定模型和机位，移动灯光。用 [夜希的四个局部](../examples/nyxie-light.json) 连续检查金属、宝石、布面和半透明里衬。 | 检查高光是否沿弧面移动、布面是否仍有整条镜面反光、透叠顺序有无跳变。预览不改写 Blender 材质，亮度变化不等于审美通过。 |

这些设置给出静态形态候选。遇到几何本身不支持的褶形或发量时，回到裁片或发束重新设计。继续扩大变形强度会破坏相邻部件。

## 自动停止与复审

当相应机位全部达标时，求解器直接跳过该部件，返回 `within_targets`。若全部候选都被拦截，返回 `no_safe_trial`。若有安全候选但相对基准没有改善，返回 `no_gain`。这三种情况都不会为该部件保存无效改动。其他部件仍能继续试算，留出机位仍可登记复审问题。

## 复审与动作放行

`enqueue` 把超出目标或出现退步的检查写入 `review_queue`。同版同视角同部件的未完成问题复用已有任务。按原始顺序取 `next_id`。将每个问题的成因、改动部位和受保护部位交给制作者。再按[静态复审步骤](../NYXIE.md)用 `static_review` 提交新图。由未参与该部件制作的人或外部 Agent 给出 `review_verdict`。改动后用原有机位重审。相同输入不重复盲试，若没有安全候选，保留原版并依据拒绝原因换方法。缺少机位、原始结构有歧义或参考互相矛盾时写明阻塞条件。自动量测不会代签，复扫无旗标也不会关闭原任务。

工作工程用于出候选。只有决定采用的版本才进入整体独立复审。对最终播放文件用另一份新建的检查工程，避免把旧工程的批准沿用到已修改的角色。下面两条命令之间必须完成真实的独立复核。

```powershell
& $p -B -X utf8 -m form3d studio review --character nyxie --version Fusion10-Lite-R1 --project "$dir/release.f3d" --out "$dir/full.png" --author "实际制作者"
# 独立复核人在这份工程上查看图片，按本轮任务号和版本提交 review_verdict。
& $p -B -X utf8 -m form3d studio approve --character nyxie --version Fusion10-Lite-R1 --project "$dir/release.f3d"
```

必须有完整、未裁切的正侧背，所有任务通过，证据文件和模型版本仍然一致。Studio 的动作规划、编排、检查、播放及渲染，工程内按 `clip` 出图、动作审查和带动作文件输出都会检查放行条件。静态灯光检查、查询动作目录、单姿势检查和内部数据自检可以在制作期间使用。

工程内的 `motion_review` 以及当前修订的 `fit_review.clips` 默认要求整体放行。制作阶段仅测量贴合时可为后者传 `diagnostic:true`。非当前候选版的贴合采样默认采用诊断模式，自动构建待复审时也会标记诊断。诊断数据不能用作放行凭据。整体放行要求图片中有候选模型的着色列，单独的线稿、参考图或基准图只能用于局部诊断。

## 参考方法

- 导线按中心线弯曲和小步推进的思路实现。参考 [Discrete Elastic Rods](https://www.cs.columbia.edu/cg/rods/)、[Small Steps in Physics Simulation](https://matthias-research.github.io/pages/publications/smallsteps.pdf) 和开源 [PositionBasedDynamics](https://github.com/InteractiveComputerGraphics/PositionBasedDynamics)。这里采用静态近似，未引入整个动力学引擎。
- 投影差异使用 [OpenCV 距离变换](https://docs.opencv.org/4.x/d7/d1b/group__imgproc__misc.html)，几何相交使用 [libigl](https://libigl.github.io/tutorial/) 的 CGAL 接口。检查终态网格，不做连续时间碰撞证明。
- 眼裂、虹膜与遮挡分开量测的思路参考 [Flexible Eye Design for Japanese Animation](https://history.siggraph.org/wp-content/uploads/2022/08/2020-Talks-Derouet-Jourdan_Flexible-Eye-Design-for-Japanese-Animation.pdf)。当前保留原 UV 和面索引。
- 光照参考 [Filament 的金属与布料模型](https://google.github.io/filament/main/filament.html) 和 [深度剥离](https://developer.download.nvidia.com/SDK/10/opengl/src/dual_depth_peeling/doc/DualDepthPeeling.pdf)。高光使用 GGX、Smith 和 Schlick 近似，布料用 Charlie 分布，透明层按深度逐层合成。
