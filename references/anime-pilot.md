# 二次元造型、眼睛与动作

已有模型沿用用户选定工程。创建候选时先确定是在改真实几何、绘制眼神，还是处理某个镜头下的视觉效果。每次选一种可判断的改动，回看正面与最容易退步的斜面。只要求静态造型时无需生成步态、启动模拟或输出视频。

## 按需要选择入口

用户点名按 Anime Pilot 或原作者 Claude Skill 制作时，先看 [Form3D 版型与逐束描摹](../form3d/PILOT.md)。按用户指定的范围采用原建模、绘制和检查方法。若改用自己的角色，重新量取尺寸和分叉，保留原图对应关系。反馈时区分载入原版 GLB、从代码重建原角色和在目标角色上实际完成的工作。

| 要解决的问题 | 推荐入口 | 交回什么 |
|---|---|---|
| 需要复现原版型或改变轮廓 | anime-template、anime-build、anime-sheets | 头脸截面、发束共边、衣褶和亮斑表，以及可编辑工程 |
| 刘海或鼻唇随转面失真 | style.pilot、anime-check 的 turn | 与无修正几何对照的固定尺度转面图 |
| 单束边界或亮斑不对 | locks、retrace、bands | 两侧共用的边界、各自分支和独立亮斑，复看相邻束 |
| 服装和头发需要分层避让 | anime-physics 或 anime-motion 的 dynamics | 同姿势静态与模拟对照、碰撞点和可重开的动作 |
| 正面和侧面接近原画，斜面远眼过窄 | Form3D profile 的 power，或现有 Blender 头模的局部形体调整 | 眼高截面与 35°、45°、55° 中有代表性的角度 |
| 比较几个眼尾或虹膜方案 | Form3D style 和 variants | 同机位多列图、候选版本号和各列参数 |
| 下摆与滚边、腰带与饰件分家 | Form3D wrap 和 drape | 只改上游参数，检查联动后各层间距 |
| 抬臂时出现局部穿插 | Form3D capture、propose、writeback | 有对应关系时另存可关闭修正键，回看静置和受影响姿势 |
| 固定镜头眼部图案、连续眨眼 | anime-eyes 和 look_tools.eye_sequence | 透明序列和可独立替换的眼部材质 |
| 需要走跑或衣物拖尾 | anime-gait 和 anime-motion | 指定骨架的新工程，步态、摆动分属独立 NLA 轨道 |

Form3D 的输入格式和可运行例子见[参数建模与 Blender 回写](../form3d/AUTHORING.md)。这里不要求安装 Clay。眼睛与实时预览需要 ModernGL、Pillow 和 OpenGL 3.3。步态采样使用能直接运行 .mts 的 Node 和 Three.js。本机复用 D 盘的 Node 24 与 Three.js。独立环境可以在 Node 搜索路径提供 three，或在本机 local.json 的 three 字段填写 three.cjs 绝对路径。Blender 路径沿用项目设置。

## 先确认哪些线来自原画

