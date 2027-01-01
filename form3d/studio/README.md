# Form3D 演播室

[通用动作计算、布料与弹簧配置](motion/README.md)

带有 `form3dLiveFit` 场景规则的播放文件会自动启用[独立动态贴合](../PLAYBACK-FIT.md)。原生播放器用 `?fit=off` 可暂时关闭贴合，查看原动作。外部 Three.js 应用也可以直接加载 [Playback](motion/playback.mjs)，使用单独的规则文件，无需启动演播室。

在 character-3d 根目录运行。Windows 双击 [Studio.cmd](../Studio.cmd)，打开窗口显示的本机地址。页面顶栏显示角色和版本。默认加载该角色当前启用的版本。切换后请重启，原窗口会停止新导出。交互预览可跟随当前启用版本。制作、对照或复现时先核对 `versions` 和 `status`，再传 `--character` 与 `--version` 固定版本。原夜希目录的 Start.cmd、Compose.cmd、Export.cmd 已接入同一模块，旧启动器沿用 8419 端口。

在根目录的 `local.json` 中可以设置默认角色 `studioCharacter` 和端口 `studioPort`。不设置时使用 nyxie 和 8420。默认端口被占用时自动选择空闲端口。环境变量 `FORM3D_CHARACTER` 可以临时切换角色。命令行显式指定的 `--character` 和 `--port` 优先。

## 风格库

夜希在「画面 → 风格库」中打开，原生模型从顶栏进入。可用 `/?panel=image&styles=clear-illustration` 直接打开清透插画。实时风格以暂停的镜头预览，点击「本次使用」只影响当前片段。插画静帧按登记的模型单独调用 Blender，点击「渲染静帧」后才开始计算。点「固定为对照」保留当前图像，再切换或调节参数。静帧预览为 528 × 704，正式出图用下方命令选择尺寸。

「另存预设」创建共享预设。「保存为新版本」只会增加修订号。设为默认时，实时和静帧分别保存在当前角色的当前模型版本下。操作只影响对应通道，原模型、其他角色和旧视频保持不变。命令行改完默认值后刷新已打开的页面。

```powershell
python -m form3d studio styles list --character nyxie
python -m form3d studio styles show --character nyxie --channel illustration
python -m form3d studio styles save --id light-ink --name 轻描线 --from clear-illustration --options '{"line":0.75}'
python -m form3d studio styles save --id light-ink --name 轻描线 --from light-ink --expected 1 --options '{"seams":0.55}'
python -m form3d studio styles history --id light-ink
python -m form3d studio styles adapt --character new-actor --version v1 --id clear-illustration --profile "材质匹配.json"
python -m form3d studio illustrate --source "角色.glb" --character new-actor --version v1 --preset light-ink --revision 1 --out "试色.png"
python -m form3d studio styles apply --character new-actor --version v1 --id light-ink --revision 1 --options '{"glint":0.32}'
python -m form3d studio illustrate --source "角色.glb" --character new-actor --version v1 --out "已选风格.png"
python -m form3d studio styles reset --character new-actor --version v1 --channel illustration
python -m form3d studio render --character nyxie --preset anime-cel-fit --frames 1 --view full
```

内置风格见 [library.json](../../assets/studio/styles/library.json)。自定义预设、角色适配和分版本默认值保存在演播室数据目录的 `style-library.sqlite3`。内置项只读。保存共享预设时，使用基础风格与明确调整的参数。材质名、面部遮罩和色板留给角色适配。下方 JSON 示例可作为 `adapt --profile` 输入。适配按角色、版本、基础风格共享，同一范围再次提交会替换上次的自定义适配，传入空对象可撤销。角色初始设置与已固定的默认设置保持独立，更新适配后重新应用即可使新适配生效。

命令行 `--character` 省略版本时取已启用版，未登记的角色可按名称保存静帧适配。已有预设写入新版本时 `--expected` 填当前修订号。应用和重置时可用 `--expected` 核对对应默认项的 `generation`。Session 和 JSON 操作用 `studio_styles`，例如 `{"op":"studio_styles","action":"show","id":"clear-illustration","character":"nyxie"}`。另存用 `source` 表示 `--from`，实时导出用 `studio_render` 的 `preset` 和 `preset_revision`，静帧用 `studio_illustrate` 的 `preset` 和 `revision`。

## 通用插画静帧

带反向描边壳的模型要保留原先的单面显示。默认 `respectCulling=true`，在原材质指定背面剔除的地方让 Cycles 透过背面，避免整张脸被壳遮住。已有特殊双面着色器时可以关闭。

CLI、Session 和 JSON 请求都可用。示例 `{"op":"studio_illustrate","source":"D:/work/actor.glb","out":"D:/work/ink.png","size":[1200,1600],"profile":{"line":1.2,"hairLines":0.10,"featureLines":0}}`。保留原材质做形体核对时使用 `turn_sheet`。

`line` 以图高 1600 为参照，外轮廓宽度在相邻像素半径间平滑过渡。`hairLines` 调发束内部，`featureLines` 调保留材质及其相邻皮肤一侧的额外描线，两者范围 0 到 1。默认 `featureLines=0`，保留睫毛、眉、唇的原有颜色与几何。仍有重影时关掉描线排查重叠网格、贴图和上睑折线。眼线用了通用材质可用 `rules` 指定专属对象为 `keep`，整头合并网格应按材质槽匹配，勿把整颗头标成眼睛。

在项目根目录运行 `python -m form3d studio illustrate`。预设 `anime-cel-common` 用 Blender Cycles 生成分色、发束亮带、金属反光和深浅两层线稿。它可以独立用于其他角色。夜希播放页的 `anime-cel-fit` 保留原样。

```powershell
python -m form3d studio illustrate --source "角色.glb" --out "插画预览.png"
python -m form3d studio illustrate --source "角色.blend" --preset clear-illustration --out "插画工程.blend" --size 1728 2304
```

输入用原始角色，输出指定已有目录里的新文件。缺省按当前帧从正面取景，模型应直立并朝向 Blender 的 −Y 轴。可用 `--frame 61` 选择静帧。用 Blender 5.2 打开另存的工程，按 F12 查看完整线稿和底色。材质组和合成节点都能继续编辑。GLB 阅读器不会运行这些 Blender 节点。

不传 `--profile` 也能按中英文材质名和物体名自动分组。默认保留基础色、贴图和透明度，眼睛等精细材质保留原着色。若有自定义着色器、混合图集或无语义的编号，建议在 JSON 里补充对应关系。只有指定 `palette` 时才使用指定的暗、中、亮三色重绘。以下示例把名为 M_003 的材质按头发处理，同时保留眼睛原有节点。

```json
{
  "paper": "ECEDEE",
  "ink": "0E0D1B",
  "line": 1,
  "seams": 0.76,
  "hairLines": 0.13,
  "glint": 1,
  "finish": 0.55,
  "palettes": {"银发": ["9D9FB4", "BFC0D3", "FAF7FF"]},
  "rules": [
    {"object": "Eye|眼球", "role": "keep"},
    {"material": "^M_003$", "role": "hair", "palette": "银发"}
  ]
}
```

规则按顺序使用首个匹配项。`object` 与 `material` 支持正则表达式，同时提供时须同时匹配。可选分组为 `hair`、`skin`、`cloth`、`paint`、`metal`、`gem`、`flat` 和 `keep`。`exclude` 可用物体名表达式列表排除布景。头发亮带依据发束网格定位，混合网格上的发帽和刘海可能需要单独指定材质。

`line` 调整轮廓，`seams` 调整内部接缝，`hairLines` 单独控制发束间线条的浓度，取值 0 到 1。`glint` 和 `finish` 调整发丝和金属高光。`angle`、`elevation` 使用角度，`lens` 使用毫米，0 表示正交。`fit` 控制主体占比。`shadow` 为可选的剪影投影色，`projection` 依次控制横向偏移、高度和倾斜度。投影适用于全身立绘，半身图可省略 `shadow`。

## 给夜希换装

打开 `Fusion10-Gold10-HairFlow41-Fit03` 或此前的 Fit02，点右侧「换装」，也可以在演播室地址后加 `?panel=closet`。选套装会替换服饰和配饰，保留当前发型。展开「发型与头饰」「衣服」或「配饰与鞋袜」可以单独换件，点「调整」改颜色、位置和版型。试穿时能切全身、半身和头部，离开换装页会回到之前的机位。

