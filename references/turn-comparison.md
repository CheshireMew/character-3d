# 转头时哪里变了

先把用户要看的差别说成一句话。例如“旧头和缩小后的头，穿同一套衣服，用同一套上色转头”。分清用户说的“原版”是改动前的模型、文件自带材质，还是演播室的原版风格。最后一种也可能按角度改变五官。

## 先找对两边

| 用户要看 | 左边 | 右边 | 共同条件 |
| --- | --- | --- | --- |
| 改头身前后 | 用户指的起始实物 | 修复后的实物 | 相同上色、姿势、脚底线、画幅和机位轨迹 |
| 原版和手绘 | 指定模型的原版上色 | 同一模型的新上色 | 同一次姿态和物理计算，保留头发及饰物遮挡 |
| 原始版本与精修成片 | 原始模型和指定的旧风格 | 精修模型和指定的新风格 | 只比较成片观感。区分模型和上色贡献时再固定其中一项 |
| 为什么眼睛跳、头发糊 | 复现问题的画面 | 仅旁路一项处理 | 同模型、同一帧、同一灯光 |
| 只看最新版转头 | 单独播放所指版本 | 无 | 先全身再近景，画面注明实际版本 |

“一开始”追到本轮修改之前的文件，“刚才那版”追到上一次交给用户的画面。核对工作记录、镜头清单、播放路径和模型内版本，区分母版与轻量播放版。找不到所指旧版时，说明还缺什么。若只有旧成片，可按可核实的画幅和姿势对照，标明相机或动作差异，不能把新模型配两种颜色当作改模前后。

