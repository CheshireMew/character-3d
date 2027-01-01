# 夜希静态分层审查

[头发和眼睛](examples/eye-design.json) · [裙摆和胸饰](examples/garment.json) · [脸宽与线稿](examples/nyxie-sections.json) · [局部修形](examples/local-section-fit.json) · [闭环褶边](examples/closed-ruffle.json) · [双层褶边、袜环和按部位取回旧版](REFINEMENT.md)

## 跨动作贴合

在 Blender 母版上使用 [live_fit](MOTION.md#跨动作实时贴合)。[Fusion01 示例](examples/nyxie-live-fit.json)按左右眼分别保持整条上睫毛的形状。[Fusion10 示例](examples/nyxie-live-fit-fusion10.json)保留原有 Brow01、Fusion03 和衣服避让修改器，仅对剩余的睫毛根部穿插作局部修正。按母版选择一次配置，两份配置均可复用到新动作，不会修改下方登记的播放版。

## 确认你看到的是哪个版本

在 character-3d 根目录运行 `python -B -X utf8 -m form3d studio status --character nyxie`。夜希示例固定使用本次核对的 `Fusion10-Lite-R1`。图顶显示角色和播放版，`r0`、`r1` 等是当前 Form3D 工程内的修订号。每次换模型应新建检查工程。`kind: "studio"` 省略 `version` 会读取当前生效版，指定 `meshes` 可只取有关网格。版本未就绪会报错。原播放文件需保留，预览按需从里面读取贴图。

这里检查的是登记的 GLB 静态网格，不会写回角色或切换当前版本。`anime` 预览使用原 UV、基础色与金属粗糙度贴图，光照、描边和透明材质与 Blender 成片有差异。遮挡按几何深度统计，包括半透明布料。要修改绑定角色，先从对应 Blender 工程 `capture`，在快照中提案与复查，再对支持回写的部件另存、重开检查。不要把播放版的顶点编号用于源工程。

## 先查结构，再动模型

遇到不熟悉的结构或连续返修时，先查对应的公开免费教程，确认部件怎样连接、哪里固定、哪里可以自由变形。用一个局部样件或只读检查验证判断，再动完整角色。圈选一般标出问题范围。用户明确指定分界线和遮挡方向时，把线换算到对应机位的单格坐标，分别检查遮挡侧与保留侧。原画定整体外观，用户选定的结构图可单独决定缝法、层长和收口。图里未经指定的饰件、发色和表情不随之引入。

1. 先用原画确认正、侧、背的共同形态。生成的线稿要核对数量、连接、遮挡和左右方向。相互矛盾的线条标成待确认。固定正交相机中心、宽度、分辨率和视角，保留原始静态版。
2. 把可见表面、投影线和隐藏一层后的图放在一起看。眼角异常时先隐藏侧发，再保持相机不动单独隐藏虹膜。对照眼白边界、睫毛厚度、眼尾方向和脸缘。恢复头发再查发缝、中央交叉、侧发自然下垂和耳前覆盖，别为露出一只眼睛把整束发丝拗弯。
3. 外裙、浅紫内层和短裙逐层检查。由腰头追踪到下摆，看回折是否有深度、前片有没有压住短裙、背面有没有逐级落下。胸饰和飘带要查侧面接触、开口和穿插。`NX_Details` 包含多种饰件，隐藏整组只能定位到组。需要分到具体发束或小零件时用源工程快照。
4. 每次先修引起问题的结构。用同一组机位比较基准版和候选版，检查邻接部件有没有退步。确认静态成立后再检查眨眼、转头、走动及布料跟随。仅在动作里出现的偏差先排相机、姿势、骨骼权重和碰撞。
5. 不能用单个角度、线条重合率或无相交直接判定完成。判清是哪层的问题，保留图和修订号，请未参与该部件制作的人复核。结果冲突、缺少关键参考或连续返修没有可见改善时，保留已验证的基线，记下阻碍与下一步，不自动通过。

## 量脸宽和试改太阳穴

在仓库根目录分别运行下列示例，省略 `--db` 时只在内存中建工程。出图的命令使用未占用的新文件名。第一条还需要本地透明线稿 `artifacts/midnight-cat/v39-head-lineart.png`。文件名记录线稿制作阶段，本次模型由 `create` 指定。

~~~powershell
python -B -X utf8 -m form3d --file form3d/examples/nyxie-sections.json
python -B -X utf8 -m form3d --file form3d/examples/local-section-fit.json
~~~

先区分三种测量。正面 `visible` 的每行可能有多段露肤，`isolated` 是隐藏其他部件后的目标投影，`sections` 直接以毫米量取三角面与水平面的交线。夜希的 `NX_Face` 还含人耳。以 Z = 1475 毫米为例，整个截面宽 178.37 毫米，取 Y 在 −160 到 −38 毫米之间的脸部后宽 154.34 毫米。这里的范围只适用于这版模型，换角色请重新定位。

~~~json
{"op":"sections","role":"NX_Face","axis":"x","window_mm":[-160,-38],"z_mm":[1460,1475,1490,1510]}
~~~

`role` 可以是部件 ID 或已登记的三角面分区。量 X 时 `window_mm` 限定 Y，量 Y 时限定 X。未切到表面返回 `empty`。相邻三个有效截面的 `turn_deg` 提示哪一侧转向较快。遇到跳变先检查取到的是否仍为同一层，例如检查后脑勺时留意是否切到了颈部。

局部修形示例只演示左右各内收约 0.5 毫米。先读两边各自的坐标，保留原有左右差异。`targets_mm` 每行依次给出 Z 高度、负侧和正侧的目标绝对坐标，填 `null` 表示该处该侧不加位移。`bounds_mm` 限制上下范围，`core_mm` 保护中间区域，`fade_mm` 控制从中间到两侧以及靠近前后边界的过渡。接缝和受保护分区保持固定。只沿指定轴插值位移，范围两端逐渐归零。网格密度与保护范围可能限制移动，以 `actual_mm` 和 `residual_mm` 为准。对比时用 `base` 和 `rev` 复测下巴、额头及另一轴，示例不会执行 `apply`。

用遮罩时，`static_review.mask_layer` 和已配准参考的 `layer` 都默认用 `visible`。只有掌握完整轮廓才选 `isolated`，此时遮挡仍单独记录。`fit_reference` 可以同时给 `bounds_mm` 与 `fade_mm` 限定高度和边界衰减。把不确定的线条放入 `ignore_px`，留出侧面或斜面作 `holdout`。局部影响范围的用法可参阅 [Blender 比例编辑](https://docs.blender.org/manual/en/latest/editors/3dview/controls/proportional_editing.html)。

## 同机位叠图与配色

`columns` 可按顺序选 `candidate`、`clay`、`cut_clay`、`overlay`、`cut_overlay`。后两列只叠加对应机位的透明线稿，`cut_` 需要提供 `hide`。比较两个修订时，白模和叠图列还可加 `base_` 前缀。直接用 `views` 指定正面、水平角或 `{"yaw_deg":75,"elevation_deg":28}`，正仰角表示相机在上方。改动后沿用原相机、参考、遮罩层和取样行。

线稿写在 `references` 对应机位的 `lineart`，需要固定相机。未经配准时给两组 `[原图像素, 模型三维毫米坐标]` 作为 `anchors`。示例选择眼睛高度的中点和下巴，整张图一起平移、旋转、等比缩放。不要拿待验的两侧脸缘做锚点。已对齐的等大透明图可省略锚点。`opacity` 在 0 到 1 之间，须大于 0。只有二值遮罩参与误差计算，叠图本身不驱动修形。

用最初获确认的原画作配色基准。配准后给 `design.references` 中的参考项指定 `image` 和 `motifs`，例如 `{"hair":{"box":[120,40,150,62]}}`。仅给取样框时，读取共同可见区域的 RGB 中位数，`delta_rgb` 为材质预览减原图，排除低透明度像素、遮挡与排除区。颜色明显改变时仍能量出偏移。另给 `color` 与 `tolerance` 时继续按指定颜色找图案。取样框避开高光和阴影，预览光照也会影响读数。

## 短裙、袖口与发饰

运行 `python -B -X utf8 -m form3d --file form3d/examples/closed-ruffle.json` 可查看独立样件。短裙的花边沿裙边缝一圈，外裙与内衬分别检查。量裙长时分开记录腰到黑色裙边、腰到花边最低点的距离。袖口沿自身裁片边界缝制，局部花边可用 `interval`。参考 [CLO 抽褶教程](https://support.clo3d.com/hc/en-us/articles/360025440553-Shirring-ver5-1-0) 和 [缝线方向与角度](https://support.clo3d.com/hc/en-us/articles/115002324608-Edit-Sewing) 分开考虑褶距、起伏和缝接方向。

`sewing` 的 `detail:"ruffle"` 指定 `rows` 后用多排网格从缝线向自由边展开。闭合衣片整圈共享首尾顶点。用 `count` 控制褶数，`width_mm` 控制布条宽，`height_mm` 为厚度，`lift_mm` 控制起伏。`turn_deg` 决定起始方向，`curl_deg` 控制末端卷曲，`phase_deg` 调整各褶的位置。每褶至少六段，沿宽度用 2 到 64 排。省略 `rows` 沿用原拓扑。用 `pairs` 查自交及裙身穿插，切换整圈和开口需另建。这里生成可编辑的静态几何，动作中的重力与碰撞需单独检查。

发顶先看分缝和根部连接，发梢再查侧面厚度、收尖和空隙。猫耳要从斜后方看折边、耳背轮廓和内侧毛根的附着。月牙被遮住时先查 `blockers`，再用拆出的头饰与发束查 `pairs`。工作图保留在审查中。对外展示优先使用已确认的原画和着色模型，指导手册把返工原因写成文字，技术白模只用于需要看结构的页面。

## 读图和定位

`static_review` 的 `only` 限定场景，`focus` 是要量的部件，`hide` 指定对照列临时隐藏的其余部件。`base` 默认等于 `rev`，只查单版时可省略。`protect` 同时检查可见区域、几何位移与样式变化。若图上的轮廓没动，`geometry.axis_peak_mm` 仍可揭示纵深上的改动。`rows_px` 可取指定高度的像素区间，区间右端不包含在内。`out` 使用新的 PNG 路径，省略时只返回数据。单独出线图可用 `render` 的 `mode: "projection"`。

`references` 按机位给路径或 `null`。原画仅并排显示。要量差异，显式固定 `camera.size`、`center_mm`、`width_mm`，为相应机位给 `{"image":"front.png","mask":"visible.png"}`。单通道遮罩用 255 标出目标可见区，背景取 0，分辨率和机位与投影一致。红色表示少了，青色表示多了。`target_error` 对应遮罩，`changes` 对应两版变化。

`blockers` 给出挡在前面的部件、像素和视线深度差。把该行的 `camera` 和 `pixel` 传给 `probe` 看命中。深度差不能当作两表面的最短距离。`isolated` 单看目标，`visible` 看组合结果，`cutaway` 看隐藏后的变化。`touches_frame` 为真时先排除裁切。`pairs` 按指定三角网格对检查相交，同一 ID 写两次检查自交。相交与画面重叠要分开判断。

夜希眼睛示例启用 `split_iris`，校验 `NX_Eyes` 的顶点分区、连通性和左右方向后分出 `NX_Iris.L`、`NX_Iris.R`，只隐藏实际虹膜网格。本版隐藏虹膜后仍有一圈边界。正面眼睛图右列的局部坐标 (75,116) 和 (76,116) 都命中 `NX_Eyes`，但后者落到约 35 毫米后的内层。看这列可以确定虹膜位置，不能把开口内的区域认作完整眼白。更换拓扑要重新核对。

独立的自建眼型使用 `style.face` 与 `style.eyes`，`style.lashes` 可调 `reach_mm`、`thickness`、`drop_mm`。仅这类程序眼型用 `without_iris` 或 `eye_layer`（`opening`、`iris`、`sclera`、`lashes`）。

## 外部人员或 Agent 复审

使用同一个 `--db` 文件。以下示例接在头发和眼睛工程后，姓名替换为实际参与者，结论必须在看过图之后单独提交。

~~~json
{"op":"review_open","title":"侧发遮住眼尾的范围","parts":["NX_Eyes","NX_Lids"]}
~~~

把返回的任务号填进 `task`，用 `authors` 如实列出参与该部件制作的人员。固定相机便于返修复查。

~~~json
{"op":"static_review","task":1,"authors":["制作者甲"],"base":0,"rev":0,
 "focus":["NX_Eyes","NX_Lids"],"hide":["NX_Hair"],"protect":["NX_Face"],
 "camera":{"size":[360,346],"center_mm":[0,0,1563],"width_mm":445},
 "views":["front",45,"side"],"mode":"anime","out":"hair-review-01.png"}
~~~

独立审查者用实际的 `task`、`round`、`rev` 回填 `review_verdict`，`reviewer` 填身份，`verdict` 选择 `accept`、`revise` 或 `blocked`，`note` 写明判断依据和需改之处。工具按已申报的部件与人员检查自审、过期轮次和机位变化，无法验证身份或替人作审美判断。

`review_queue` 的 `next_id` 指向最早可做的问题。空闲执行者从这里接活，待审和受阻项单列追踪。返修保留原号，在新修订上重新出图。新发现另开任务。外部协调者可安排三名执行者交叉审查，按实际可用人数分工。没有独立审查者就保持待审。`accepted_at_head` 只表示所有登记问题都已在当前版本通过。工具不会启动 Agent 或自动发布模型。

## 自建结构

`panel` 是有厚度的参数衣片。`rails` 每行依次写腰部和下摆的三维坐标，共六个毫米数值。按沿布面走过的顺序排列，回折处也要记录前后深度。`thick_mm` 必填，`sag_mm` 控制下垂量，`samples` 为每段横向采样和纵向分段。`mirror` 使用右半片并在末行回到 X=0，`closed` 闭合时镜像首行也在 X=0。可用 `reshape` 的 `row` 和 `set.waist_mm`、`set.hem_mm` 改一条褶线，也可不传行号改厚度或垂量。包边、贴片随上游修改。它描述静态裁片，动态布料仍需单独验证。

`locks` 的相邻发束共享边界，`retrace` 调整共边时同步更新两侧。自建骨架和发束链可随网格导出，示例见 [结构测试](test_patterns.py)。本版不再支持旧角色专用的模板、预览和物理命令。旧工程留存原件，使用本机来源重新建立检查工程。