在「角色设计器」里选择已保存的工程，点「用发型」「用服饰」或「整套试穿」。设计器保存新版本后点「刷新」再选用。也能载入设计器导出的完整发型、单件、衣层或套装 JSON。演播室以夜希的身材重新裁衣，只读取发束与衣橱参数，保留演播室的脸、身体、动作和原始模型。独立雕刻、手绘材质层和未提交的草稿不随搭配导入。

「撤销」可回到上一次试穿，「恢复原装」可回到 当前版本的初始造型。「保存造型」把当前搭配设为这个版本下次打开时的造型，填入名称还可以加入「我的搭配」。想永久恢复原装，恢复后再保存一次。搭配保存在 `artifacts/form3d-studio/nyxie/looks/` 下，按播放版本分开。演播室导出视频使用当前试穿的造型，保存前也能导出。大幅摆臂、转头时请留意发梢、袖口和裙摆的穿插。

从命令行渲染时，`studio render --look current` 读取已保存的当前造型，`--look 春日` 读取名为「春日」的搭配。省略该参数沿用原版。接口 `GET /api/dressing/catalog` 列出可选部件、设计器工程和已存搭配。将含有 `recipe` 的 JSON 发给 `POST /api/dressing/fit` 只试穿，返回绑定网格的二进制数据。把同样的参数发给 `POST /api/dressing/save` 保存，可选传 `name`，同名时更新已有搭配。空的 `recipe` 表示当前版本原装。

## 夜希的上半身动捕

在演播室顶栏点「上半身动捕」，或在当前本机地址打开 `/facetrack.html`。点「开启摄像头」并允许访问，正对镜头、睁眼、放松闭嘴约一秒。坐姿有变化时可以点「正脸校准」。默认按照镜子的方向跟随，关闭镜像可以保留输入视频的左右方向。取消勾选「预览」只隐藏原画面，点「关闭摄像头」会释放设备。

Fit03 和 Fit02 默认使用半身机位。让双肩、手肘和手掌都进入画面。输入预览中青色线标示手臂，金色线标示手指，右上角的左右手状态对应角色自身。单摄像头下手臂深度和出画的手肘位置由程序估算，短时遮挡后会平滑松开。只想保留面部和猫耳时，取消「上半身跟随」，再点「近景」。这个开关与表情「自动跟随」相互独立。

底部的「画面」表示每秒绘制的角色画面数，「面部」和「手指」表示各自每秒完成的识别次数。即使手暂时离开画面，识别仍会运行，是否找到手要看左右手状态。启用上半身跟随时，实时画面以每秒 30 帧为目标，预览清晰度按窗口尺寸和显示缩放设置。面部、肩肘和手指分别处理最新画面，自动平滑小幅抖动，保留快速眨眼和说话口型。

也可以导入浏览器能播放的本地视频。视频保留开头的姿态，需要时可手动校准。识别和渲染都在本机完成，不需要麦克风。「录制动作」保存带时间的头部、表情以及启用的躯干、手臂、手腕和手指动作，停止录制后会下载 JSON。用「导入视频或动作」回放该文件，也能读取之前的纯面捕录制。回放使用当前演播室里的夜希版本，不含原始人像或音频。

夜希 41 Fit02 和 Fit03 的表情面板无需打开摄像头即可试用。按 `1` 至 `9`、`0`、`-`、`=` 依次选取浅笑、开心、调皮、害羞、疑惑、生气、委屈、惊讶、嫌弃、得意、困倦和无语。再次选择或按 Esc 取消手动表情。使用摄像头或导入视频时，可以一边说话、眨眼，一边切换表情。强度滑块调整表情幅度，展开「猫耳」可以调整联动和左右耳姿。

两版的摄像头和本地视频默认使用 MediaPipe。开启「自动跟随」后，演播室会根据眼睛开合、眉头和眉尾的相对高度、嘴角与唇间距离连续调整表情和耳姿。笑时保留眼睛实际的开合，皱眉、委屈和惊讶的过渡也沿用八表情演示的规则。视频开头尽量留一小段正脸，摄像头可以重新校准。

Fit03 在面捕页首次切到「全身」时启用裙层避让预览。切回特写或半身后，暂停全身网格读取，继续计算表情、发束和耳姿。

MediaPipe 没有伸舌通道，选择「调皮」会演出预设的单眼笑和吐舌。也可导入本项目导出的 GNM OpenXR 动作数据，直接使用识别到的伸舌信号。纯数组默认每秒 24 帧，其他帧率使用 `{"format":"gnm.openxr","fps":30,"frames":[...]}`。录制动作中包含触发的表情和耳姿，仍支持旧版文件。

手动切换会从当前动作接着演，转头越远，用时越长。没有接入面捕时，表情会带出短暂的小动作，例如先收舌再抿嘴、低头后抬眼。接入摄像头、视频或动作数据时会停用这些附加动作，保留输入中的眨眼和说话节奏。

在根目录执行 `node form3d/studio/face-reel.mjs sheet` 或 `node form3d/studio/face-reel.mjs movie` 可渲染同机位表情图或 18 秒的自然过渡演示。输出保存在当前播放文件旁的「面部捕捉」目录，文件名和表情图标题跟随当前版本。添加 `--revise` 可重新渲染已有的同名文件。使用 `proof` 可把缩小预览写入演播室临时目录。

在根目录 `local.json` 的 `faceCapture` 中，`vision` 指向本地 `@mediapipe/tasks-vision` 包目录，`model` 指向 `face_landmarker.task`。同目录放置 `pose_landmarker_lite.task` 和 `hand_landmarker.task`，也可用 `pose` 和 `hands` 指定各自路径。这里使用带有模块版 WASM 的 1.0.1。调整路径后重启演播室。面部和身体分开识别，页面显示的是面部识别帧率。眼睑贴合、猫耳和头发物理沿用原模型。

## 夜希的头发物理与 VRM 导出

Fusion10 礼裙版在载入时会按当前头发、眼睛、脸和骨架计算发束。发顶固定在头上，刘海、两侧、后发和可分辨的呆毛会随转头回弹。发夹附近减少摆动。演播室保留原动作里的猫耳联动和避让修正。

在项目根目录运行以下命令。第一条只显示拟合结果，第二条从当前启用的夜希整模导出新文件。可在两条命令中加 `--version Fusion10-Gold10` 指定已登记的版本。输出文件已存在时请换新文件名。

```powershell
python -B -X utf8 -m form3d studio vrm --plan
python -B -X utf8 -m form3d studio vrm --out "artifacts/midnight-cat/Nyxie-新版.vrm" --author "作者名"
```

改发色、贴图或短发轮廓后，把改好的整模登记为新版本，再指定该版本导出。发束根据当前顶点位置和长度重新计算，不要求保留旧顶点编号。旧 VRM 保留导出时的造型。头发仍需保留为单独的 Hair 部件，初始权重绑定到 Head。若已自行绑定发骨，导出器会停止以免覆盖。长发、双马尾、独立辫子需要重新划分发束、指定固定点并检查肩背碰撞，短发检查无法辨别所有发型。换发型后请检查快速转头、低头和回正时的刘海、发夹与领口。

VRM 1.0 文件包含 T 姿势、人形骨架、贴图、表情和头发弹簧骨骼。未传入署名时标为“未署名”，默认仅作者可用，关闭再分发。原动作库、专用光影和裙装模拟留在演播室中。此入口面向夜希演员骨架，连帽衫 Street01 使用另一套骨架。

## 夜希高清母版静帧

在项目根目录运行以下命令。省略 `--master` 时，静帧读取演播室当前启用的夜希版本所登记的 Blender 母版。查看另存的工作稿或未登记母版的旧版时，可显式传入 `--master "新版母版.blend"`。输出按母版文件名和机位命名，同名同机位重新渲染会更新对应的 PNG。

```powershell
python -m form3d studio still --out-dir "artifacts/.temp/nyxie-look" --views portrait full face eye
```

