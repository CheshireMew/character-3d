# Form3D 选用哪些现成能力

2026-12-27 · [运行入口](README.md) · [研发计划](PLAN.md)

核对了上一轮提到的八个主项目、Hullyeah、三项底层库，以及 Blender 和 Three.js 的相关实现。下文链接固定到读取时的提交，定位到决定选型的函数或文件。检查范围是和建模、修改、反馈、形变、互操作直接有关的源码，没有对每个仓库做全量审计。源码快照和已安装发布包分开记录。仅标为“已调用”的路径做过 Windows 实测。

## 决策速查

### Anime Pilot

来源为用户提供的 [Anime Pilot](https://github.com/andrewtdiz/anime-pilot) mainline 源码，Copyright (c) 2026 Andrew DiZenzo，保留[原 MIT 许可](../LICENSE-anime-pilot.txt)。下表中同名模块可从 [scripts/anime](../scripts/anime/) 查阅。原 Skill 的测量与迭代方法整理在[角色制作说明](../references/anime-pilot.md)，命令、适配限制和样例见[参数说明](PILOT.md)。

| 上游文件 | 本地复用与改动 |
|---|---|
| models/ 下的 head、hair、figure、torso、hands、fingers、harness、trousers、legs、boots、belt、holster、pads、coat、wrap、seams、shade | 各自对应 pattern_*.mts，保留截面、体场、描边分叉、蒙皮、衣料和接触阴影。holster 取挂具，pistol 只取 labelled 纹理函数。不生成独立武器。原模型的几何构造和分组入口见 [patterns.mts](../scripts/anime/patterns.mts) |
| models/sculpt.ts、form.ts、kit.ts、rig.ts | 共用的构网、权重和几何运算整理到 [pattern_bodymath.mts](../scripts/anime/pattern_bodymath.mts)。用 Node 执行，去掉 Clay 的帧等待。Three.js 和 Manifold 分别提供 [曲面零件](../scripts/anime/hardware.mts)和[实体布尔运算、倒角](../scripts/anime/solids.mts)，局部细分与原引擎有差异 |
| src/player/face.ts、paint/hair.ts、toon.ts 和服装绘制代码 | [face.mts](../scripts/anime/face.mts)、[paint.mts](../scripts/anime/paint.mts)、[toon.mts](../scripts/anime/toon.mts)、coat_prints.py、legs_prints.py。[portrait.py](portrait.py) 适配 ModernGL、光照、阴影和轮廓。可调的 [eye.glsl](../scripts/anime/eye.glsl) 来自上游 Skill 的 references/face.md |
| models/gaits.ts、gait.ts、bones.ts、rig.ts、poser.ts | [步态表与步态生成](../scripts/anime/pilot.mts)、pattern_bones.mts、pattern_rig.mts、[四肢和躯干求解](../scripts/anime/pattern_poser.mts)。[stride.mts](../scripts/anime/stride.mts) 将世界空间姿势转换到当前绑定姿势 |
| knees.ts、springs.ts、main.ts、tests/studio.ts | [膝部修正](../scripts/anime/knees.mts)、[分层求解器](../scripts/anime/springs.mts)、[默认组和约束](../scripts/anime/layers.mts)、[摆姿和机位](../scripts/anime/studio.mts)。新增服装接触体、GLB 动作合成、Blender NLA 驱动及[碰撞检查](review.py) |

通用角色的参数曲面、耳廓、权重、服装细节和反向位移另见 [surfaces.py](surfaces.py)、[construction.py](construction.py)、[rig.py](rig.py)、[tailoring.py](tailoring.py) 和 [blender_bind.py](blender_bind.py)。没有引入 Clay 运行时、账户、原项目参考图或预制模型。

| 项目 | 现在的决定 | 最合适的任务 | 不能据此承诺的能力 |
|---|---|---|---|
| libigl | 已调用 | 三角面空间查询、网格变形、法线 | 角色部件识别、自动审美 |
| Sculta | 已调用，可选 | 有尺寸要求的饰品、扣件、几何布尔运算 | 原有表情、权重和 UV 随实体保留 |
| Blender | 已调用，隔离在导入端 | 求值已有绑定、取指定帧的局部三维快照 | 从求值结果逆推出原始控制笼 |
| 本地 HairLab | 已调用，可选 | 把已有发型定义展开为有名字的发束 | 自动重建任意发丝网格的导向线 |
| Bob | 可独立调用，未接入 | 同源表情合成、程序化道具的另一种构建方法 | 任意 GLB 的形态键无损合并 |
| Mirage | 可单独复用算法，当前由本项目实现 | 按稳定键做三方比较、提交前预览 | 自动发现所有几何冲突 |
| Three.js | 计划用官方包 | 人工浏览、标注和回看动作 | 复现 Blender 全部材质节点 |
| OpenSubdiv | 计划用库，待做基准 | 控制笼细分、重复更新同一拓扑 | 修复错误拓扑 |
| Momentum | 候选库 | 骨架求值、蒙皮、姿势约束 | 自动转换现有 Blender 驱动器 |
| Hullyeah | 候选独立工具 | 局部修网格、减面、静态展示版本 | 重拓扑后保持每个表情索引对应 |
| BoneDry | 候选独立工具或 Rust 模块 | 动作导入、形变质量度量 | 直接替代现有角色控制系统 |
| Zender | 借鉴操作设计 | 选择、笔刷、批处理、错误恢复 | 已可完整读写 .blend |
| Mojulo | 借鉴角色算法 | 中间表情修正、发型候选筛选 | 直接迁移其专有角色构建参数 |
| Procedura | 借鉴修改协议 | 局部替换、失败原因、工作进度 | 原工作流直接在原生 Windows 运行 |
| Seiðr-Smiðja | 借鉴分工，暂不引代码 | 角色规格、校验、多视角预览 | 所有检查都实际算过 |

## 已经接通

### 1. libigl

[AABB.cpp](https://github.com/libigl/libigl/blob/6ef11ac680bb75910698443206ef8de21899f03d/include/igl/AABB.cpp#L1631) 接受成批射线，[arap.cpp](https://github.com/libigl/libigl/blob/6ef11ac680bb75910698443206ef8de21899f03d/include/igl/arap.cpp#L31) 把约束相关的预计算与 [求解](https://github.com/libigl/libigl/blob/6ef11ac680bb75910698443206ef8de21899f03d/include/igl/arap.cpp#L170) 分开。[per_vertex_normals.cpp](https://github.com/libigl/libigl/blob/6ef11ac680bb75910698443206ef8de21899f03d/include/igl/per_vertex_normals.cpp#L41) 可以根据几何重算法线。所查核心文件带 MPL-2.0 声明，仓库另有 [GPL 文件](https://github.com/libigl/libigl/blob/6ef11ac680bb75910698443206ef8de21899f03d/LICENSE.GPL)。按实际使用模块记录依赖。

本机通过 [libigl 2.6.3 的 Windows 轮子](https://pypi.org/project/libigl/2.6.3/) 调用这些函数。每个部件复用一棵空间索引树，只对局部网格做尽量保持原形的变形（ARAP）。实测该 Python 版本的入口是 `arap_precomputation` 和 `arap_solve`，`igl.ARAP` 是一个枚举值。接入处见 [geometry.py](geometry.py)、[editing.py](editing.py) 和 [view.py](view.py)。

下一步只在同一控制区域、同一静止几何和相同固定点连续试形时复用预计算。头、眼、眉的遮挡关系仍需由本项目定义。

### 2. Sculta

[selector.rs](https://github.com/wrong-nebula/sculta/blob/6b63c235f32a2a57ebeb0b914f04cd6b4e669208/crates/sculta-core/src/selector.rs#L148) 中，选面可以按法线方向、角度、位置等几何条件执行。[op_cache.rs](https://github.com/wrong-nebula/sculta/blob/6b63c235f32a2a57ebeb0b914f04cd6b4e669208/crates/sculta-core/src/op_cache.rs#L1) 的缓存考虑了操作编号变化，[WASM 入口](https://github.com/wrong-nebula/sculta/blob/6b63c235f32a2a57ebeb0b914f04cd6b4e669208/crates/sculta-wasm/src/lib.rs#L277) 支持指定单位和严格模式。[工作区声明](https://github.com/wrong-nebula/sculta/blob/6b63c235f32a2a57ebeb0b914f04cd6b4e669208/Cargo.toml#L26) 是 GPL-3.0-or-later。

已接通 [sculta-3d 0.5.1](https://www.npmjs.com/package/sculta-3d/v/0.5.1) 的 Node/WASM 导出接口。通过 [sculta.mjs](sculta.mjs) 独立启动，输入脚本和实体名，严格模式、毫米单位，标准输出只传二进制 STL。由上游完成多边形三角化，导入端按坐标精确合并 STL 顶点。用盒子核对轴向和单位，再用两个圆柱相减得到月牙。该路径有单精度限制，重合的几何缝可能被合并，仅用于实体。不能把它当作骨骼角色的中间格式。

常规硬表面工具先交给它。只有在频繁调用确实受启动开销限制时才引入常驻进程。当前没有把它的源码或可执行文件放进仓库。

### 3. Blender 与 Cycles

[相对形态键求值](https://github.com/blender/blender/blob/7ff2de0bb2c1752308c125a2c78ef6bd20d8156f/source/blender/blenkernel/intern/key.cc#L678) 从基础形状开始累加相对形态变化，输入还涉及逐顶点权重。[Cycles 会话](https://github.com/blender/blender/blob/7ff2de0bb2c1752308c125a2c78ef6bd20d8156f/intern/cycles/session/session.cpp#L585) 将场景状态更新与渲染会话管理分开。Blender [主程序](https://github.com/blender/blender/blob/7ff2de0bb2c1752308c125a2c78ef6bd20d8156f/COPYING) 与 [Cycles 具体文件](https://github.com/blender/blender/blob/7ff2de0bb2c1752308c125a2c78ef6bd20d8156f/intern/cycles/session/session.cpp#L1) 的声明有区别。当前只通过本机 Blender 5.2.6 的后台 Python 接口取数，没有拷贝这两份源码。

[快照适配器](blender_snapshot.py) 读取当前帧实际显示的网格，按材质槽筛选，并保留求值网格的顶点编号。用头部局部坐标消除转头对投影的影响。修改器可能改变顶点数量、位置或顺序，所以这些编号只在该快照内有效。正式回写应从控制参数、稳定映射或新增修正层入手，另验原绑定。

### 本地 HairLab

直接导入 [Design](../scripts/hairlab/engine.py)、[发束截面](../scripts/hairlab/geometry.py) 和 [现有约束](../scripts/hairlab/solver.py)。预览阶段无需启动 Blender。已经读到带头部数据的真实修订 `r000003.json`，共 172 束。裸配方需要眼睛标记时可传 `head_from`，禁止用默认椭球冒充实际头模。对已经绑定的发丝，先使用原来的[绑定工具](../scripts/hairlab/binding.py)，当前适配器仅处理可由配方构建的网格。

## 适合直接调用或独立复用，尚未接入

### 4. Bob

[tools/glb_shapes.py](https://github.com/Bndrwe/bob/blob/689603988d84789473f795b675bbe93106859ee0/tools/glb_shapes.py#L93) 的 `one_part` 限制输入为单个三角图元。[partners](https://github.com/Bndrwe/bob/blob/689603988d84789473f795b675bbe93106859ee0/tools/glb_shapes.py#L106) 尝试对应三角角点，[add_shapes](https://github.com/Bndrwe/bob/blob/689603988d84789473f795b675bbe93106859ee0/tools/glb_shapes.py#L223) 将位移写为形态目标。首个 GLB 提供骨架和动画。[导入器](https://github.com/Bndrwe/bob/blob/689603988d84789473f795b675bbe93106859ee0/src/read.rt#L140) 只解析选定字段。[许可](https://github.com/Bndrwe/bob/blob/689603988d84789473f795b675bbe93106859ee0/LICENSE) 为 MIT。

适合在专门的导出目录按 `python tools/glb_shapes.py base.glb result.glb blink=blink.glb` 使用。先拿同一脚本的静止和眨眼两份输出做对照，再故意换一版拓扑，后者应明确失败。对于已经包含多材质、驱动和修正形态的夜希，优先保留原始角色工程。其余通用建模能力与已经接通的 Sculta 重叠，暂不维护第二套脚本语言。

### 5. Mirage

[oplog_diff.py](https://github.com/saofund/mirage/blob/0f7daf2b330b3de81f2bb00a90104734088795c8/src/mirage/oplog_diff.py#L114) 有按顺序和按键两种合并，[merge_by_key](https://github.com/saofund/mirage/blob/0f7daf2b330b3de81f2bb00a90104734088795c8/src/mirage/oplog_diff.py#L192) 默认取 `mark`，冲突时返回冲突记录和保留己方的结果。[transaction.py](https://github.com/saofund/mirage/blob/0f7daf2b330b3de81f2bb00a90104734088795c8/src/mirage/transaction.py#L102) 先对副本预览，再决定提交。[许可](https://github.com/saofund/mirage/blob/0f7daf2b330b3de81f2bb00a90104734088795c8/LICENSE) 为 Apache-2.0。

`oplog_diff.py` 的纯 Python 部分可以单独用来比较建模指令。前提是每条记录有唯一键，否则映射会漏掉无键记录或覆盖重复键。它不能自动判断“改脸”和“让眉毛贴脸”之间的依赖。当前 Form3D 自行记录部件读写关系，冲突时不生成合并版。将来若需要逐字段合并，可对该模块做适配，保留上游声明。

### 6. Three.js

[SkinnedMesh.getVertexPosition](https://github.com/mrdoob/three.js/blob/9f75186752b0f456519e854f49f326e368bfa956/src/objects/SkinnedMesh.js#L215) 先取得形态变化后的顶点，再执行 [骨骼变换](https://github.com/mrdoob/three.js/blob/9f75186752b0f456519e854f49f326e368bfa956/src/objects/SkinnedMesh.js#L333)。[GLTFLoader](https://github.com/mrdoob/three.js/blob/9f75186752b0f456519e854f49f326e368bfa956/examples/jsm/loaders/GLTFLoader.js) 适合直接加载面向浏览器的预览资产。[许可](https://github.com/mrdoob/three.js/blob/9f75186752b0f456519e854f49f326e368bfa956/LICENSE) 为 MIT。

推荐只给人看的检查器使用。传输 GLB 时附带部件 ID、画面版本、视角和导出顶点映射。检查带 UV 缝、左右眼独立表情的样本，确认浏览器点中的图元能反查到正确控制面。与引擎现有无窗口预览分离。

### 7. OpenSubdiv

[StencilTableFactory](https://github.com/PixarAnimationStudios/OpenSubdiv/blob/86b1a462e50e25017c6e5b23fada23d42d644d62/opensubdiv/far/stencilTableFactory.cpp#L63) 按不同插值方式生成控制顶点到细分结果的权重表，能区分几何、变化属性与面角属性。[所查版本的许可](https://github.com/PixarAnimationStudios/OpenSubdiv/blob/86b1a462e50e25017c6e5b23fada23d42d644d62/LICENSE.txt) 为 Tomorrow Open Source Technology License 1.0。

准备在细分层接入官方库。拓扑、折痕、细分级别和面角数据规则相同时复用权重表，控制点改动后更新表面。首先测试眼睑和发束接缝，分别检查几何连续和 UV 断开。若仍由 Blender 管理细分，就先用它给出参考结果，避免两端重复细分。

### 8. Meta Momentum

[blend_shape_skinning.cpp](https://github.com/facebookresearch/momentum/blob/e185ae170ad6ae03296c414fe9414b957bbb18ec/momentum/character/blend_shape_skinning.cpp#L100) 明确先生成带形态变化的静止点，再应用蒙皮，最后重算法线。[skin_weights.cpp](https://github.com/facebookresearch/momentum/blob/e185ae170ad6ae03296c414fe9414b957bbb18ec/momentum/character/skin_weights.cpp#L33) 对每个顶点的关节影响做排序。[许可](https://github.com/facebookresearch/momentum/blob/e185ae170ad6ae03296c414fe9414b957bbb18ec/LICENSE) 为 MIT。

建议先接 [PyMomentum 的角色求值接口](https://facebookresearch.github.io/momentum/pymomentum/user_guide/core_concepts/)，单独验证一条手臂和一个眼睑。对照同帧关节矩阵、权重、顶点和法线，不能把 FBX/GLB 能打开当作驱动器等价。Momentum 库与人体模型资产分别处理。当前无须安装整套训练或张量框架。

### 9. Hullyeah

[local.rs](https://github.com/wrong-nebula/hullyeah/blob/8f1f97c746dcc5f4b2a5a5c859e2705a7d86d4ec/crates/hullyeah-core/src/local.rs#L139) 做局部修复，区分禁止修改区、过渡带和可编辑内部。[UV 接缝识别](https://github.com/wrong-nebula/hullyeah/blob/8f1f97c746dcc5f4b2a5a5c859e2705a7d86d4ec/crates/hullyeah-core/src/local.rs#L953) 和 [网格数据结构](https://github.com/wrong-nebula/hullyeah/blob/8f1f97c746dcc5f4b2a5a5c859e2705a7d86d4ec/crates/hullyeah-core/src/mesh.rs#L509) 值得重点看。[许可](https://github.com/wrong-nebula/hullyeah/blob/8f1f97c746dcc5f4b2a5a5c859e2705a7d86d4ec/LICENSE) 为 MIT 或 Apache-2.0 二选一。

可先用独立工具处理静态道具或派生的预览网格。定位到的网格结构保留了角点 UV、颜色、材质及部件标记，不能据此推断会保留形态键和全部权重。对会改变面数的操作，接入的前提是能返回原始表面映射并报告不可迁移的数据。

### 10. BoneDry

[skin_metrics.rs](https://github.com/wrong-nebula/bonedry/blob/d9e347466d24891163e0ead9c23fe6a5d262b4a3/crates/bonedry-bind/src/skin_metrics.rs#L332) 对比动作前后的局部拉伸、面积和各向异性，[motion_preservation_from_frames](https://github.com/wrong-nebula/bonedry/blob/d9e347466d24891163e0ead9c23fe6a5d262b4a3/crates/bonedry-bind/src/skin_metrics.rs#L509) 针对动作是否被削弱。[glb_import.rs](https://github.com/wrong-nebula/bonedry/blob/d9e347466d24891163e0ead9c23fe6a5d262b4a3/crates/bonedry-export/src/glb_import.rs#L582) 的动画入口返回骨架和动作。[Cargo.toml](https://github.com/wrong-nebula/bonedry/blob/d9e347466d24891163e0ead9c23fe6a5d262b4a3/Cargo.toml#L25) 声明 MIT 或 Apache-2.0，前一轮只列 MIT 不完整。

优先评估 `bonedry-bind` 的指标函数。输入可先使用已有模型的同拓扑姿势序列，比较袖口、肩部和肘部。外部骨架、动画导入另行评估。只优化平滑度可能削弱动作，必须同时比较动作幅度。

## 借鉴做法，暂时不引入运行时

### 11. Zender

[server.zig](https://github.com/ankitc1010/zender/blob/b7accc1c462e1781f5b5ff38ce7a717fb499a759/src/cmd/server.zig#L391) 对写入请求检查版本，在工具执行结束后统一提交。[selector.zig](https://github.com/ankitc1010/zender/blob/b7accc1c462e1781f5b5ff38ce7a717fb499a759/src/cmd/selector.zig#L1) 组合空间、法线和属性条件。[sculpt.zig](https://github.com/ankitc1010/zender/blob/b7accc1c462e1781f5b5ff38ce7a717fb499a759/src/geom/ops/sculpt.zig#L60) 将一条笔迹拆成多个有间距和衰减的局部作用点。[Apache-2.0](https://github.com/ankitc1010/zender/blob/b7accc1c462e1781f5b5ff38ce7a717fb499a759/LICENSE)，另见 [NOTICE](https://github.com/ankitc1010/zender/blob/b7accc1c462e1781f5b5ff38ce7a717fb499a759/NOTICE)。

采用版本前置条件、结构化错误和单次修改整体生效的模式。局部笔刷按网格连通路径传播，避免碰到空间接近但互不相连的睫毛。后续支持连续笔迹与镜像。同一套接口在当前引擎中容易自行表达，没有必要同时维护第二套场景对象。

### 12. Mojulo

[anime-face-rig.js](https://github.com/zombico/mojulo/blob/33bfcca60649096c29784ab57d3e294a92470556/control/lib/graph/polygonizer/anime-face-rig.js#L43) 对双眼与单眼眨眼、中间闭合状态分别设形态修正，[hair-solve.js](https://github.com/zombico/mojulo/blob/33bfcca60649096c29784ab57d3e294a92470556/control/lib/graph/epidermis/hair-solve.js#L49) 先排除覆盖和轮廓不达标的参数组合，再给可行候选排序。[Apache-2.0](https://github.com/zombico/mojulo/blob/33bfcca60649096c29784ab57d3e294a92470556/LICENSE)，另有 [NOTICE](https://github.com/zombico/mojulo/blob/33bfcca60649096c29784ab57d3e294a92470556/NOTICE)。

沿用“中间帧也参与设计”的思路。眨眼修正点由夜希本身的闭合误差决定。发束候选要检查眼部遮挡、头皮间隙和主轮廓，留下风格明显不同的可行版本。其生成代码依赖内部角色布局、命名和构建函数，抽出一个文件不能直接驱动外部角色。

### 13. Procedura

[applyPatch](https://github.com/SpatiaOS/Procedura/blob/2bbbbccb891a4c53a96de24750b7b366eebee574/src/pipeline/refine-patch.ts#L117) 先验证修改引用的模块和新增名称，[返回问题或受影响模块](https://github.com/SpatiaOS/Procedura/blob/2bbbbccb891a4c53a96de24750b7b366eebee574/src/pipeline/refine-patch.ts#L195)。[workflow.py](https://github.com/SpatiaOS/Procedura/blob/2bbbbccb891a4c53a96de24750b7b366eebee574/mcp/workflow.py#L187) 使用 `fcntl.flock` 防止重复写入。[许可](https://github.com/SpatiaOS/Procedura/blob/2bbbbccb891a4c53a96de24750b7b366eebee574/LICENSE) 为 MIT。

借鉴局部修改前集中检查、修改后只返回相关信息。原生 Windows 不直接采用其依赖 Unix 文件锁的工作流。当前引擎用 SQLite 写事务和版本号协调，外部 Agent 继续使用已有对话环境。仅在需要输出 OpenSCAD 代码时考虑复用其 TypeScript 模块。

### 14. Seiðr-Smiðja

[forge/runner.py](https://github.com/hrabanazviking/Seidr-Smidja/blob/d491eb81657eafbd1d77f71a1e68a90edeea7a55/src/seidr_smidja/forge/runner.py#L60) 管模型构建，[oracle_eye/eye.py](https://github.com/hrabanazviking/Seidr-Smidja/blob/d491eb81657eafbd1d77f71a1e68a90edeea7a55/src/seidr_smidja/oracle_eye/eye.py#L84) 管视角和渲染，[gate/gate.py](https://github.com/hrabanazviking/Seidr-Smidja/blob/d491eb81657eafbd1d77f71a1e68a90edeea7a55/src/seidr_smidja/gate/gate.py#L144) 中有面数不能计算时给警告的路径。根 [LICENSE](https://github.com/hrabanazviking/Seidr-Smidja/blob/d491eb81657eafbd1d77f71a1e68a90edeea7a55/LICENSE) 写 Apache-2.0，[pyproject.toml](https://github.com/hrabanazviking/Seidr-Smidja/blob/d491eb81657eafbd1d77f71a1e68a90edeea7a55/pyproject.toml#L11) 写 MIT。当前仅参考流程。

预览和校验分开。未执行、通过、失败三者分列，必要检查缺失时返回原因。这套项目围绕 VRoid/VRM 资产，暂时不把它当成通用角色导入层。

## 复用的边界

本次实际增加的外部依赖为 Python 的 libigl 2.6.3、可选的 Node 包 sculta-3d 0.5.1。NumPy、SciPy、ModernGL、Pillow、Blender 和 HairLab 用本机已有环境。未复制上游工具源码，也未分发依赖或模型。项目所在仓库当前使用 [MPL-2.0](../LICENSE)。未来如果要复制文件、链接库或发布附带依赖的版本，应按实际选择的版本、文件声明、NOTICE 和分发方式重新核对。本文记录源码事实与工程决策，不替代发布时的许可审核。