- 参数表标明图号、取值方向和毫米比例。正面给出眼高、眼角间距和可见半宽，侧面确定前后关系。把被刘海遮住的眉毛、耳后宽度等估计值单独标记。测不准一处时才试几组值。保留上一版和每列参数，不用图像重合率给神态排名。
- 眼睛先对齐内外眼角、上眼睑转折、瞳心和可见虹膜，再看高光。关掉视角修正，单独看无贴图的表面。已带真实眼球、眼睑、眉毛的角色，避免再叠一份同位置的完整眼睛。
- 侧面失真先按[眼周截面](modeling.md#从裸头到带发的脸)检查网格。仅在目标允许随视角改变画法时开启修正。模型交付时分开说明真实形体和运行时绘制的范围。

## 原版型的转面和材质

用裸头截面校准鼻尖、嘴唇、耳根和眼眶。加上发帽与分区发束后，再看头骨转向时刘海是否遮住眼尾、远眼是否跳变、鼻唇描边是否连贯。需要时在原图高度分别标注亮斑上下边、中间弧度和尖角。用同一机位对比原来的工程和提案，确保高光跟着发束走。不要把一张固定视角的亮斑图当作多角度材质。

原版型自动使用视角联动，调用示例见 [眼睛、脸颊与轮廓](../form3d/PILOT.md#眼睛脸颊与轮廓联动)。下面的独立眼型预览适用于已有头模的局部设计，只有显式指定 pilot 才会同时使用原版脸部与轮廓着色器。

## Form3D 的 anime 预览

下面是基于已有头部的单次提案。坐标沿用工程毫米坐标，先从 inspect、probe 和实际头部尺寸确定数值。

```json
{"op":"propose","base":0,"edits":[
  {"op":"style","part":"head","set":{
    "base":"#ffe5d8","shade":"#dea59c","rim":"#181520","threshold":0.35,
    "face":[0,-42,0,32,1],"cheek_mm":0,
    "eyes":{"tilt":3,"opening":1,"iris":1.05,"pupil":1.1,"hue":"#436ebe",
            "gaze":[0,0],"highlights":1,"closed":0,"brow":0,"brows":1,"correction":0}
  }}
]}
```

在 render、compare 或 variants 里指定 `"mode":"anime"`。base、shade 和 rim 是亮面色、阴影色与边光增量，threshold 决定两档明暗的分界。描边按屏幕深度变化绘制。正面朝负 Y，face 五项是中线 X、绘制区后界 Y、眼高 Z、瞳心到中线的距离、眼睛图案缩放。只在 Y 小于后界的脸面上画眼睛。面部应独立选取，避免投到耳朵和其他零件上。

| 参数 | 用途 |
|---|---|
| tilt、opening | 眼尾倾角 −25° 至 25°，眼裂开度倍率 0.35 至 1.4 |
| lids | 两个数分别调上、下睑中部高度，范围 −5 至 5，眼角固定，闭合时回到共同闭合线 |
| iris、pupil、hue | 虹膜尺度 0.35 至 1.6、瞳孔相对尺度 0.1 至 2.2、可选虹膜色 |
| closed、brow、brows | 闭合程度 0 至 1、眉毛上下位移 −8 至 12、眉毛可见度 0 至 1 |
| gaze、highlights | 眼神横纵偏移，每轴 −12 至 12，以眼睛图案缩放前的毫米计。高光强度 0 至 2 |
| correction | 0 关闭侧面眼形修正，1 完全启用。转侧时逐渐收窄近眼虹膜、提高眼尾并淡出远眼 |
| cheek_mm | 可选的近侧脸颊后收量 0 至 20 mm，在顶点着色阶段生效 |

无论是否启用侧面眼形修正，预览中的虹膜和几层高光会按相机方向以不同幅度移动。工程保留眼睛参数。拾取、几何量测、OBJ 和姿势回写只看原始几何。模型交付到其他运行端时需移植着色器或使用合适的贴图。视角修正关闭后再判断几何是否成立。

## Blender 眼睛序列

在仓库根目录运行，目标文件名或序列帧需尚未使用。示例目录可换成本次任务已有目录。

```powershell
$py = 'D:\Tools\Python310\python.exe'
& $py -B -X utf8 scripts/run.py anime-eyes --file examples/anime/blink.json --out artifacts/.temp/form3d/blink
```

[眨眼示例](../examples/anime/blink.json) 中的 params 为共同参数，frames 每项覆盖本帧变化。slant 是投向观察者的水平、垂直方向分量，范围 −1 到 1，控制高光视差。gaze 控制注视。需要镜头固定的平面眼睛时可令 slant 不变。按交付帧率安排眨眼，避免把九帧样例当成固定时长。

在已有 build 或 patch 脚本中，对已做好正面 UV 的独立眼部贴片使用以下调用。图案覆盖横向 144、纵向 72 个设计单位，中心位于双眼中点。使用直通透明度的 sRGB PNG。要嵌入现有脸部材质时只取眼部颜色和透明度接入原有节点，保留原皮肤和已有表情控制。

```python
from look_tools import eye_sequence
material = eye_sequence("Blink", first_png, frames=9, start=1, cyclic=False)
eye_patch.data.materials.append(material)  # 独立、无材质槽的贴片
```

这是预先生成的逐帧纹理，随相机自由转动的实时眼睛仍须使用目标端着色器。检查中性、半闭和闭眼时的眼角与睫毛，再检查注视方向和眼睑对虹膜高光的遮挡。

## 步态和衣摆

```powershell
$py = 'D:\Tools\Python310\python.exe'
& $py -B -X utf8 scripts/run.py anime-gait --file examples/anime/walk.json --out D:\work\actor\walk.json
& $py -B -X utf8 scripts/run.py anime-motion --file D:\work\actor\motion.json --out D:\work\actor\actor-motion.blend
```

用实际项目目录替换 D 盘示例路径。将[动作配置](../examples/anime/motion.json)中的源文件、骨架和骨名换成 inspect 查到的名称。配置内的路径相对于配置文件。源角色必须已确认可动。只要步态就省略 cloth，只在已有动作上添加次级运动就省略 walk。

1. [步态参数](../examples/anime/walk.json)的 pace 可选 Stroll、Walk、Trot、Jog、Run、Sprint。fps 决定采样密度，cycles 决定周期数。动作文件以秒计时。travel 为 false 时原地走跑，启用后向 −Y 位移。params 可改 speed、cycle、stay、bounce、sway、tilt、sit、wide、ahead、nod。速度用米每秒，cycle 是左右脚完成两步的秒数，stay 是单脚支撑占周期的比例。改变速度后同时核对步长与落脚。源预设的鞋底和肢体比例只用作初值。
2. 输出为米制、Z 向上、面朝负 Y、四元数 WXYZ。动作映射以骨架局部坐标为准。scale 表示每源米对应多少骨架单位，ground 是局部地面 Z。pelvis、thigh.L/R、shin.L/R、foot.L/R 必填，腿骨首尾相接。可选胸、头、上臂、前臂和脚趾。以站姿为基准，使用无控制约束的四元数 FK 骨。绑定复杂的控制器先用原有转换流程准备兼容骨架，禁止删除控制器来套用。活动 Action 可能覆盖 NLA 时会拒绝。腿长不足返回最差帧和距离，reach_limit 超限时拒绝输出。
3. cloth.chains 每项是一条从根到梢相连的骨链。按衣摆相邻顺序列出。使用动画求值后的目标，按不超过 8 ms 的子步计算阻尼弹簧，约束段长与弯角。stiffness 两项为根梢刚度，damping 为阻尼比，bend 限制相对目标的角度。wind 和 gravity 使用骨架单位每秒平方，coupling 是与邻链联动的程度。colliders 每项给驱动骨、骨局部中心和半径。tolerance 限制采样帧末端与球体的穿入。它只检查骨段末端，衣片中间和相互碰撞仍按[布料检查](cloth-simulation.md)处理。
4. 输出会另存再重开核对 NLA 轨道。步态和衣摆各可单独静音。骨架未映射部分沿用原工程。生成器不能自行确定目标鞋底和真实地面，使用[接触检查](animation.md)复核落地、抬跟、脚尖支撑和循环接缝。衣物在实际抬腿、转身与回落时复查。

### 多层衣物和长发

需要原版的惯性、腿部约束、前襟顺序、层间带动、后发深度和胸前长发贴合时，使用 [dynamics 或 anime-physics](../form3d/PILOT.md#动作与分层碰撞)。上文的 cloth 保留给只依赖末端球体的旧工程。自建整套版型可用 [stride.json](../examples/anime/stride.json) 直接生成带动作的 GLB。检查新动作先看一个落脚段和一个抬腿段。要验证极端姿势，再按 [固定比例检查](../form3d/PILOT.md#固定比例检查) 拍四向图。

## 复用来源

建模、眼睛、头发、衣料、步态、分层动力学和审图所用的上游文件及本地适配见 [Form3D 复用清单](../form3d/SOURCES.md#anime-pilot)。保留 [MIT 声明](../LICENSE-anime-pilot.txt)。原角色参考图、Clay 引擎和账号无需随工程分发。