静帧固定为 Fusion10-Gold10 的「二次元 · 部分开启」。使用母版当前姿势、网格和内嵌底色。Cycles 在固定灯光下提供微距材质细节，Form3D 负责脸部光影和衣服明暗分层。默认出半身和全身，也可单独指定 `face`、`eye`、`chest`、`shoes`、`back`。需要保留夜希的厘米坐标、部件名、微距属性和灯光对象。此命令不保存母版，也不替换演播室正在播放的 GLB。

### 夜希 41 版

Fit03 沿用 Fit02 的原脸、表情、发型和身体动作。原裙采用 Depth 侧面修形，保留裙撑、银边、翻褶和紫色里衬。Form3D 通过 `wardrobe.motion.layeredSkirt` 和里衬上的 `_NXFLUTTER` 让悬空的纱独立摆动。全身播放时，演播室分开外裙和里衬，腰部则只修正短裙上沿。更新模型时保留这两项数据及 `atelier.fit = Fit02` 的绑定标记。普通 GLB 查看器只能看到模型自带的内容，分层布料和避让需在演播室查看。

Fit03 和 Fit02 默认使用「插画动态 · 发束线稿精修」(`anime-cel-fit`)。Cheek01 和 Fit01 仍用「插画动态 · 发束线稿」(`anime-cel-hair`)。演播室、`studio render`、`studio turn` 和 `presenter midnight-cat` 的新镜头都读取所选版本的默认风格。想看与视频相同的静帧，用 `studio render --action turn --frames 1 --view close --size 840x960`。上面的 `studio still` 使用当前 Blender 母版，沿用独立的 Gold10 高清布光。

两版的默认风格沿用第 19 项发束修正。侧发和后发随关节转动，刘海、呆毛、耳尖、饰品高光、衣袖和裙摆跟随当前姿势。动作库的「回应 → 侧听与招手」可单独播放六秒完整表演，或用 `studio render --action listen-wave --frames 90,240 --view full --continuous` 取帧。口播和面捕不会自动插入这段招手动作。

两版的精修保留原脸、表情、裙内薄纱和纱袖，高清微距关闭。新增服装结构线、发束亮带、衣料三档分色、金饰宝石与漆皮反光。发梢、耳尖和发饰吊链跟随实际转头，视角绕行不会额外带动猫耳。切回旧效果可在演播室选择「插画动态 · 发束线稿」，或指定 `--style anime-cel-hair`。同版对照可用 `studio turn --style anime-cel-hair --compare-style anime-cel-fit`。用 `--against` 和旧模型比较且未指定风格时，两边统一使用旧模型也能显示的发束线稿。

`studio status --character nyxie` 的 `appearance` 根据播放文件的标记和默认风格列出 `fit`、`hair`、`hd`、`blenderColor`、`whiteBorder` 与 `fitLayers`。旧文件的 `hd: null` 表示没有记录。`compatible` 只看默认风格所需的标记，`synchronized` 只查文件和修订。两者都不表示已检查动作。切换默认风格后，重新启动已打开的演播室。已保存的旧镜头沿用原配置。

在画面设置里可独立勾选「人物白边」。使用「插画动态 · 发束线稿精修」时，展开「精修分项」可分别试关下面的效果。命令行在 `studio render`、`studio turn` 或正式演播室的 `presenter` 出镜参数中用 `--without-fit glint,follow` 等。分项只影响这次绘制，保留原有发束线稿、绑定和表情，也不会开启微距材质。

| 分项 | 调整范围 |
| --- | --- |
| `seams` | 服装结构线与蝴蝶结折边 |
| `glint` | 发束亮带随角度的额外变化 |
| `cloth` | 衣料分色，保留裙内纱与纱袖 |
| `finish` | 金属、宝石与漆皮的精修反光 |
| `follow` | 转头附加的发梢、耳尖与吊坠跟随 |

Fit01 从 Cheek01 另存，保留脸颊和发色，另有完整内搭、颈带、上下袖连接、收紧的腰封和腕口、双层裙褶、后衬和独立金饰。服装通过播放文件里的 `atelier.fit` 标识选择合身方式。演播室按新版缝线处理弯肘，仍用原版的骨架和动作。

Fit02 沿用 Fit01 的衣装，肘花改为两层错开的宽褶。播放时 `_NXHEM` 从缝线到卷边由 0 增至 1，控制弯肘时的外翻幅度。鞋子分区已按拆出鞋饰后的网格记录，旧版只在对比时转换分区。

Fit02 和 Fit03 的吊带与披肩修正由 Form3D 在加载和播放时应用。转身沿用原有脚步修正，其他具备同步腿部轨道的动作按鞋尖朝向消除大腿多余的轴向旋转，同时补偿小腿姿势。披肩按正反面分别绘制表布和里布，停用旧上衣在胸前的局部深度限制。更换代码后需重新加载角色。单独打开 GLB 不会执行这些修正。

换动作或更新 Fit02 之后，可以先检查动作再核对全身成片。第二条命令的 `status` 为 `clear` 表示三项均测到且未超过阈值，`suspect` 表示存在疑似异常，`incomplete` 表示没有超阈值但存在未测区间。只有 `clear` 才会返回 `passed: true`。可加 `--strict` 在未通过时返回非零退出码。单侧遮挡不再中断其他部位的检测，`unmeasured` 给出原因，各项的 `unmeasuredRanges` 给出需回看的帧段。

```powershell
python -B -X utf8 -m form3d studio check --character nyxie --action explain --continuous
python -B -X utf8 -m form3d.studio.roles.nyxie.check_trim_motion "artifacts/midnight-cat/夜希41-肘花修订/Fit02-full-motion-fix.mp4" --frames 68 177 186
```

第一条命令会检查脚掌贴地、膝盖弯曲小于 35° 时大腿相对鞋子的扭转，超过 12° 会在 `motion.warningSamples` 中标记 `thighRollDeg`。开启网格接触的连续检查还会在 `motion.clothStretch` 列出衣层局部拉伸的峰值帧和顶点。每段从首个采样姿势起算，关注原长 3–40 毫米、拉长至至少 2.2 倍且增加至少 6 毫米的边。沿用 `motion.mesh.byPair` 定位衣层相交。几何预警需要结合相应帧复查，不能直接断定画面出现破损。

第二条命令单独检查成片。使用 Fit02 正面全身讲解机位、相同光照和 1080×1920 画幅，第一帧应为自然站姿。左右以观众方向为准，帧号从 1 开始。`--frames` 额外列出指定帧的读数，仍会检查整段。白边比同帧邻近区域窄至少 35%、十字高度相对首帧减少至少 15%、金扣相对本侧大腿中心的偏移变化达到 10 像素，都会列出时间段。大幅转身、运镜和手遮住测量点的镜头需要另行核对。

从项目根目录按需运行一条命令，随后重新打开演播室。下面依次为 41 原版、脸颊版、精修合并版、Fit02 肘花修订版和 Fit03 分层裙摆版。

```powershell
python -B -X utf8 -m form3d studio activate --character nyxie --version Fusion10-Gold10-HairFlow41
python -B -X utf8 -m form3d studio activate --character nyxie --version Fusion10-Gold10-HairFlow41-Cheek01
python -B -X utf8 -m form3d studio activate --character nyxie --version Fusion10-Gold10-HairFlow41-Fit01
python -B -X utf8 -m form3d studio activate --character nyxie --version Fusion10-Gold10-HairFlow41-Fit02
python -B -X utf8 -m form3d studio activate --character nyxie --version Fusion10-Gold10-HairFlow41-Fit03
```

41 原版的登记名为 `Fusion10-Gold10-HairFlow41`，表演骨架仍为 `Fusion10-Gold10`。选择「二次元 · 部分开启」时保留发束和发饰随视角调整、下颌阴影和服装明暗层次。41 版以 Blender 底色为准，跳过旧版的二次调色和旧发光投影。静帧用母版的 HairFlow 节点，实时播放用烘焙到发束顶点的颜色和高光。微距开关保留在母版，播放版对应全部关闭的状态。

从母版重新发布该系列时，先另存新工作稿，保留已登记的两个资产。用 Blender 后台运行 [atelier.py](roles/nyxie/atelier.py)，在 `--` 后依次传入新母版、原始 Gold10 GLB、新播放文件和已有的工作目录。转换器依赖原骨架及未更改的表情顶点顺序。通过 `studio publish` 按原 Gold10 的角色目录、声音目录和高光资源登记新版本。执行 `studio review`，独立复审后用 `studio approve` 和 `studio activate` 接续。

