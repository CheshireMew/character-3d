# 脸型与身体比例的实现依据

Form3D 在固定底模上重算每次编辑。Sick 使用本地登记的形态键和骨架，原生头像与全身模板使用自己的截面、眼口和人体生成器。以下链接固定到查阅时的源码版本。只参考算法，没有引入这些仓库的网格、参数库、权重、程序代码或运行依赖。

## anime-body

`Library::change` 合并全身及局部位移，`moved_bones` 对关节采样同一位移。`build` 同时移动静止点与表情终点，再用两者之差生成新表情。`Solver::solve` 联立腿长、躯干与臂展，并迭代拟合围度。[位移和关节](https://github.com/aigamedev916/anime-body/blob/e82a014a569f76ff881bc710ff371254517729cc/body_gen/src/lib.rs#L290-L340)、[表情终点](https://github.com/aigamedev916/anime-body/blob/e82a014a569f76ff881bc710ff371254517729cc/body_gen/src/lib.rs#L390-L418)、[尺寸求解](https://github.com/aigamedev916/anime-body/blob/e82a014a569f76ff881bc710ff371254517729cc/body_gen/src/solve.rs#L174-L225)。

[比例变换](../designer_shape.py) 按角色的脚踝、膝、胯、肩、腕和颈部定位。身高从脚踝向上分配，腿身比在躯干上补偿长度。关节和头饰锚点跟随身体。`_transport` 对同一区域按 `F(顶点 + 表情位移) − F(顶点)` 计算新位移。

[尺寸反求](../designer_measure.py) 借鉴了同时求解头顶和裆高、抵消肩宽对臂展影响的做法。它在原生全身和 Sick 的静止 T 形姿势上测量净身高、头身比、肩关节间距、臂展、内腿长、膝高、肘腕距、手长和脚长。身高与内腿长从角色的足底起算，排除衣物和头发，头身比以头顶到下巴为一头长。肩宽是肩关节中心的横向间距，和衣服的外肩宽有区别。

每项尺寸启用对应的未锁定滑杆。求解时只在测量点上执行同一套身体变换，用有范围限制的最小二乘法联合拟合，最后按滑杆步长取整并重建角色。返回的偏差是重测值减去目标值。若需改身高但保持原臂展，可在[体型页](../designer/measure.mjs)点臂展实测值，将它和目标身高一起提交。未导入外部人体数据。两套底模的腰胸截面不同，因此没有借用对方的围度求解器或估算围度。[量体测试](../test_designer_measure.py) 以已知滑杆生成目标尺寸，再验证联合反推、锁定和超范围行为。

「身高」控制腿和躯干的伸缩。「全身等比缩放」对应 `body.scale`，默认 100%，范围 65% 至 165%。默认反求保留现有缩放。勾选「允许整体缩放」或向 `designer_measure` 提交 `allow_scale: true` 后，指定身高时会优先等比缩放。多项目标有冲突时也允许调整未锁定的比例。若只想等比改变尺寸，可以锁定普通身高滑杆，只设置净身高目标。衣物与发束先在原有坐标生成，最后以脚底所在平面为基准统一缩放顶点、骨架、头部锚点、表情位移、发骨碰撞半径和相对偏移。

## CharMorph

`NumpyMorpher._do_all_morphs` 从选定的一级体型重新计算二级形态和组合。`SoftBinder.calc_binding_kd` 对多个近邻归一化加权，骨架模块也可从标记点重建关节。[形态重算](https://github.com/Upliner/CharMorph/blob/ec5e13dcd5a7330b35fa7474b3abd2f406d77bd2/lib/morpher_cores.py#L426-L441)、[近邻绑定](https://github.com/Upliner/CharMorph/blob/ec5e13dcd5a7330b35fa7474b3abd2f406d77bd2/lib/fit_calc.py#L171-L185)、[关节拟合](https://github.com/Upliner/CharMorph/blob/ec5e13dcd5a7330b35fa7474b3abd2f406d77bd2/lib/rigging.py#L267-L279)。

[脸部编辑](../designer_face.py) 的 `deform` 从固定场景求绝对参数，保留已有雕刻、颜色与绑定。Sick 调眼型后，`_blink` 在闭眼终点附近取最多 12 个点，用距离加权传递变化，减少上下眼皮闭合处的缝隙。Form3D 已有骨架和关节坐标，所以不需要导入 Blender 骨架或依赖另一张网格的顶点编号。

下半脸长度、两颊圆润度、下颌收窄和下巴弧度通过连续变形调整轮廓。眼裂开合、眼尾走势、眉弓和挑眉控制眼周。嘴角弧线、左右轻挑和横向舒展作用于口周。每个区域向边缘平滑衰减，嘴部动作和眼睑的调整分开计算。Sick 的眼皮和眼窝共用一圈顶点，内侧三角面在闭眼时会让眼皮明暗翻转。[眼眶法线](../geometry.py) 按该底模已有的 UV 分界取外侧皮肤计算，[交互预览](../designer/viewport.mjs) 在拖动和表情变化时同样区分两侧。它不改变原始顶点顺序。

## MB-Lab

`smart_combo` 限制组合权重，`correct_morph` 根据局部包围盒的尺寸变化修正位移。`correct_morphs` 先恢复待修正的形态再重算，`calculate_morph` 根据权重差移动点。[权重组合](https://github.com/animate1978/MB-Lab/blob/063bff04e60f3e7c651fda628c30f5d83f3f3078/algorithms.py#L166-L203)、[局部比例](https://github.com/animate1978/MB-Lab/blob/063bff04e60f3e7c651fda628c30f5d83f3f3078/algorithms.py#L274-L301)、[重算顺序](https://github.com/animate1978/MB-Lab/blob/063bff04e60f3e7c651fda628c30f5d83f3f3078/morphengine.py#L304-L328)、[权重差](https://github.com/animate1978/MB-Lab/blob/063bff04e60f3e7c651fda628c30f5d83f3f3078/morphengine.py#L407-L419)。

`_fit` 只应用相对基准工程的权重差。`_iris_details` 分左右眼测量虹膜和瞳孔实际尺寸，把高光与瞳孔放回调整后的空间。竖瞳、星形和心形共享形状权重，并随混合强度限制最小尺寸。这样可减少眼睛与瞳孔同时缩小时的翻面。没有采用 MB-Lab 专用的顶点区域或全套组合库。

## MakeHuman

`UniversalModifier.getFactors` 把有符号的参数分解成负向、中间和正向目标。`Human.applyAllTargets` 从静止状态重算形态、代理物和骨架，再恢复姿势。[双向参数](https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/makehuman/apps/humanmodifier.py#L519-L543)、[更新顺序](https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/makehuman/apps/human.py#L1147-L1182)。

`_imported` 将成对的宽窄、长短等形态键合成单个滑杆，只有一个方向时只开放可用范围。旧工程若已混合左右不对称参数，则保留独立调节。Sick 自带衣物使用对应区域的形态键，同时跟随身体的比例变换。原生全身的默认衣服和衣橱版型会根据最终的身体表面[重新裁衣](../designer_wardrobe.py)，衣服顶点数可以改变。没有套用 MakeHuman 的人群分类或代理文件。

## MPFB2 的 MakeTarget

`MPFB_OT_WriteTargetOperator.hardened_execute` 先核对当前活动目标，再调用 `TargetService.get_shape_key_as_dict` 提取相对位移。导出处理单位与坐标轴，镜像则使用匹配的顶点表。[写出入口](https://github.com/makehumancommunity/mpfb2/blob/33c2ef9af463d4e3c245026dfb5e27902584102c/src/mpfb/ui/create_assets/maketarget/operators/writetarget.py#L62-L81)、[稀疏位移](https://github.com/makehumancommunity/mpfb2/blob/33c2ef9af463d4e3c245026dfb5e27902584102c/src/mpfb/services/targetservice.py#L394-L418)、[坐标转换](https://github.com/makehumancommunity/mpfb2/blob/33c2ef9af463d4e3c245026dfb5e27902584102c/src/mpfb/services/targetservice.py#L448-L477)、[对称表](https://github.com/makehumancommunity/mpfb2/blob/33c2ef9af463d4e3c245026dfb5e27902584102c/src/mpfb/services/targetservice.py#L584-L621)。

`_active` 索引真正参与形态变化的点，减少比例更新时的表情计算量。[局部修形](../designer_sculpt.py) 按当前角色的顶点顺序保存独立修形层。笔刷沿网格边计算影响范围，可以在同一部件内左右镜像。保护区支持边缘渐变，原生模板的已知接缝默认固定。多个图层可以共同驱动一层修正，强度取各驱动层正向权重的乘积。遇到挤压时只平滑该笔已经触及且允许移动的点，仍会翻面的编辑会被拒绝。

在[修形面板](../designer/sculpt.mjs) 导出单层 `.target` 时以 100% 强度记录顶点编号和 XYZ 毫米位移，保留本层保护区效果，不叠加组合权重或全身等比缩放。复用时需要部件和顶点顺序一致，顶点总数相同也不能保证两个底模兼容。原生和 Sick 的拓扑均与 MakeHuman 不同，不能直接共用它的镜像表或目标文件。

## 适用边界

[造型库](../designer_shape_presets.py) 按底模的实际控件筛选。两套全身模板各有 8 种脸型、9 种眉眼、7 种嘴形、6 种体型和 8 套组合。选择单项会恢复本区其他标准滑杆的默认值，保留整体缩放。夜曲 `nocturne` 由桃心短脸、月牙猫眼、弯月微笑和轻盈长腿组成。相同风格在不同底模上会有不同细节。未知来源的工程只使用已登记的形态键和能识别的结构。局部翻面检查针对编辑新引入的异常，无法排除所有衣物互穿或极端表情组合。[脸部和身体测试](../test_designer_face.py) 覆盖头颈和口腔接缝、闭眼、衣物联动、锚点与骨架。[修形测试](../test_designer_sculpt.py) 覆盖保护区、组合和位移复用。
