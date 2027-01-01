# 发型设计的实现与源码依据

参数发型按编号保存各束的数值，手绘发型保存从根到梢的三维控制点。换脸、移动滑杆和撤销时，从原始角色及发型配置重新生成模型。

## 参数发束

带 `cut.style` 的发型使用第三版[连续发面](../designer_hair_sheets.py)。发顶、前额底层和后发共用同一个封闭网格。发梢从父发面最后一排网格继承顶点，沿宽度比例分开，各自收尖。外层刘海和侧发可以交叠，程序检测三角面相交后依次尝试抬高整束，避免局部扭曲。保存前对实际网格逐个发梢检查走向，用内外表面计算厚度，检查发根、底发覆盖及自交和互穿。无法排开的组合会报错。检测范围为静止头发，发饰、肩膀和运动中的碰撞仍需另外观察。

省略 `cut.style` 使用第二版[连续分缝和立体截面](../designer_hair_volume.py)。发根按角度排序，共用相邻分区的边界和高度采样。主发束从分缝逐层展开，离开头顶后按各自参数弯曲、收尖。程序根据横截面重叠范围决定哪一层有空间。第一版配置缺少 `parametric.version`，仍可用原算法打开。

截面 `profile` 可以选 `leaf`（弧形）、`ridge`（偏锋）或 `soft`（柔圆）。`thickness` 控制发身厚度，默认按宽度计算。发根压紧，发尾逐渐变薄。`puff` 控制发身外拱，`twist` 用度数控制截面扭转。新建时可以在 `cut.locks` 传入这些值，后续只改一束用 `strand`。

参数发型的 `form3d_check_hair` 会返回 `gaps` 和 `flat`。从四周和正上方对实际网格发射检测射线，查找底发露出的一片区域。允许窄分缝。根据发身多个截面的厚宽比中位数识别过薄发束，默认阈值为 9.5%，独立翘发不参与这项判定。这是当前工具的造型检查阈值，不能代替目视复核。第二版在预览和写入时都会拦截这些问题。

在 `form3d_preview` 试用以下输入。写入时把同一组参数交给 `form3d_edit`，去掉预览专用的 `mode`，并把示例中的版本号换成当前版本。

```json
{"if_rev":0,"mode":"contour","recipe":{"strands":{"cut":{"count":7,"sides":182,"back":226,"locks":{"F0":{"bend":-16,"length":98}}}}}}
```

`cut` 会重新生成整套发型。刘海数量用 `count`，每边的鬓发层数用 `layers`，刘海、鬓发、后发的基础长度分别用 `fringe`、`sides`、`back`。设定 `tuft` 可以增加头顶翘发。用 `part` 移动分缝，`volume` 控制两侧蓬松程度，`turn` 控制整体回勾。

已经创建参数发型后，单独调一束只需传 `strand`。下例调整中央刘海的长度、弯曲和分叉位置。

```json
{"if_rev":1,"strand":{"id":"F0","length":100,"bend":-15,"split":68}}
```

先用 `form3d_get_state` 的 `sections:["strands"]` 读取实际编号。奇数束刘海的中央为 `F0`，从正面看左、右分别为 `FL1`、`FR1`，鬓发和后发用 `S` 和 `B` 开头。在新建时的 `cut.locks` 中，`F1` 表示同时调整左右第一束，`FR1` 可单独覆盖右边。新加一束时，给 `strand` 一个新编号和已有发组 `group`。JSON 命令也可以用 `recipe.strands.strand` 提交同一对象。

长度是头部局部坐标下回勾之前的下垂距离，宽度和左右弯曲量也按同一尺度计算。正面看 `bend` 负值向左、正值向右。`curl` 正值内扣，负值外翘。`split` 为 0 关闭分叉，32 到 86 表示从发束的百分之几开始分开。两支共享根部网格。顶部翘发用长度控制高度，只支持单尖。保护双眼可能缩短刘海。单束变化需要重新计算间距，有时也会移动相邻发束，可通过预览的 `movement` 核实。