查看头发时可用 `--views fringe ear tips hair-turn face`，依次看刘海、猫耳、蓝色发尾、转侧和正面。HD38 在原发束上增加毛流方向，并将发丝和耳绒分别保存在两个曲线对象中。静帧读取曲线的实际位置、半径和颜色，用毛流计算反光，同时保留 Gold10 的发顶高光。早期母版仍按原材质渲染。

### HD39 高清材质控制

用 Blender 5.2 打开 `Nyxie-Gold10-HD39.blend`，在右侧修改器面板调节。若使用自己的界面布局，请在大纲视图选择「00 · 高清材质控制」并打开扳手页。按 Z 选择「渲染」检查材质。47 个项目分为 10 组，每项的勾选框保留上次的百分比。发丝和耳绒控制曲线直径，关闭时不输出这些曲线。原有的发束、耳内大毛簇、基础贴图、配饰造型和绑定始终保留。

自定义初始关闭猫耳短绒，其余项目为 100%。全部开启和全部关闭临时覆盖各项。灰模检查用统一的哑光灰材质，隐藏脸部描边，保留自定义的细丝和耳绒强度。切回自定义即可恢复之前的组合。母版使用 Blender 原生节点和简单驱动，不需要启用脚本。

保存后运行 `studio still` 会自动读取母版设置。也可在单次出图时用 `--mode custom|on|off|clay` 或重复使用 `--detail 部位=0到100的数值`、`--detail 部位=on|off`。部位可用面板中的完整中文名称或输出 JSON 中的英文键。只传单项时按自定义模式处理。临时设置不写回母版，对比时请选择不同输出目录。

```powershell
$master = 'artifacts/midnight-cat/Nyxie-F10-Gold10-Atelier/Gold10高清材质控制39/Nyxie-Gold10-HD39.blend'
python -m form3d studio still --master $master --out-dir 'artifacts/.temp/nyxie-look' --views face ear --detail 猫耳短绒=off --detail 发束细丝=40
python -m form3d studio still --master $master --out-dir 'artifacts/.temp/nyxie-clay' --views face --mode clay
```

## 使用已有表演

夜希 Gold10 默认使用「二次元 · 部分开启」。这套风格保留模型的脸型、眼形、虹膜和嘴形，沿用原表情绑定，启用鬓发与发饰的视角调整、面部光影、下颌阴影和黑裙分层上色。其他版本沿用各自的默认风格，未配置的版本使用「原版」。

在「画面 → 人物风格」可切回「原版」，也可选「二次元」启用原有的五官视角调整和红瞳上色。切换风格保留当前模型、贴图和金属材质。

「手绘动画」保留原版的眼睛、嘴巴和脸部着色，沿原有发束的起伏区分明暗，沿用 Anime Style 的衣饰。「Anime Style · 白边」会同时使用 Anime Style 上色。保留现有风格只加外轮廓时，勾选「人物白边」或使用 `--white-border`。透明导出保留白边。画面预览和视频导出共用当前选择，背景单独设置。切换片段或恢复原始设置会回到当前模型的默认风格。

命令行省略 `--style` 时跟随模型默认风格。可指定 `--style anime-partial`（部分开启）、`--style anime-illustration`（插画动态）、`--style standard`（原版）、`--style anime-portrait`（二次元）、`--style hand-drawn`、`--style anime` 或 `--style anime-white`。

夜希黑发可选 **插画动态 · 发束线稿**（`--style anime-cel-hair`）。沿用插画动态的表情、发梢跟随和衣装，头发增加深度描线、分色和手绘亮带。猫耳外侧与头发共用炭黑配色，耳内和白色耳绒保留原色。用 `--style anime-illustration --compare-style anime-cel-hair` 在同一姿势下比较。这个效果由演播室绘制，直接打开 GLB 或 Blender 工程仍可查看原材质。

黑发夜希 41 的「插画动态」保留部分开启的服装处理。眼睑、脸颊、鼻尖、下巴和嘴形随镜头修正，眉线局部前移，发束按原有高光分色。发梢的惯性由头部真实旋转驱动。预览、演播室播放和导出共用此效果。单独打开 GLB 和 Blender 母版不会加载演播室着色器。

```powershell
python -B -X utf8 -m form3d studio versions
python -B -X utf8 -m form3d studio status --character nyxie
python -B -X utf8 -m form3d studio serve --character nyxie --port 8420
```

`status` 的 `activeVersion` 是启用版，`version` 是本次选中的模型。省略版本时 `followActive` 为真。夜希的 `styleSource` 按版本、绑定、兜底顺序解释 `defaultStyle` 的来源。`versions` 中的 `runtime` 和 `registeredFileMtimeNs` 是登记时记录的播放文件和修改时间，可结合 `synchronized` 核实。多个版本可共用一个 `rig`。查看状态不改变默认模型，也不要求新增复审。表演需要当前文件有效的静态装配复审，见 `staticReview`。

下面的命令可以在另一个终端执行。离线渲染会自行启动临时服务，无需手动打开网页。

```powershell
python -m form3d studio actions
python -m form3d studio takes
python -m form3d studio render --action hello --frames 32 --view waist --size 1440x1620
python -m form3d studio render --character nyxie --style anime-portrait --action hello --frames 32 --view close --size 960x1080
python -m form3d studio render --character nyxie --white-border --id Nyxie-Voice-08 --background "#94CEBE" --format mp4 --name 夜希_白边
python -m form3d studio plan --id Nyxie-Voice-08
python -m form3d studio render --id Nyxie-Voice-08 --format mp4 --size 1920x1080 --name 夜希_试播
python -m form3d studio check --size 832x468
```

夜希单动作预览用动作代码和帧号，帧号从 1 开始。有声视频用表演 ID。机位可选 auto、full、waist、host、close。视频格式可选 mp4、透明 mov、both 或 capture60。JSON 结果中 `images` 是预览图，`encode.files[].path` 是成片路径。视频重名会自动编号，手动复用同一 `--tag` 会更新该预览。编码完成且所有输出通过检查后才使用正式文件名。若 `encode.physics.cacheWarning` 提示索引写入失败，成片仍可使用，需要时可重新烘焙物理缓存。

### 换版前对比

`studio compare` 只读取两份已登记的播放文件。用 `--against` 选基准，`--version` 选待检查版，省略后者时读取当前活动版。对比和出图都不会启用版本、写回母版或改变静态审查状态。

```powershell
python -m form3d studio compare --character nyxie --against Fusion04 --version Fusion10-Lite-R1 --protect NX_Hair
python -m form3d studio compare --against Fusion04 --focus NX_Hair --views front side back --size 860 860 --out 头部三视图.png
python -m form3d studio compare --against Fusion04 --focus NX_Hair --isolate --views back --mode wireframe --out 后发线框.png
python -m form3d studio compare --against Fusion04 --reference 正面设定图.png --out 原画和两版正面.png
python -m form3d studio compare --against V1 --version V2 --focus NX_Face --focus NX_Eyes --focus NX_Lids --focus NX_Mouth --isolate --mode clay --views front left-three three side left back "45,-30" below --out 整头转折.png
```

`--views` 接受 1 至 8 个机位。可选 `front`、`three`、`left-three`、`side`、`left`、`back`、`above`、`below`。也可按“水平角,机位仰角”给数值，负仰角表示从下往上看。会话中还可传 `{"yaw_deg":45,"elevation_deg":-30}`。

全量检查按网格名配对，`--focus` 只改变取景范围，`--isolate` 可以临时隐藏其他部件。多角度图上排是基准，下排是待检查版。单角度图从左到右排，原画仅作为正面对照。两份模型共用同一比例、位置和机位。可选 `material`、`wireframe`、`clay`、`checker`。使用 Form3D 静态检查渲染器，材质预览不包含演播室的专用光泽与动态描边。出图沿用静态部件导入条件，需要单实例、单图元、根空间的内嵌网格。纯数据对比还支持多图元和交错属性。

