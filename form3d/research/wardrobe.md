# Form3D 衣橱的源码调研与设计取舍

衣橱保存款式、版型、颜色与佩戴位置。先完成体型和发型，再从当前表面生成衣物，最后把服饰交给统一的材质和动作系统。以下链接固定到本次阅读的提交，便于复核。实现沿用 Form3D 自身的网格、蒙皮和导出格式，没有复制下列项目的代码、模型、贴图或服装包。

## Unity Multipurpose Avatar

[UMA 的许可文件](https://github.com/umasteeringgroup/UMA/blob/ec4f46de402122ff0f99d7c590dcf7082ccda016/LICENSE)为 MIT。阅读时把配方声明、穿戴动作和最终组合分开检查。

- [UMAWardrobeRecipe.cs 第 13–46 行](https://github.com/umasteeringgroup/UMA/blob/ec4f46de402122ff0f99d7c590dcf7082ccda016/UMAProject/Assets/UMA/Core/DynamicCharacterSystem/Scripts/UMAWardrobeRecipe.cs#L13-L46)记录替换目标和不兼容列表。列表注释明确说明它用于追踪，并不保证自动解决冲突。是否真正压掉一件衣服要继续看构建逻辑。
- [DynamicCharacterAvatar.cs 第 2678–2714 行](https://github.com/umasteeringgroup/UMA/blob/ec4f46de402122ff0f99d7c590dcf7082ccda016/UMAProject/Assets/UMA/Core/DynamicCharacterSystem/Scripts/DynamicCharacterAvatar.cs#L2678-L2714)将追加式物件收进同槽位的列表。普通替换会先通知移除旧件，如果旧件属于套装，再处理套装引用。[第 5350–5474 行](https://github.com/umasteeringgroup/UMA/blob/ec4f46de402122ff0f99d7c590dcf7082ccda016/UMAProject/Assets/UMA/Core/DynamicCharacterSystem/Scripts/DynamicCharacterAvatar.cs#L5350-L5474)先收集抑制关系，再依角色定义的顺序处理主件、附加件与隐藏标记。
- [第 5535–5645 行](https://github.com/umasteeringgroup/UMA/blob/ec4f46de402122ff0f99d7c590dcf7082ccda016/UMAProject/Assets/UMA/Core/DynamicCharacterSystem/Scripts/DynamicCharacterAvatar.cs#L5535-L5645)将单个网格遮挡资源与集合归并到对应槽位，核对网格兼容性并去重。遮挡数据与来源网格之间有明确依赖。

**采用的做法**　Sick 与原生全身模板的上装、裙子和披肩各有一个底层，三类合计可再叠穿 12 层。每个追加衣层都有独立编号、接缝余量、颜色、布料、透明度和饰边，复制、移位或隐藏时连同本层袖口、扣子和滚边一起处理。上装与裙子始终保留着装底层。袜子、鞋靴、腰带和各类首饰可逐件替换。原生半身模板只显示适用的上装、披肩和饰品。

**取舍**　未引入 Unity 资源对象、角色种族映射和预先烘焙的遮挡索引。Form3D 的袖长、裙褶数和不同底模会改变网格拓扑。跨模板沿用固定索引容易造成破洞，因此衣橱保留身体网格。需要裁减遮挡面时，工程原有的 `wardrobe.inspect` 可对交付副本单独评估。

## CharacterStudio

[CharacterStudio 的许可文件](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/LICENSE)为 MIT。重点阅读了资产清单、冲突规则和网格处理的衔接。

- [CharacterManifestData.js 第 1184–1237 行](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/src/library/CharacterManifestData.js#L1184-L1237)把单件与颜色、纹理集合关联。遮挡层按单件、所属组、清单默认值的顺序确定。同一种款式可以复用多个颜色组合。
- [manifestRestrictions.js 第 68–113 行](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/src/library/manifestRestrictions.js#L68-L113)会核查目标 ID，并给单件之间的互斥关系补上反向记录。[characterManager.js 第 739–775 行](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/src/library/characterManager.js#L739-L775)在装入新件之前分别处理组、物品 ID 与类型造成的阻挡。
- [utils.js 第 93–110 行](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/src/library/utils.js#L93-L110)把参与遮挡的网格及距离设置交给 [cull-mesh.js 第 177–206 行](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/src/library/cull-mesh.js#L177-L206)。它从外层向内层累加碰撞候选并延后替换索引。[第 275–351 行](https://github.com/M3-org/CharacterStudio/blob/293182bf4a6087f4a4a7fd00e4fbdfb590029da7/src/library/cull-mesh.js#L275-L351)处理正反面的命中和抵消，并检查同一遮挡物是否覆盖三角形的三个角，避免把两件衣服之间的缝隙误判为被遮住。

**采用的做法**　按模板返回可用部位、款式、调节范围和配色，网页与 JSON 使用同一份清单。佩戴胸针时，先生成衣服、披肩和蝴蝶结，再向当前组合投射射线确认表面位置。原生领口已有的装饰会在选择新胸针或蝴蝶结时让位。

**取舍**　没有合并外部 VRM，也没有把运行时遮挡索引回写到工程。衣橱复用的是可重新量体的款式参数。外来任意网格还需要明确坐标、尺码、绑定和来源许可，不能当成可直接互换的衣物。

## Humanizer

[Humanizer 的许可文件](https://github.com/NitroxNova/humanizer/blob/21323ee75b520419f305ee042fcdb8d5c0a63f7c/LICENSE)为 AGPL-3.0。本次仅研究其数据关系与变形次序，独立使用 Form3D 和现有数学库实现。

- [human_config.gd 第 84–117 行](https://github.com/NitroxNova/humanizer/blob/21323ee75b520419f305ee042fcdb8d5c0a63f7c/addons/humanizer/scripts/resources/human_config.gd#L84-L117)按部位查找已穿物，先合并重复的占用记录，再移除旧件、写入新件和应用配色覆盖。
- [equipment.gd 第 17–25 行](https://github.com/NitroxNova/humanizer/blob/21323ee75b520419f305ee042fcdb8d5c0a63f7c/addons/humanizer/scripts/services/equipment.gd#L17-L25)把辅助网格的变形分发到衣物渲染点。[mhclo.gd 第 198–220 行](https://github.com/NitroxNova/humanizer/blob/21323ee75b520419f305ee042fcdb8d5c0a63f7c/addons/humanizer/scripts/resources/mhclo.gd#L198-L220)既支持单点跟随，也支持三点加权后叠加按身体尺寸缩放的偏移。
- [equipment.gd 第 38–93 行](https://github.com/NitroxNova/humanizer/blob/21323ee75b520419f305ee042fcdb8d5c0a63f7c/addons/humanizer/scripts/services/equipment.gd#L38-L93)由外到内传播隐藏标记。衣物点用关联的辅助点投票，三角形只有三个顶点都隐藏才会被剔除。[第 96–163 行](https://github.com/NitroxNova/humanizer/blob/21323ee75b520419f305ee042fcdb8d5c0a63f7c/addons/humanizer/scripts/services/equipment.gd#L96-L163)先按来源贡献合并各骨骼权重，再筛选保留的影响。

**采用的做法**　裁片的边缘按交点插值权重，裙摆和饰边用 Form3D 现有表面树查询最近三角形及重心坐标。重复骨骼先合并，再按项目的四影响骨上限归一化。头饰与耳朵跟随头骨，尾巴随髋骨，服装依照源表面的多骨权重变形。

**取舍**　没有加载 MHCLO、Godot 资源和特定人体辅助网格，也不缓存跨拓扑的顶点编号。Form3D 的静态量体、层间留量和蒙皮只解决这些环节的贴合。大幅抬腿、扭腰和长衣摆仍须用实际动作检查，不能由静态预览推断所有姿势都无穿插。

## 在此工程定位实现

- [服饰清单和参数校验](../designer_wardrobe.py)包含适用模板、独立款式范围、套装以及原生全身默认穿搭。
- [几何与权重](../designer_wardrobe_geometry.py)负责临时裁片的共享边交点、骨骼影响合并和表面定位。
- [衣服版型](../designer_wardrobe_cloth.py)与[饰品](../designer_wardrobe_items.py)按贴身层、裙摆和袖口、腰带、披肩、饰品的先后求值。
- [截面与月夜咏叹套装](../designer_wardrobe_patterns.py)定义每件衣物的 2 至 12 个截面，每个截面可调整宽度、厚度、中心与八个方向的半径。收窄时会为身体与内层保留空间。[裙摆与镶边](../designer_wardrobe_sewing.py)按下层轮廓制作前开拖尾和立体饰边，[服饰细节](../designer_wardrobe_details.py)处理独立纱袖、披肩、腰链、袜纹与鞋扣。
- [网页衣橱](../designer/wardrobe.mjs)通过同一份 `catalog` 生成选项。在裙装上拖动前、后、左、右控制点可调节裙摆。单件 JSON 只替换相应位置，衣层 JSON 追加一层，套装 JSON 替换全部衣橱配置。外部接口可从当前模板读取 `slots[].layerControls` 和 `profile`，用 `recipe.wardrobe` 传入完整配置。其中 `layers` 按同一部位由内到外排序，`enabled: false` 的衣层保留参数且不生成网格。图片、布料、装饰和骨骼的最终表现仍需在目标查看器中核对。
