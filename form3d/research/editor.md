# 角色设计器的源码取舍

下表把前期列出的项目和素材逐项对应到实现。研究开源代码、直接使用现有素材、对接文件格式是三种不同的复用方式。下文的“参考”指在 Form3D 的工程结构里重新实现相应能力。外部程序不会随工作台启动，Sick 初次读取仍使用本机已有的 Blender 导入流程。

| 项目或素材 | 在 Form3D 中的用途 | 边界与依据 |
|---|---|---|
| Sick | 直接读取本机登记的带衣装、头发和骨架的全身角色 | [原作者说明](https://booth.pm/ja/items/8664885)列有形态键、Siroino 身体来源和 CC0 适用范围。工作台只开放已映射的键，未集成 Unity 插件。|
| SiroinoSotai | Sick 自带这一身体。单独的 PC 身体仍可经 [底模库](../BASES.md)使用 | [官方素材](https://siroinoworks.booth.pm/items/8268676)。不重复计为第四个完整角色，也没有给 Nyxie 换头。|
| anime-body | 按骨骼分段调身材，同步表情终点，九项尺寸联合拟合 | [形态与量体](shape.md)，未引入第三方模型数据库 |
| CharMorph | 从基准重算，局部形态、近邻绑定和闭眼修正 | [形态](shape.md)，未依赖 Blender 插件运行时 |
| MB-Lab | 权重组合、虹膜及瞳孔局部尺寸补偿 | [形态](shape.md)，没有打包其网格或形态库 |
| MakeHuman | 双向滑杆、骨架和衣服更新顺序 | [形态](shape.md) |
| MPFB2、MakeTarget | 编辑单个形态，在原始顶点顺序下导出稀疏位移 | [形态](shape.md)，不同拓扑的 .target 不能直接互换 |
| MakeHuman-JS | 按固定顶点顺序叠加权重，保留接缝映射 | 见下文 |
| MakeHuman 2 | 选择分组、强度、中心和随机种子，保留锁定参数 | 见下文 |
| HairMesh | 原有发束建模能力，保留弧长与截面思路 | [发束](hair.md)，本次新增编辑工具在本机生成网格 |
| Anime Hair Supporter | 发束截面、收尖、滚转与扭转 | [发束](hair.md) |
| GBH Tool | 控制线与结果网格分离，分组修改宽度和层次 | [发束](hair.md)，未嵌入 Blender 节点系统 |
| GroomLab | 主发流、分层梳理、保持根部和长度 | [发束](hair.md)，不计算逐根真实毛发 |
| Hamr | 可复用的发束描述、参数校验 | [发束](hair.md)，配置沿用 Form3D 格式 |
| UMA | 服装位置、替换、套装拆分及叠加规则 | [衣橱](wardrobe.md) |
| CharacterStudio | 款式和材质绑定，处理互斥部件 | [衣橱](wardrobe.md)和 [VRM](vrm.md)，不支持随意导入其他角色的服装网格 |
| Humanizer | 衣物跟随体型重建，转移权重 | [衣橱](wardrobe.md)，未引入 Godot |
| Mazat | 角色配置、配色、按贴图区域染色 | 见下文 |
| Humanoit | 搜索控件、比较修改前的值、锁、量体与多视图检查 | 见下文 |
| MPFB MCP | 按用途划分工具、明确输入范围、返回可处理的错误 | 见下文 |

## Humanoit 的参数接口

[控件目录](https://github.com/azakhary/humanoit/blob/c4ebe8837b0713fc2cd6ee58fae908f007265278/src/automation/controls-catalog.js#L367-L402)的 listControls 按 ID、名称和分组筛选。setControls 先校验参数、读写权限、预期旧值及重复项，再执行整组操作。[自动化协议](https://github.com/azakhary/humanoit/blob/c4ebe8837b0713fc2cd6ee58fae908f007265278/src/automation/controls-protocol.js#L60-L175)还单独提供量体、多角度截图和带修改前提的形态变化。

Form3D 在 [designer_api.py](../designer_api.py) 里给出每项调节的 ID、范围、单位、实际控制部件和生成方式。形态键有正负方向的绑定名称。linked 表示可能联动的类别，精确到这一次写入的变化在预览结果 changes 中。if_rev 校验工程版本，expected 校验指定旧值。lock 固定参数，freeze 则在生成完所有层后逐个检查部件的网格、蒙皮、贴图和来源。两种锁都保存在工程修订中。其他原生建模命令仍沿用它们原来的作用范围检查。

## Mazat 的染色与搭配

[工程构造和校验](https://github.com/maravillalabs/mazat/blob/91e679805854b8dcedc979b9d135e12edffd2e92/src/catalog.js#L139-L229)将身体、服装和显示设置放在同一角色配置里。[printedFabric 与 dyeRegions](https://github.com/maravillalabs/mazat/blob/91e679805854b8dcedc979b9d135e12edffd2e92/src/dyes.js#L14-L125)按区域标识替换底色并保留阴影，区分印花与布料。

Sick 的脸把眉毛、瞳孔和皮肤放在同一张图中。Form3D 的 [区域识别](../designer_masks.py) 先检查来源、UV 岛数量和拓扑，再对虹膜、眼线、唇色、袖口等区域分别处理。自有模型本来就拆分了眼睛和口腔，直接选对应部件。[材质层](../designer_materials.py)在蒙版覆盖范围内计算亮度，保留原图透明区。换掉原装衣服时，对应的原图染色层暂时停用。自有贴图和画笔结果在工程中保留，交付文件带合成后的颜色。[造型库](../designer_looks.py)用当前底模实际渲染缩略图。

## MakeHuman-JS 的形态叠加

[Targets.applyTargets](https://github.com/makehuman-js/makehuman-js/blob/26e99dceb402e97fe75242d0383d4c26d63d76b4/src/js/human/targets.js#L269-L323)在统一顶点顺序下把目标位移按权重累加。上游将大量目标编码成紧凑的整数表。这里用户在现场画出的修形常只覆盖少量顶点，所以 [修形层](../designer_sculpt.py) 保存笔触或稀疏位移，按网格表面距离衰减，并允许关闭、反向、镜像和组合。导出单层时不混入其他层的结果。[视口](../designer/viewport.mjs)用原始点号映射处理贴图接缝。只计算三维直线距离会让隔得很近的嘴唇一起移动，因而笔刷依据连通表面测距。

## MakeHuman 2 的随机变化

[Randomizer](https://github.com/makehumancommunity/makehuman2/blob/4f00e666181d086b9e5717eb222e6388a7631920/core/randomizer.py#L106-L242)分别管理变化幅度、默认值、规则与分组，并支持有偏的随机分布。[Form3D 的变化函数](../designer_recipe.py)在当前值或中性值附近做有界三角分布采样。每个参数按种子和 ID 独立取样，所以添加一个控件不会扰动其他控件。随机变化跳过被锁定的值和全身等比缩放。受约束的组合仍可能被局部翻面检查拒绝。

## MPFB MCP 的外部控制

[表情读取工具](https://github.com/makehumancommunity/mpfb-mcp/blob/e0656e3727fef20c3204325972826d9d37427c19/src/mpfbmcp/tools/get_expression.py#L37-L83)先验证对象名与刷新标志，再调用桥接层。[连接协商](https://github.com/makehumancommunity/mpfb-mcp/blob/e0656e3727fef20c3204325972826d9d37427c19/src/mpfbmcp/bridge_connection.py#L151-L237)显式区分版本不兼容和服务不可用。

[Form3D MCP](../designer_mcp.py) 使用本地标准输入输出，按文件或工程目录连接，同一目录内的每次工具调用都指明工程名。版本握手遵循 [MCP 的 stdio 传输](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)和[工具规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)。图像预览直接返回 PNG，错误带代码和中文说明。没有增加聊天面板、模型调用或常驻的智能体服务。网页和 CLI 共用绝对值、分组配置、预览和写入流程，保存和导出时会从工程重新计算，不把网页缓存当成最终几何。

## 怎样对比 VRoid 的自由度

比较同一个操作更直观。[VRoid 的服装叠穿](https://vroid.pixiv.help/hc/en-us/articles/4405497325721-How-do-I-overlay-outfits)允许把不同模板叠起来，再逐层调整参数和纹理。在 Form3D 的两套全身模板上，现在可以给同一位置添加多层衣物，分别调整截面、裙长、后摆、褶边和配色，保存单层或整套。夜曲套装可直接检查前短后长的外裙、内衬及袖口。造型范围仍取决于已提供的版型和权重，裙摆不会自动避让所有动作，详情见[衣橱](wardrobe.md)。

[VRoid 发型编辑说明](https://vroid.pixiv.help/hc/en-us/articles/360012339194-Hair-Editor)介绍了沿网格绘制和重描发束。Form3D 中每个发组也可设置引导网格，选点、整行或整列拖动，让发束跟随曲面，或者只改网格。支持手绘、沿网格铺发、重描、镜像、梳理和整组轮廓编辑。防止刘海遮眼按正面估算，侧视和动作下的穿插仍要看模型。具体范围见[发束](hair.md)。

这两项差异只描述具体的编辑能力。现有预设的美术差异要用同角度、同光照下的模型判断，功能数量无法代替成品质量。

[打开操作指南](../DESIGNER.md)