`changed` 区分坐标、拓扑、法线、UV、蒙皮、表情、材质参数和嵌入图像。拓扑相同时，`positions` 给出移动顶点数、最大位移和修改前的局部范围，按 GLB 的 Y 向上坐标换算为毫米。拓扑变了就不按同编号顶点估算位移。共享骨架只向实际受变动关节影响的网格报告关节变化。贴图按引用内容检查，重新编码也会报变化。内嵌动画、场景配置和外部依赖另见 `clips`、`scene`、`dependencies`。历史工程只有修订号前进时，仍能显式指定旧播放文件检查，结果保留同步状态。

`ok` 表示命令执行成功。未设保护条件时 `passed` 为空。有条件时看 `passed` 和 `blockers`。可重复传 `--protect` 锁定网格数据及其引用材质。用 `--materials-only` 限制全身只改材质和贴图，另检查内嵌动作和场景配置。两种保护都会提示适配器或外部依赖变化。它们不替代动作回放和母版控制网格检查。

确认切换时，可给 `studio activate` 同时传 `--against 当前版本 --version 候选版本 --protect 网格名` 或将保护条件换成 `--materials-only`。若当前版本与基准不符或对比失败，就保留原来的活动版。会话接口使用 `studio_compare` 和 `studio_activate`，例如 `{"op":"studio_compare","against":"Fusion04","protect":["NX_Hair"]}`。

#### 清点共享网格和检查光泽

从 `before.parts`、`after.parts` 逐网格查顶点、绘制三角面、形态目标数和默认场景中的实例数。`groups` 按图元 `extras.partRanges` 或旧的 `atelierRanges` 列出每段内的完整三角面数，不跨段计数。区间为顶点起点到终点之前，重叠或越界会报错。分区数量依赖文件里的记录，不会自动识别物件、左右顺序或播放时生成的饰件。

```json
{
  "op":"studio_compare","character":"nyxie",
  "against":"Fusion10-Merge01","version":"Fusion10-Gold01",
  "protect":["NX_Body","NX_Hair"],"appearance_only":true,
  "expect_groups":{"NX_Details":{"pin-moon":1,"pin-eyes":9,"waist-links":25},
                   "NX_Shoes":{"garter-loop":2}}
}
```