[发束生成](../designer_haircut.py) 先按发区排列发根，按重叠区间分配厚度和间距，再生成网格。[静态检查](../designer_hair_guard.py) 检测发根支撑、明显反复弯折、同一发束自交及不同发束相交。参数发型生成时自动检查，内层及根部相交也会拦截。旧手绘发型可用 `form3d_check_hair` 检查或启用 `guard`。旧发束共同起始的一小段接触单独计数。检查只覆盖静态发束，未验证动画、配饰碰撞或与原画的相似度。

以下链接固定到查阅的外部工程版本。

## 1. riel-gab/hairmesh

手绘工具先命中模型，笔迹离开表面后用经过上次命中点的平面保留深度，之后处理表面法线、采样密度与控制点。[射线与平面](https://github.com/riel-gab/hairmesh/blob/f7187ded5911e88e58cceef23958bd1a70fa4d74/hairmesh/core/freehand.py#L57-L84)、[抬高与锚点采样](https://github.com/riel-gab/hairmesh/blob/f7187ded5911e88e58cceef23958bd1a70fa4d74/hairmesh/core/freehand.py#L133-L193)。它沿导向线传递截面的宽度方向，并单独计算发梢的半径和旋转。[半径与截面基向量](https://github.com/riel-gab/hairmesh/blob/f7187ded5911e88e58cceef23958bd1a70fa4d74/hairmesh/core/tube.py#L107-L157)、[成环过程](https://github.com/riel-gab/hairmesh/blob/f7187ded5911e88e58cceef23958bd1a70fa4d74/hairmesh/core/tube.py#L459-L482)。镜像烘焙还要照顾共用锚点、截面朝向和三角形顺序。[镜像处理](https://github.com/riel-gab/hairmesh/blob/f7187ded5911e88e58cceef23958bd1a70fa4d74/hairmesh/core/symmetry.py#L193-L230)。

普通绘制从头皮、脸或发面起笔。进入空白背景时沿屏幕平行面继续，突然命中超过 24 毫米深的表面会保持前一深度，防止一笔穿到后脑。贴网绘制则先在视口投影中求引导面三角形的重心坐标，选朝向相机最近的交点并还原三维位置，离开网格后仍可延长发尾。UI 的 `evenPoints` 按累计长度抽取 4 至 15 个锚点。后端用已有的 [Form3D 发束几何](../hair/geometry.py) 传递截面方向。同步镜像反射生成后的顶点并翻转三角形绕序。拆分后两侧可以独立梳理。引导网格只用于编辑，不进入角色网格和导出模型。

## 2. relarar/Blender-AnimeHairSupporter

插件按累计弧长在两个倾角间插值，支持覆盖或累计。转骨架时可在曲线上增加采样点，再顺序创建父子骨。锥形曲线镜像还需翻转坐标及次序。[渐变倾角](https://github.com/relarar/Blender-AnimeHairSupporter/blob/72b85f71c6de867571645e28560773fd41c293c1/Anime%20Hair%20Supporter/maincurve_gradation_tilt.py#L82-L114)、[骨链采样](https://github.com/relarar/Blender-AnimeHairSupporter/blob/72b85f71c6de867571645e28560773fd41c293c1/Anime%20Hair%20Supporter/convert_curve_to_armature.py#L33-L103)、[锥形曲线镜像](https://github.com/relarar/Blender-AnimeHairSupporter/blob/72b85f71c6de867571645e28560773fd41c293c1/Anime%20Hair%20Supporter/tapercurve_mirror.py#L63-L76)。

[截面生成](../designer_strands.py) 将起始倾角和沿束扭转分开保存。扭转、收尖和发色使用平滑后的实际弧长，手绘速度不会改变这些效果的落点。长度和层间距在根部逐渐释放，内扣、外翘只旋转末段切向，不给整条曲线添加周期摆动。截面支持叶片、扁带、圆束和双棱。宽厚按弯曲半径同步缩小，防止弯内一侧翻折。严重折返会报告错误。

## 3. GixoXYZ/BlenderGBHTool

插件按样条创建骨链，可附到头骨，通过 Blender 自动蒙皮后再按根部距离去除或平滑权重。[头骨父级](https://github.com/GixoXYZ/BlenderGBHTool/blob/f347e7d509e2f255c10b60cfd7bbdef14326c41c/operators/rig_ops.py#L16-L47)、[发束绑定与清理](https://github.com/GixoXYZ/BlenderGBHTool/blob/f347e7d509e2f255c10b60cfd7bbdef14326c41c/operators/rig_ops.py#L293-L364)。发片渲染工具还负责各渲染通道输出。[发片渲染](https://github.com/GixoXYZ/BlenderGBHTool/blob/f347e7d509e2f255c10b60cfd7bbdef14326c41c/operators/hair_card_ops.py#L65-L98)。该仓库的扩展清单标注 GPL-2.0-or-later。[扩展清单](https://github.com/GixoXYZ/BlenderGBHTool/blob/f347e7d509e2f255c10b60cfd7bbdef14326c41c/blender_manifest.toml#L8-L16)。

[骨链生成](../designer_strands_rig.py) 用发束沿程位置分配归一化权重，发根跟头骨，每条动态链带一个末端关节。启用 `dynamic` 和 `sharedMotion` 时，同组原束按宽度加权得到共用骨链，镜像束另外共用一条。独立绘制的左右两边若要分别运动，放入不同组。原模型的关节序号保持不变。旧版发色通过顶点色保留，[插画材质](../designer_hair_paint.py) 则沿发流画渐变、暗边、挑染、细丝和高光带，输出内嵌 PNG。高光图案固定在头发上，实时受光由导出的法线和查看器的灯光决定。

## 4. thekesslereffect/groomlab

梳理笔刷跳过根点、按距离分配笔力，并可恢复原始段长。平滑笔刷利用相邻采样点。[段长约束](https://github.com/thekesslereffect/groomlab/blob/2a830cf38584e9a63ee03e2624430c764ac293c2/engine/core/src/brush.cpp#L184-L192)、[梳理权重](https://github.com/thekesslereffect/groomlab/blob/2a830cf38584e9a63ee03e2624430c764ac293c2/engine/core/src/brush.cpp#L353-L387)、[邻域平滑](https://github.com/thekesslereffect/groomlab/blob/2a830cf38584e9a63ee03e2624430c764ac293c2/engine/core/src/brush.cpp#L708-L729)。导入发丝使用头皮距离判断根梢与吸附，动力学则进一步约束杆件方向、弯曲与扭转。[根部定位](https://github.com/thekesslereffect/groomlab/blob/2a830cf38584e9a63ee03e2624430c764ac293c2/engine/core/src/guide_rooting.cpp#L41-L76)、[杆件求解](https://github.com/thekesslereffect/groomlab/blob/2a830cf38584e9a63ee03e2624430c764ac293c2/engine/core/src/simulation.cpp#L644-L792)、[弯扭约束](https://github.com/thekesslereffect/groomlab/blob/2a830cf38584e9a63ee03e2624430c764ac293c2/engine/core/src/simulation.cpp#L1158-L1180)。

[梳理工具](../designer/strands.mjs) 的笔刷范围由屏幕距离决定，在三维空间重建段长。按住 Shift 可局部平滑。每次拖动均使用按下时的控制点；根点只可在启用「移动发根」后单独修改。导向线过急的弯折会在保留两端的前提下局部平滑。轻摆预览通过骨骼试动展示绑定及参数响应，实际弹簧由支持该数据的运行时求解。未实现杆件物理求解器或所有发束间的自碰撞。

## 5. hrabanazviking/Hamr

Hamr 将头部近似为球壳，按角度、控制点与预设产生导向线，并记录可动发尾。[头部及导向线](https://github.com/hrabanazviking/Hamr/blob/5a93ad05f26992284973c74a03c4b7f916b9d01b/src/hamr/hair/mesh.py#L217-L246)、[各类路径](https://github.com/hrabanazviking/Hamr/blob/5a93ad05f26992284973c74a03c4b7f916b9d01b/src/hamr/hair/mesh.py#L260-L314)、[发尾变化](https://github.com/hrabanazviking/Hamr/blob/5a93ad05f26992284973c74a03c4b7f916b9d01b/src/hamr/hair/mesh.py#L647-L663)。弹簧调节将刚度、重力、拖拽和碰撞半径映射到实际运行时字段。[范围与参数](https://github.com/hrabanazviking/Hamr/blob/5a93ad05f26992284973c74a03c4b7f916b9d01b/src/hamr/rigs/spring_tuning.py#L288-L326)、[写入字段](https://github.com/hrabanazviking/Hamr/blob/5a93ad05f26992284973c74a03c4b7f916b9d01b/src/hamr/rigs/spring_tuning.py#L363-L386)、[应用骨链](https://github.com/hrabanazviking/Hamr/blob/5a93ad05f26992284973c74a03c4b7f916b9d01b/src/hamr/rigs/spring_bones.py#L390-L415)。

[发型库](../designer_strands_presets.py) 使用本项目头部在不同高度的宽度、前深和后深曲线。预设包括轻盈短发、披肩长发、姬发式、双马尾、高马尾、层次短发和[夜蓝波波头](../designer/styles/nocturne.json)。后者用交叠刘海、弧形鬓发、后脑底层、蓝染内层、蓬松外层、耳边碎发、发尾细卷和头顶弯发八组可编辑曲线构成。马尾沿固定束点到自然下垂处布置控制点。动态组有独立骨数、刚度、阻尼与重力，头骨上有两个球形碰撞体。

「避开双眼」按正面虹膜椭圆检查发束截面和相邻截面间的连线。在首次碰到虹膜的区间内细分 32 份，再回退发尾并重新收尖。镜像束会同时检查两眼。「贴合前额」根据当前模板眉间深度调整前发下段，保留发根和各层之间的相对距离。这些约束不处理发饰、服装、原模型自带头发及任意体表碰撞。斜侧视角和动态姿势仍须单独查看，发束弯折或穿眼严重时工作台会提示调整控制点。

## 发面与局部编辑

通过 `form3d_catalog` 请求 `{"section":"strands","details":true}` 可以取到参数范围、默认值和预设配置。新增发束时提交完整配置。修改已有编号时可以把以下参数用于 `form3d_preview` 或 `form3d_edit`。示例假设第 1 版有发组 `bangs` 和发束 `F4`，实际编号从 `form3d_get_state` 读取。局部编辑同样服从版本、锁定和冻结检查。

```json
{
  "if_rev": 1,
  "recipe": {
    "strands": {
      "patch": {
        "cap": {"hem": -77},
        "groups": {"bangs": {"illustrated": true, "relief": 14, "ink": 72, "grain": 68}},
        "strands": {
          "F4": {
            "sections": [[0,90,100,95,0,32],[55,115,78,84,-4,39],[100,64,93,40,10,14]],
            "split": 68, "division": 35, "splay": 24, "stagger": 18, "lift": 1.2
          }
        }
      }
    }
  }
}
```

每行截面依次为进度、左宽、右宽、厚度、倾角和拱高，倾角用度，其余用百分比。进度从 0 递增到 100。左右宽度分别以当前半宽为基准。`split` 为 0 关闭分叉，在 25 到 88 之间指定分开位置。`lift` 用毫米。分叉强制使用插画材质，两个发尖共用根部网格。分叉自身会检查退化面和自交，相邻发束、耳朵、脸和发饰仍需在不同视角复核。

从有对应标记的正交图起稿时，调用 `form3d_fit_hair_edges`，传入 `if_rev` 和 `fit.views`。每个视图的 `camera` 包含 `view`、`size`、`width_mm` 和 `center_mm`，坐标为头部局部空间。用 `a_px`、`b_px` 分别记录两侧的 `[进度, x像素, y像素]`，此处进度为 0 到 1，图像原点在左上。首次拟合至少需要两个不平行视角，两边按从根到梢的相同顺序取点。默认每侧有 4 个控制点，建议每条边至少 5 个标记，末端两边相接。

将返回的 `strand` 字段并入已有单束或补充 `id` 和 `group` 后加入发型。`spans` 保存从左到右的方向和宽度，可在工作台解除双边拟合。用 `report.edges_mm` 作为下次的 `prior` 可只调整一个视角。`report.after` 给出拟合曲线与标记的误差，贴合头皮、避眼、偏移和额外截面会进一步改变最终网格。可依次用 `geometry`、`illumination`、`material` 三种模式在相同姿势下预览。

## 调用与复核

在「发束」选好目标组，用「引导网格」建立本组的绘制曲面。「发区」可选刘海、鬓发、后发、头顶和发尾。「重建」使用当前发区的初始曲面。网格有 7 行、7 列，拖动单点、整行或整列都沿当前视图平面移动。开启「带动发束」后，距离拖动网格点 12 至 160 毫米可调范围内的当前组可见控制点会跟随，原发根固定。关闭后只改绘制面。翻转、重建、移除网格均保留已有发束。

用「沿网生成」一次加入 1 至 20 条可编辑的主发束，或选「沿网绘制」单独画一束。选中某束后，在「绘制」或「控点」下使用「重描当前束」即可替换它的曲线，保留编号、发组、镜像、截面和发色。默认从橙色发根起笔，勾选「移动发根」可重选起点。重描与直接绘制均替换或创建整条控制线。已有发束与网格之间没有永久绑定，联动结果直接保存在发束控制点中。

整组面板可以「复制为外层」或「镜像为新组」，再分别调离头皮高度、长度、宽度、扭转、发流平滑、渐变起点、高光位置和颜色。镜像为新组会解除原束的同步镜像。梳理和网格联动只影响所选组中未隐藏的发束。每套发型最多 32 组、160 条主发束，镜像副本不占主发束数。每条曲线可编辑 2 至 64 个控制点。

在发束工具中选发组后，可用「主发流」拖动整组走向，或用「整组轮廓」拖动外侧边界。手柄根据当前视角下各束真实截面的投影计算，转到侧面可以调纵深。每个控制点按它离选中截面的弧长和离所选外沿的距离平滑分配位移。按住 Shift 扩大到整段，根点保持不动。联动后的结果直接保存到各束的控制点，随后仍可逐束微调。设计参考了 HairMesh 对分段导向索引的处理。[多导轨截面](https://github.com/riel-gab/hairmesh/blob/f7187ded5911e88e58cceef23958bd1a70fa4d74/hairmesh/core/sections.py#L31-L59)。

「存发型」和「存发组」导出独立的 `form3d-strands/1` JSON，包含来源模板、类型及配置。在另一模板用「载入发型」可替换整套发型，载入单组则分配新编号并加入当前发型。不会把来源模板的身体、脸型或骨架写进发型文件。头部坐标系跟随当前模板的身高与头部大小。原发型开关指向目标工程原有的刘海及后发，文件本身只保存可编辑的发束、开关、颜色和动态参数。[工具测试](../../tests/test_designer_strands.mjs) 覆盖正面、侧面、背面选边、镜像、梳理和导入校验。

通过 `designer_catalog` 读取 `sections: ["strands"]`，可获得完整预设、四类插入样式、局部坐标原点与缩放比例。三维坐标按头部局部毫米给出，Z 向上，正面朝负 Y。任一预设的 `config` 可作为完整配置编辑并保存。显式提交的 `groups`、`strands` 数组整体替换对应列表，发束通过 `group` 引用发组的 `id`。例如在第 0 版上应用双马尾，可发送以下请求。

```json
{"op":"designer_edit","if_rev":0,"recipe":{"strands":{"preset":"twin"}}}
```

可用 `designer_state` 查看版本和保存的参数。发型预设替换原刘海与后发，保留头皮。绘制或添加发束也可保留原发型。未锁定时，`recipe.strands` 提交空对象恢复工程原发。已有发组上锁时，工作台切换预设、重置和载入整套发型会保留锁定组、成员及护眼开关。外部调用只提供 `preset` 或请求重置时也会合并保留。若显式发来修改了锁定组、移入移出发束或覆盖原锁的完整配置，接口返回 `locked` 并保留原版本。

确需改动单个已锁组时，先读取当前配置，修改对应组，再在本次请求顶层加入 `"unlock_strand_groups":["bangs"]`。列表只能包含当前已锁组的编号，并须同时提交 `recipe.strands`。提交后是否锁回由对应组的 `locked` 值决定。若整节发束已锁，先按工作台通用方式解开整节锁。此权限不会保存到导出的发型文件。

[后端测试](../test_designer_strands.py) 检查原生模板各预设的三角面、正面眼睛可见性、镜像绕序、引导曲面与改色持久化、弯曲限制、发组锁、版本恢复及导出的 GLB 蒙皮属性。Sick 的头部适配另以工作台预览和多角度材质渲染复核。