先按[正视图量头身](alignment.md#用已有正面图量头身)。同机位的全身图保留脚底、肩、领口与头顶。近景只做共同推近，不按两边各自的脸框取景。差别细微时，在同一画幅原位交替或叠轮廓，别把两颗头各自放到一样大。标签写清实际版本、上色和本次改变的项，避开发梢。

## 先复现，再定位

先对照原片出问题的时刻，留一张正面作保护。AI 视频里同一人物的发长、头宽或五官前后不一致时，只借用角度、节奏、明暗分组等稳定线索。以用户认可的原画和模型定身份。

1. **静止也不像**。先查比例、焦距、俯仰和透视。看正面与同侧斜面，再看被刘海挡住多少。只在近镜头里显大，先换回同等视距判断。
2. **相机绕行就变**。固定表情、头骨、发束和饰品，只转相机。区分透视缩短、遮挡和随视线变化的修形、高光或描边。见[脸部](face-revision.md#转头时眼睛忽大忽小)与[头发](generated-models.md#转到侧面头发像一整块)。
3. **人物转动才变**。固定相机，重复相同转向，再分别看颈胸分担、眼神跟随、眨眼、发束惯性和挂件。对着开始变形的相邻帧来回看一次，别只验正面与最终侧面。
4. **开口才变**。从同一时刻中性脸开始，依次恢复视线、眉眼、口型和表演强度。看眼白、嘴角高差、露齿和停顿。保留认可的眼口原色与神态，别拿重画眼嘴弥补头身或发色问题。

问“哪些会自动动”时，按实际启用版列出触发条件、影响部位和当前是否生效，区分相机方向、骨骼姿势、表情、物理和单纯遮挡。撤掉某项后保留其余自然运动。在用户确认前，候选和可选上色都不改默认值。

## 黑边、脸颊和眼角在哪一层出问题

先还原用户指出的角度，再同机位看下表。每次只改变一件事。隐藏刘海和衣领后的图只用来辨认结构，恢复穿戴后再判定成片。大仰角能从颈根看到拆开的头部底面，衣领也可能挡住下颌。先核实问题点究竟属于哪一块网格。

| 最先看到异常的地方 | 下一步 |
| --- | --- |
| 整头灰模的**外轮廓**已凹折 | 看同高度截面、线框与侧后方，区分网格、穿插和真实的眼窝回收。仅有一块阴影时另看法线、受光和重叠面。见[整头转折](face-revision.md#从整头查局部转折) |
| 去掉灯光后的 GLB 底色已有黑边或串色 | 对照原工程与导出件的面材质、贴图、顶点色、UV 通道、接缝和图集边缘。用棋盘格看该面实际采到哪里。定位到导出映射才改导出，再重开文件看同一机位 |
| 底色正常，原材质异常 | 检查法线、切线、透明度、金属度、粗糙度和环境光。用普通查看器复核用户报告的条件 |
| 只在演播室里出现，或进演播室后消失 | 区分运行时贴合、蒙皮、角度修形、描边、投影与配色。下巴黑圈被肤色盖住，仍须查导出件。眼神问题先保留虹膜、眼裂和嘴型，单试表情联动 |
| 固定姿势绕一圈没问题，转头或笑时才出现 | 复现首个异常姿势，查骨骼、组合形态、睫片和发束惯性。表情触发的缺口到绑定或形态里修 |

区分“已复现”“已定位”和“已修复”。定位到文件时用同一显示方式对比新旧文件。定位到风格时用同一文件对照开关。另一个角色的头模与 AI 视频可提供转折或动作参考，不直接当作本角色的修复前画面。

## 从全身判断插画感

先看正常播放尺寸，再放大有争议的部位。以下做法在夜希上有对应画面，迁移到其他角色时依据其原画选用。保留可撤回的对照，只改用户指出的一项。

1. 脸型先看眼角外侧到下颌的连续弧线。正面认可后，转到异常角度查遮挡和视角修形。撤掉不合适的实验，别拿远眼放大或局部鼓包补脸颊。
2. 黑发从原画各取一块主体、侧发、阴影和发尾色。靠相邻发束之间的明度差分层。侧发发白先查反光和边缘光，勿整体压黑。蓝色发梢在全身图也要读得出渐变，外耳与发色协调，保留耳内原色。
3. 头发沿大束描线，控制亮带形状和断续。高光发脏先单关动态亮带。可临时用细发追踪穿插，别把绒毛、密纹或整头平滑混入定稿。露出的黑块用灰模和连通关系区分侧面、残片、贴图与阴影。
4. 深色服装靠大褶明暗和接缝分层。近看蝴蝶结要有回折、厚边和收束，核对正面斜率和侧面开口。单看正面无法判断褶边层数，斜看两圈褶根、卷边和间距，再查透明排序。裙内纱、纱袖与实体花边分开处理，透明面直接套不透明深度描线会把底色压暗。
5. 区分金属暗反射、露底和穿插。检查月牙、扣子、链节与侧扣是否共用预期的金属处理。鞋舌和鞋头保持连续的漆皮高光，宝石按参考保留长宽比，先查内穿金属，再微调反光。保留精修结构与写实微距开关各自的状态。
6. 人物外白边与衣领、披肩上的白线分开。白线在抬手时断裂先查里布、深度、蒙皮与前后面，外轮廓加白无法修复。转头时发梢、耳尖、吊链轻微滞后。起止中性姿势应一致，相机绕行不应引起额外耳倾。

## 本机 Form3D 夜希

在含 Form3D 的项目根目录运行。将 V1、V2 换成实际登记名。通用角色可用 `studio compare` 做静态检查。没有本机模块时，在原制作软件里按上面的条件重放。

```powershell
python -m form3d studio versions --character nyxie
python -m form3d studio status --character nyxie
python -m form3d studio compare --against V1 --version V2 --focus NX_Face --focus NX_Eyes --focus NX_Lids --focus NX_Mouth --isolate --mode clay --views front left-three three side left back "45,-30" below --out heads.png
python -m form3d studio turn --head-study --seconds 12 --layers head-clay head-base-color head-glb default --frames 1 61 121 241 421 541 601 661
python -m form3d studio turn --face-study --seconds 6 --layers clay base-color glb default --name face-layers
python -m form3d studio turn --against V1 --version V2 --head-study --layers glb --name export-change
python -m form3d studio turn --character nyxie --against V1 --version V2 --proportions --plan
python -m form3d studio turn --character nyxie --against V1 --version V2 --proportions --name head-change --flip
python -m form3d studio turn --character nyxie --version V2 --style standard --compare-style hand-drawn --name paint-change
python -m form3d studio turn --character nyxie --version V2 --diagnose hair-gray --frames 1 244 601
```

只核对时停在 `--plan`。看 `plan.columns` 的文件、登记区、上色、网格跨度、可用处理和独立复审状态。候选在别的登记区时加 `--version-home 登记目录` 和明确的 `--version`，左侧基准仍从原登记区找。实际渲染须两版各有有效复审，输出后核对 `loaded`。试播不切换启用版。

`--layers` 按顺序选一到四栏。整装用 `clay`、`base-color`、`glb` 分别看灰模、无光照底色和文件材质。加 `head-` 只显示头脸、眼、眉睫与口腔。`glb` 在演播室内按 glTF 蒙皮和原材质绘制，共用骨骼、表情和机位，灯光环境可能与外部查看器不同。用户指定普通查看器时另用指定软件核实。`standard` 是演播室原版。`default` 按所选版本解析。可显式比较 `glb standard anime-partial anime-portrait`，不要把部分开启等同于纯模型。两版对照时 `--layers` 只给一个共同选项。

`--head-study` 固定中性姿势，绕整头后仰视和俯视。12 秒时第 1、61、121、241、421、541、601、661 帧依次为正面、斜面、侧面、背面、反向斜面、从下向上 30° 和 60°、从上向下 30°。改时长后查 `plan.cameraStops`。`--face-study` 单独看转头、眨眼、俯仰和张嘴。未获播放复审的登记版可先用 `studio compare` 看静态同机位，`--views` 最多八个，数字对为水平角和机位仰角。文件自带材质仍应从实际 GLB 验证。

`--diagnose` 每次选一个，与 `--layers` 分开使用。右栏用 `face-shape` 关闭角度五官修形，用 `hair-shape` 关闭发束修形并保留发饰与基础运动。用 `face-color` 将脸部配色的观察方向固定在正面，仍保留配色。用 `hair-gray` 看头发中性受光，保留透明度与变形。用 `hair-glint` 固定依赖视角的高光投射位置。当前风格未启用的效果就不做该项比较。

`--frames` 从 1 起算，默认逐帧重置。需要看转头跟随或回弹时加 `--continuous`，从开头依次计算到指定帧。抽帧只用于定位。交付视频用 `--name`，默认人物转头后相机环绕。只播一个版本时省略比较参数。需要正面交替图时给双栏视频加 `--flip`。

### 分项试播

全身转头用 `--full-body`，默认六秒，镜头固定，人物向两边转头再回正。别只看动作名推断画面。左边要求普通渲染时指定 `--left-style standard`，要求各自版本默认时指定 `--left-style default`。省略左栏参数会共用风格，旧版不兼容时查 `plan.styleNotice`。核对 `loaded` 里每栏的版本、风格、白边、临时关闭项与高清状态。

```powershell
python -m form3d studio turn --character nyxie --against Fusion10-Gold10 --left-style standard --white-border right --full-body --continuous --frames 1 97 233 360
python -m form3d studio turn --character nyxie --layers default default --white-border right --full-body --name fit-outline
python -m form3d studio turn --character nyxie --layers default default --without-fit follow --face-study --seconds 6 --continuous --frames 1 60 121 360
```

以上示例适用于启用的 Fit03 和 Fit02。要核对 [Fit03 的裙摆与原脸](presenter.md#夜希-41-的-fit03)，以下命令左侧取 Fit02，右侧取 Fit03，两边都用各自默认的发束精修画风。

```powershell
python -B -X utf8 -m form3d studio turn --character nyxie --against Fusion10-Gold10-HairFlow41-Fit02 --version Fusion10-Gold10-HairFlow41-Fit03 --left-style default --full-body --continuous --frames 1 97 233 360
```

白边按栏叠加。保留基础画风，临时用 `--without-fit` 关闭最右栏的精修项，可用逗号连接。`seams` 控制服装结构线，`glint` 控制额外亮带，`cloth` 控制衣料分色，`finish` 控制金属、宝石与漆皮反光，`follow` 控制发梢、耳尖与吊链的附加跟随。基础发束、描线和绑定仍保留。这些开关不修改模型或独立的微距材质。

### 动作中才露出的衣饰问题

先看第 1 帧，核对静置小腿、踝和鞋头方向。运动中用本侧大腿作参照，跟踪吊带根、金扣与袜口。脚掌贴地仍可能有大腿轴向扭转。抬腕时查黑袖口是否贴腕，弯肘时查两层花边有无拉成长条。还要看腰封侧面、领尖十字与披肩内边，记录第一次异常、最明显一帧和恢复时刻。

```powershell
python -m form3d studio check --character nyxie --action explain --continuous
python -m form3d.studio.roles.nyxie.check_trim_motion "全身讲解.mp4" --strict
```

第一项检查动作和几何预警。第二项只适用于 Fit02 正面全身讲解机位、原光照、1080×1920、第一帧自然站立。按画面左右给出白边、十字和袜扣的疑似帧段及无法测量的区间。它用袜扣相对本侧大腿的位置估计漂移，不能判断所有吊带变形。遮挡或机位不符时回看对应片段，别把未测到算作正常。模型和风格同步见[合并与回退](presenter.md#合并同步和回退)。