`expect_groups` 按候选网格和分区名指定应有的非空段数。没有实例、数量不符或只有残缺三角面时，看 `groups`、`blockers` 定位。用[局部检查](../REFINEMENT.md#查局部密度和贴合)量单件的截面、UV 和顶点色，再从实际相机目视确认。

`appearance_only` 在材质和贴图之外允许修改已有 `COLOR_0` 的 RGB，以及夜希的 `nyxie.look.goldFinish` 默认与 `polished` 切换。位置、索引、法线、UV、顶点透明度、蒙皮、形态与动作仍须保留。启动光泽时会影响 `NX_Details` 和 `NX_Shoes`，显式保护其中任一网格都会拦截该切换。它与严格的 `materials_only` 二选一。改材质可能改变透明度或使局部不可见，数据通过后仍需看表面和反射。

`studio compare` 与 `studio activate` 均支持 `--appearance-only` 和 `--expect-groups`，后者接收 JSON 对象。只检查用 compare。实际切换时仍需显式给出当前基准与候选，沿用相同保护条件。

### 转头比较模型与上色

`studio turn` 使用夜希表演绑定。默认只返回计划。先查 `studio versions --character nyxie`，把下面的 V1、V2 替换成用户指定的起始版和待看版。通用角色使用上面的静态对比。

```powershell
python -m form3d studio turn --character nyxie --version V2 --plan
python -m form3d studio turn --character nyxie --against V1 --version V2 --proportions --name head-change --flip
python -m form3d studio turn --character nyxie --version V2 --style standard --compare-style hand-drawn --name brush
python -m form3d studio turn --character nyxie --version Fusion10-Gold10-HairFlow41 --style anime-partial --compare-style anime-illustration --face-study --seconds 6 --size 1600 840 --name 夜希41-插画动态对照
python -m form3d studio turn --character nyxie --version V2 --diagnose hair-gray --frames 1 244 601 721
python -m form3d studio turn --character nyxie --head-study --seconds 12 --layers head-clay head-base-color head-glb default --frames 1 61 121 241 421 541 601 661
python -m form3d studio turn --character nyxie --face-study --seconds 6 --layers clay base-color glb default --name face-layers
python -m form3d studio turn --character nyxie --against V1 --version V2 --layers glb --head-study --name export-change
python -m form3d studio turn --character nyxie --against Fusion10-Gold10 --left-style standard --full-body --white-border right --name old-vs-current
python -m form3d studio turn --character nyxie --layers default default --white-border right --full-body --continuous --frames 1 97 233 360
python -m form3d studio turn --character nyxie --version Fusion10-Gold10-HairFlow41-Fit02 --layers default default --without-fit glint --face-study --seconds 6 --frames 1 60
```

| 要看的内容 | 参数和限制 |
| --- | --- |
| 单版转头 | 用 `--version` 固定所选版本，省略时跟随启用版。加 `--name` 才录制 |
| 换模型 | 左边 `--against`，右边 `--version`。默认共用风格，保留相同时钟、机位、灯光和背景。两栏必须指向不同播放文件，使用相同的演播室外部依赖 |
| 比较成片 | 配合 `--against` 指定 `--left-style standard` 用普通渲染，或 `--left-style default` 跟随旧版默认。右边用自己的默认或 `--style`。此时两边可以同时改变模型与风格，不用于判定单一因素 |
| 全身转头 | `--full-body` 默认 6 秒 360 帧。固定机位，从正面向两侧转头再回正。抽帧时可查 `views` 中的目标转角和机位 |
| 白边与分项 | `--white-border` 默认只加在最右栏或单栏，另可选 `left`、`right` 或双栏的 `both`。`--without-fit` 只影响最右栏或单栏。原材质与灰模不叠白边 |
| 头身调整 | 在换模型时加 `--proportions`，脸和头发两组跨度都没变会停止。右侧可加 `--version-home` 读取独立登记区，传入含角色子目录的根目录并明确指定 `--version` |
| 换上色 | 同一次姿态计算，左边 `--style`，右边 `--compare-style`。取值为 `standard`、`anime-partial`、`anime-illustration`、`anime-cel-hair`、`anime-cel-fit`（Fit02、Fit03）、`anime-portrait`、`hand-drawn`、`anime`、`anime-white` |
| 脸部动作 | `--face-study --seconds 6` 改用近景侧转、眨眼、俯仰和张嘴。独立抽帧重置惯性，观察发梢回摆可加 `--continuous` 从头演算到指定帧，或用 `--name` 输出视频 |
| 整头检查 | `--head-study` 固定中性姿势和物理，绕整头后从下方与上方看。每个准确角度的帧号见 `plan.cameraStops`。不与表情、比例和交替动图混用 |
| 隔离一项 | `--diagnose` 在右栏临时改变一项处理。`face-shape` 关闭视角驱动的五官和眉线修形。`face-color` 把配色方向固定为正面。`hair-shape` 关闭发束修形，保留发饰与基础运动。`hair-gray` 改用中性灰受光并保留透明度。`hair-glint` 固定随视角移动的亮带。当前风格没有对应效果时会说明原因 |

`--layers` 按顺序选 1 至 4 栏，替代 `--style`、`--compare-style` 和 `--diagnose`。换模型时只给一个选项，两版共用。可填任一正式风格，`default` 取目标版默认风格。跨版本用默认时，若基准不支持 发束线稿精修，两边改用共同的 `anime-cel-hair`，实际取值见 `plan.columns[].style`。

* `clay` 看整装灰模，`base-color` 看无光照底色、纹理和顶点色，`glb` 使用加载时的原材质和场景灯光。三者在演播室修改网格和材质前读取，使用文件的 glTF 蒙皮，与正式风格共用机位、骨骼和表情。其他查看器的环境光和色彩管理可能不同。
* 三项加 `head-` 只显示 Face、Eyes、Lids 和 Mouth。`head-clay` 加深眉睫和口部。极低机位可看见颈根的开放边界，先在整装视图检查衣领遮挡，再判断颌颈接缝。
* `standard` 是演播室原版，仍可能有视角修形。用 `glb` 对照文件，用 `--diagnose` 单独看某个效果。诊断显示方式不写入正式风格。会话示例为 `{"op":"studio_turn","character":"nyxie","layers":["head-clay","head-base-color","head-glb","default"],"head_study":true,"seconds":12,"plan":true}`。

每次只选一种对照。`plan.columns` 按从左到右列出实际路径、版本、复审、`pipeline`（`gltf` 或 `studio`）和 `controls`。其中 `viewShape` 和 `viewColor` 随观察方向变化，`glintProjection` 表示高光跟随视角还是发束，`pose` 随骨骼和动作变化，`foldedClearance` 是该绑定支持的俯身与起跳避让，本次中性转头不播放这些动作。试播不会修改样式、活动版或复审记录。

复审通过后才能渲染。加载时在布料和贴合变形前核对绑定标识和网格尺寸，结果见 `loaded`。两栏标注实际版本、上色和诊断项。比例对比另标头发网格宽度。`meshSpanMM` 的 Hair、Face、Coat 是原始局部坐标 XYZ 的跨度，可能包含呆毛、接颈或内衬。判定头身仍要在同一标尺下看脚底、下巴、主体发顶、可见脸宽和肩线。要证明未改某部件，另用 `studio compare --protect`。

默认 18 秒，双栏总画幅 1920×1080，单栏 960×1080。可指定 `--size 宽 高`、`--seconds`、`--background "#RRGGBB"`。开头同尺度看全身，随后左右转头，最后固定姿势只转相机。机位不按每颗头重新适配。`--frames` 从 1 编号，在临时目录独立取指定姿势，适合查取景。检查连续突变用 `--name` 输出 60 fps 无声 MP4。双栏再加 `--flip` 可从同一帧等分两栏生成原位交替 GIF，比例取全身正面，其余取近景正面。默认在左栏版本的输出目录，指定 `--out-dir` 可另存。

会话接口示例为 `{"op":"studio_turn","character":"nyxie","against":"Fusion10-Gold10","left_style":"standard","full_body":true,"white_border":"right","plan":true}`。参数中的短横线改为下划线。传 `frames` 或 `name` 时去掉 `plan`。跨版共用风格有降级时查 `plan.styleNotice`。渲染后按 `loaded` 核对各栏实际模型、`hd`、`style`、`whiteBorder` 和 `withoutFit`。

### 按来源核对合并结果

```powershell
python -m form3d studio reconcile --character mio --against Base --version Trial --take Blink Face morph --take Gloss Hair material
```

`studio_reconcile` 的 `take` 接受多个 `[来源版本, 网格名, 通道]`。精确核对已登记播放数据，不生成或切换版本。每个指定通道对照来源，其余对照基准。支持 `shape`（位置、法线、切线）、`morph`（形态键偏移）、`rig`（骨架与蒙皮）、`uv`、`material`（材质和贴图）、`color`（顶点色含透明度）、`whole`（整件）。拓扑不同的局部迁移要另做适配检查，不可按顶点号认定继承。整件与分通道不能在同一网格混用。

`checks` 分清基准已有 `already_present`、本次与来源吻合 `adopted`、未带入 `missing`、另有差异 `diverged` 和无法逐项对应 `incompatible`。同时看 `unexpected`、`blockers` 和 `passed`。结果只表示数据对照，`retest_expressions` 提示需要重新做动作检查的网格。已决定启用时，给 `studio activate` 同样的 `--against` 和 `--take`，当前基准不符或核对失败时不切换。

### 物理烘焙与复用

停在某一帧编辑时，演播室按当前姿势计算。连续播放时，大型分层网格会在后台计算精细接触，两次结果之间跟随当前动作更新。导出时逐帧计算或读取完整结果。播放中的近似修正不会写入成片缓存。

默认导出会同时烘焙。下面三条命令分别用于提前计算、直接复用和只重算第 31 到 60 帧。换角色时使用对应的动作名。录制和烘焙应选择相同的动作范围、尺寸和帧率。

```powershell
python -m form3d studio render --reel 1 --action walk --size 1920x1080 --bake-only
python -m form3d studio render --reel 1 --action walk --size 1920x1080
python -m form3d studio render --reel 1 --action walk --size 1920x1080 --rebake 31-60 --bake-only
```

用 `--bake refresh` 强制重算整段，`--bake off` 跳过缓存读写。中断后用原参数和默认的 `auto` 重跑即可。已完成帧独立保存，最终视频仍会从头编码。改动作后，按当前姿势和上一帧的接触历史判断哪些结果仍有效。连续动作的改动可能影响后续各帧，切换到独立动作时重新判断。换机位或修改表演参数会先重新核对实际姿势。完整片段匹配时可按顺序预读。

物理缓存位于登记目录的 `<角色>/physics/<版本>/`，按需增长。保存内容取决于角色配置，包括 Form3D 弹簧、布料的动态状态、已接入的配饰控制和接缝任务，以及网格位移和复核结果。骨骼动画、表情、材质和画面仍在当前场景求值。VRM 自带的物理组件继续由原播放器更新，逐帧核对接触输入。角色没有配置衣层时不会生成衣层检查结论。

`--physics auto` 对较大的接触网格优先用 WebGPU 排除不相交的分支，精细判定、修正和复核仍用原有算法。显卡不可用时自动使用 CPU。可用 `--physics cpu` 或 `--physics gpu` 指定计算方式。要求显卡计算时，初始化失败会报错。测试冷启动可同时传 `--bake off`，以免直接复用旧结果。

`encode.physics` 记录各阶段的计算帧数、复用帧数及写入字节。`audit.intervals` 列出仍有相交的连续帧区间和峰值帧，`audit.pairs` 按部件给出峰值和面号。帧号从 1 开始，面号从 0 开始。相交包括内部接触，需结合成片判断是否可见。`maxChangeMM` 记录相邻帧修正量的最大变化，`seamDriftMM` 记录缝合点位移差。用 `--benchmark 10` 检查有声表演的实时播放帧率。录制输出帧率、录制时的提交间隔和现场播放帧率分别统计。

### 演播室录制

在导出窗口选「演播室录制 · MP4 60 帧」，或在命令行使用下面的参数。普通 GLB 也可以选这个格式。原有的 MP4 和透明导出保持原设置。

```powershell
python -m form3d studio render --id Nyxie-Voice-08 --format capture60 --size 1920x1080
```

录制范围是演播室的节目画面，包括角色、背景和演示图层。界面、桌面、麦克风和系统声音不入镜。配音从项目音轨合入。保持标签页在前台。需要支持 WebCodecs、OffscreenCanvas 和 H.264 硬件编码的浏览器。最大画幅为 1920 × 1080 或 1080 × 1920。采用 32 Mbps 目标码率，每分钟约 240 MB。

每秒计算 60 个时间点。预览和编码共用同一帧，备齐前 6 帧后启动预览时钟。准备时间记在 `prefillMs` 并计入总耗时。编码线程按顺序把数据发给本机封装进程，确认收齐后才完成导出。若持续超载会延长录制时间。检测到编码缺帧或乱序会停止并提示。普通预览、拖动和逐帧定位不经过这个缓冲。

```powershell
python -m form3d studio render --reel 1.75 --action hello,walk --size 1920x1080 --view full --trace 动作逐帧.json
python -m form3d studio render --id Nyxie-Voice-08 --format capture60 --size 1920x1080 --trace 口播逐帧.json
```

`--reel` 从各动作中段取指定秒数，按 60 帧录成无声 MP4。短动作只取实际时长，按输出帧率取整。省略 `--action` 时按角色动作库或原生 GLB 的动作列表依次录制。切换时重置动作，不做跨动作过渡。不要与有声表演 ID 混用。返回的 `cuts` 列出每段起始帧、长度和原动作偏移。长测每分钟约占用 240 MB。

录制结果 `encode.capture.profile` 按动作统计采集、预览、编码输出的长间隔，并给出各环节的 P95、峰值及对应帧。可选 `--trace` 将包含 `rows` 的完整记录保存到新的 JSON 文件，帧号从 1 开始。时间轴 `seconds` 和源时间 `sourceSeconds` 单位为秒。其余耗时为毫秒。重点看 `pose`（姿态、物理和提交前准备）、`render`（提交绘制）、`copy`（画面合成和传递）、`bufferLead`（负数表示迟到）、`encodeLatency`（从预览提交到编码输出）、`write`（本机请求到管道接收确认）及 `backpressure`（等待队列）。各线程并行，不能将这些数值相加。单帧写入确认不代表文件已落盘。

在 JSON 的 `encode.capture` 下，`captureLong` 是采集间隔超过 25 毫秒的次数，`long` 是缓冲后给预览画布提交画面时超过 25 毫秒的次数，`underflow` 是画面错过预定提交时间的次数。它们无法测量物理显示器的刷新。核对 `submitted`、`presented`、`encoded` 和 `sent` 可检查四个环节的帧数。服务端还会核对 MP4 的帧数、帧率与音画长度。`encode.writeSeconds` 计到封装进程关闭，包含录制准备和收尾。`encode.seconds` 另含成片检查。

`pose` 包括准备机位和帧数据的 `setup`、动作 `motion`、外观 `appearance` 和渲染前的收尾 `join`。对带表演绑定的角色，动作细分为骨骼与表情驱动 `rig`、接触 `contacts`、布料 `cloth` 和蒙皮矩阵 `skin`。外观分成衣饰准备 `garment` 和面部贴合、发饰等 `detail`。收尾分成并行任务等待与合并 `workers`、局部贴合 `liveFit` 和全身网格接触 `meshContacts`。另列的 `kernel` 是求解线程执行时间，`dispatch` 是往返时间扣除求解后的部分，包含消息调度和主线程繁忙时间。这两项会和主线程重叠，不能再加到帧时间上。原生 GLB 的动作段包含混合器、表情及物理更新，后面是相机准备。

用相同的 `--reel` 采样长度、动作顺序、画幅和后台工作量复测，按动作名和 `sourceSeconds` 对齐。重现加入全身网格接触前的表演绑定时可指定 `--contact-profile authored`，保留原有碰撞、布料、裙摆接缝和模型自带的接触配置。默认录制沿用当前演播室设置。对照时同时核对输出中的 `meshContacts` 和模型版本。录制按原帧率预存约 100 毫秒画面，开始后利用空闲时间最多额外准备 100 毫秒，额外画面按每像素 4 字节估算，上限 48 MiB。交互拖动不使用录制缓冲。

### 核对实时和录制记录

```powershell
python -m form3d studio render --character mio --action Walk --benchmark 10 --size 1920x1080 --trace live.json
python -m form3d studio diagnose --trace before.json --trace after.json
```

普通 GLB 或 VRM 用自带动画名或序号。配音表演用 `--id`。`--benchmark` 独立运行，不同时录制。交互加载时可提前准备碰撞线程和 GPU 缓冲，实际姿势到达才开始求解。测速记录在 `playback`，略过前 0.15 秒，计时点是完成绘制调用的时刻。逐面计算、稀疏接触、沿用旧解、无测量分别列在 `contacts`。沿用旧解时 `lagP95Ms` 和 `lagMaxMs` 度量姿势时差。异步完成的样本数与显示帧数不同。

`--trace` 可保存实时、单独烘焙或 capture60 的新 JSON。只读命令 `studio_diagnose` 接受 `traces` 路径列表。首份是对照，读 `comparisons` 里的差异、缺项与缓存状态。`sameRecordedLoad` 只覆盖记录内的条件。外部负载仍要自行保持一致。按 `measurements` 查看实时或录制预览的间隔、含启动用时、实际计算与复用数、超过 25 毫秒的送帧与编码回调，以及残留相交最集中的动作和部件。没有旧记录的逐帧证据时保留空值。

### 检查连续动作

夜希的 `check` 使用本次选定的演播室模型、动作混合、表情、蒙皮、碰撞和衣装计算。它不输出画面、配音或视频。先查看 `selection` 和 `motion.rig`，确认实际加载的模型、脸、眼、头发、身体及表情通道。普通 GLB 和 VRM 角色也可以用 `check` 检查已绑定的衣层和行走动作，用 `--action` 选自带动作名或从 0 开始的序号。没有动画时检查当前姿势。要查普通 GLB 的脚踝角度和悬空，还可以使用 [character_review 的 timing](../MOTION.md#检查折脚和悬空)。

```powershell
python -B -X utf8 -m form3d studio check --character nyxie --continuous
python -B -X utf8 -m form3d studio check --character nyxie --action lowlook --continuous
python -B -X utf8 -m form3d studio check --character nyxie --action walk --continuous
python -B -X utf8 -m form3d studio check --character nyxie --action standby --continuous
python -B -X utf8 -m form3d studio check --character nyxie --transitions lowlook:spring,spring:lowlook --continuous
python -B -X utf8 -m form3d studio check --character nyxie --transitions all
python -B -X utf8 -m form3d studio check --character nyxie --id 夜希_原来是片叶子 --version Fusion10-Lite-R1
```

| 选择 | 实际计算范围 |
|---|---|
| 不指定动作或使用 `--action` | 默认取代表帧，`--continuous` 逐帧。待机用 `--action standby` 单独检查 |
| `--transitions` | 每个方向单独计算。普通混合取五个位置，直接切换取边界两侧。涉及全身反应动作时逐帧覆盖混合区和前后相邻帧 |
| `--transitions` 加 `--continuous` | 从前一动作开头逐帧算到过渡结束后 6 帧，保留惯性。直接切换在边界重置 |
| `--id` | 整段按表演实际帧率逐帧模拟，使用该稿的节奏、镜头和互动。动作对检查使用独立的双动作时间线，无法代替这个步骤 |

命令的 `ok` 表示计算完成。先看 `motion.needsReview` 和 `warningSamples`，再到 `checked` 里找相应动作的 `warnings`，其中有首末帧、触发次数和阈值。帧号从 1 开始，切换帧号相对于这对动作。抽样时 `sampleFrames` 列出实际帧号。表演的 `events` 可定位主动作切换。检查讲解时还可看 `mouthFrames`、有效指向帧数 `aimFrames`、受限次数 `limited` 和最大偏差 `aimPx`。口型有变化只说明通道工作，音画同步仍应结合配音判断。

`motion.maxima` 中的 `L` 和 `R` 按角色自身左右标记。踝角相对原骨架的中立姿势，膝角以伸直为 0°。阈值用于筛查夜希这套骨架。鞋跟和前掌连续贴地至少三帧才测水平位移 `flatDriftMM`，跨抽样间隔不推算速度或滑步。右手撑地时 `fingerGapMM` 取食指、中指各自最低点中较高的一处。`supportFrames` 为 0 表示没有测到完整撑地时段。

`initialOverlapMM` 与 `residualMM` 分别是修正前、后的碰撞体重叠，`pair` 指向残余重叠最大的骨骼对。`seams.frames` 和 `constraints` 标明裙衬接缝实际参与计算的帧数和约束数。`seamCorrections` 是一帧内多轮求解累计的修正次数，`seamCorrectionMM` 是顶点修正量。两者都不能用来推断残余穿模数量或深度。服装分层、里外材质、局部遮挡和姿态观感需要看实际画面。定位到可疑帧后，可用 `render --action paw --frames 14,34,52 --continuous` 或 `render --id 夜希_原来是片叶子 --frames 147 --view full --continuous` 只出指定静帧。

### 固定地面行走和衣物穿模

用 `check --action walk --continuous` 检查整段。演播室默认把行走时缺少的水平位移应用到角色根节点，保留原来的起伏。看 `checked[0].travel.applied` 确认是否生效。`offsetsXZmm` 是相对起点的累计补偿，每个采样点为 [X, Z]，单位毫米。不要再叠加一次。`cycleXZmm` 包含动作自带的位移。`observed` 是两帧间同一只脚平踩地面的次数，`inferred` 是滚脚等阶段靠相邻速度估算的次数。加 `--ground in-place` 可保留素材原有位移做对照。

`motion.mesh.checked` 是每帧检查的网格配对数。先看 `residualFrames`，再按 `byPair` 找到相关衣层、最严重的动作、帧号和一对面编号。`before` 和 `after` 分别累计修正前后的交叉三角面配对，同一处会跨帧重复计数。`insideBefore` 和 `insideAfter` 另计封闭网格内部的顶点。`depthMM` 是该面沿求解方向所需的最大推移估算，`maxMM` 是实际应用的最大位移，`writeErrorMM` 是写入后重新读取的最大坐标误差。装饰件嵌接也可能有几何相交，数字无法直接说明镜头里露出了多少皮肤。

检查多层衣服时，`motion.mesh.stitched` 是配对的缝合点数，`seamDriftMM` 是两侧所加位移的最大差值，不含模型原有间距。`continuousFrames` 统计有连续前帧的样本，`maxChangeMM` 是把上一帧修正转到当前布面后，修正量的最大变化。排查跳动时要连续采样并检查动作切换前后。领饰和披肩的避让方向、外裙与裙衬的缝合方法见[深度穿模与接缝](motion/README.md#深度穿模与接缝)。

默认 `--mesh-contacts correct` 逐层修正并复核。用 `--mesh-contacts detect` 只记录，用 `--mesh-contacts off` 跳过网格计算。预览地址可加 `?contacts=off&ground=in-place`。高面数服装播放时可使用[后台预览](motion/README.md#连续动作与交互预览)。预览的近似帧不计入逐面检查结果。通用角色的 `motion.coverage` 为 `unconfigured` 或 `disabled` 时，没有完成网格检测。非标准命名或分层用 [接触配置](motion/README.md#固定地面和分层服装) 指定。

### 使用讲解稿

```powershell
python -m form3d studio compose .\台词.json
python -m form3d studio arrange --id 讲解 --chart .\数据.csv --save
python -m form3d studio render --id 讲解 --format mp4 --size 1920x1080
```

可以用已有配音和分句秒数生成口型。配音路径相对于 JSON 文件。网页新建口播还可使用中文文稿，需要配置本机语音环境。 也可把已有连读配音的 `timing.json` 直接传给 `compose`，它会用同目录的 `master.wav` 和 `cues`。数字、缩写需要指定中文读法时用下方 `lines`，只改对嘴文本，保留原始录音和字幕。只换剪辑、保留旧口型时直接复用人物层，不执行 `compose`。

```json
{"name":"讲解","take":"配音.wav","lines":[{"text":"把这张立绘做成能拆分的三维模型。","start":0.2,"end":3.1}]}
```

## 检查贴合部件的遮挡

当饰件在播放版上变色、断开或被遮住时，可先做正面静态测量。给出要检查的版本，下面的网格名和毫米坐标只用于夜希胸针。

```powershell
python -X utf8 -B -m form3d studio layers --character nyxie --version $version --front NX_Slit --back NX_Ruby --at-mm 0 1337.226
```

会话命令为 `studio_layers`，参数为 `character`、`version`、`front`、`back` 和可选的 `at_mm` 坐标对列表。不指定坐标时测前层中心和四周。`ok` 表示读取成功，`order` 表示实际前后顺序。负的 `gap_mm` 表示预期的前层被后层遮住。见[测量条件、旧版兼容和复核方法](../../references/optimization.md#检查减面后的前后顺序)。命令不加载演播室窗口、不改变版本、不渲染。

## 建模与播放版

按手中已有的文件选择一种方式。下面的例子使用不同的版本名。

```powershell
python -m form3d studio sync --character nyxie --version R03 --project .\造型.f3d --rev 3 --out .\夜希_R03.blend
python -m form3d studio build --character nyxie --version R04 --master .\夜希_R04.blend
python -m form3d studio build --character nyxie --version R04-Light --master .\夜希_R04.blend --quality light
python -m form3d studio publish --character guest --label 嘉宾 --version R01 --master .\嘉宾.blend --runtime .\嘉宾.glb --use
python -m form3d studio serve --character nyxie --version R04 --port 8421
python -m form3d studio activate --character nyxie --version R04
```

- `sync` 适用于通过 `apply` 确认、可以回写的 Blender 快照工程。指定新母版路径，默认用形态键保留几何修改。无法回写、修订不符或重开检查失败时停止。此路径只回写几何，贴图和材质修改需要先保存到对应母版。
- `build` 从已有母版生成新 GLB。可用 `--project` 和 `--rev` 记录已经包含在母版中的工程修订。此命令不会向已有母版写入修订。
- `publish` 登记已有的母版和自包含 GLB。调用方提供文件配对，登记检查播放版结构。夜希专用播放版还需要 `--adapter nyxie` 和对应的动作、语音、光泽资源，可用 `--home`、`--voice`、`--sheen` 指定。
- 默认先登记，通过 `--version` 试播。确认后用 `activate`，也可在生成命令加 `--use`。已登记的版本名不能覆盖。回退需要对应原文件仍在，关联工程时还需核对当前修订。文件大小或修改时间发生变化、资源丢失、工程修订改变，都会在 `status.changed` 中显示，启动和新导出会被拦下。这项检查不能判断两份任意文件的艺术效果是否相同。

## 角色支持

夜希使用[专用转换程序](roles/nyxie/blender_nyxie.py)。当前已登记的 19 个基础片段结合 27 个扩展动作和 6 个程序动作，共 52 个。另有表情、口型、动态发梢、猫耳、手势、服装接触修正和图表交互。Blender 母版的动作槽与演播室动作库分别维护。

转换程序按已启用角色的表演配置选取参考资产。新模型自带接缝、饰边和披肩分区标记，播放时按部件和标记定位。角色的 [profile.json](roles/nyxie/profile.json) 定义基础资源、动力参数、精度方案和旧网格兼容规则。本机角色目录的 `bindings.json` 提供实际骨架、部件和接缝对应关系，并可覆盖同名配置项。修改配置后用新版本名重新生成播放版，确认效果后再启用。夜希的 `build` 和 `sync` 默认使用 `standard`，其它精度从当前配置的 `quality` 选择。播放版的实际精度以登记和文件元数据为准，不能从名称推断。在命令中指定 `--version` 试播不会改变默认版本。

同一套骨架下，母版提供脸、眼睑、头发、猫耳、身体和服装几何。实时版沿用已确认的头发与猫耳贴图、光泽和配套服装图集。母版新画的贴图需要同步到实时图集。换骨架、重排服装顶点、重做 UV 或改变服装分区时，先更新绑定与接缝数据。版本检查会报告缺失的部件或失效的绑定，无法推断任意新角色的动作。

普通角色可用 `build` 导出 Blender 可见对象，或 `publish` 已有 GLB。可选择模型自带动画、调整镜头、预览和导出无声视频。用 `--action` 传原片段名或从 0 开始的序号，`--seconds` 指定时长。其他骨架需要各自的口型、动作映射和物理配置。

## 外部调用

Form3D 的 `--json`、`--file` 和 `--serve` 支持同名 `studio_*` 操作。可用字段见 `schema`。网页服务用 `studio serve` 单独启动。外部程序可读 `GET /api/studio`、`GET /api/list` 和 `GET /api/performance/<id>`。服务只监听本机。

```json
[
  {"op":"studio_versions"},
  {"op":"studio_status","character":"nyxie"},
  {"op":"studio_render","character":"nyxie","args":["--action","hello","--frames","32","--size","960x1080"]}
]
```

## 本地文件与依赖

- 版本登记在 `artifacts/form3d-studio/<角色>/`，包括启用记录、新建的播放版和角色绑定文件。可用 `FORM3D_STUDIO_HOME` 指定独立登记区。预览和缓存写在 `artifacts/.temp/form3d-studio/`。
- 夜希首次登记使用 `artifacts/midnight-cat/Nyxie-Realtime-09/` 下的 Fusion02 GLB、B4 光泽、动作表、三个接缝数据文件及表演工程。旧配音在同级 `Nyxie-Voice-08/`。仅在首次恢复本地资源后运行 `studio adopt-nyxie`。成片在角色目录的 `outputs/`。
- 重建夜希还需要 `artifacts/form3d-studio/nyxie/fusion02-bindings.npz` 中的原顶点对应关系、`Nyxie-Realtime-06/Nyxie-06.glb` 的动作骨架、`Nyxie-M04-UV02-Paint/NX_01_head_BaseColor.png` 及已有的绑定配置和基准播放版。角色文件留在本机。恢复项目时请同时恢复这些文件，版本登记里保存的是本机路径。
- 运行需要 Python 和 Node。根目录 `local.json` 的 `modules` 指向包含 node_modules 的工程，使用 Three.js 和 meshoptimizer。另有 `blender`、`ffmpeg`、`ffprobe` 路径。离线渲染使用本机 Chromium headless shell，路径可用 `FORM3D_WEBGL` 指定。语音分析可设 `FORM3D_SPEECH_PYTHON` 和 `FORM3D_LIP_MODEL`。图表 OCR、语音合成属于可选功能。
