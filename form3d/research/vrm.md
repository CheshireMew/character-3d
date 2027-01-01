# VRM 1.0 导出

[导出器](../designer_vrm.py) 支持 Sick 全身模板和原生全身模板。半身头像缺少完整人形骨骼。导出时以 `rig.model` 生成的单骨架静态 GLB 为输入，复制并修正其二进制顶点和关节数据。工程内的站姿、骨架、发组和材质保持原样。带时间轴的动作存入 GLB，VRM 内保留运行时可用的表情和弹簧链。[VRM 容器、计量单位及动画约定](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/README.md#L141-L183)。

## 姿态及坐标

VRM 1.0 朝正 Z 方向，脚底位于 Y = 0，双臂伸向 X 轴两端，手掌朝下，四指平行于地面，拇指向前斜伸约 45 度。[官方方向变更说明](https://vrm.dev/en/vrm1/changed/)、[T 形姿态要求](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/tpose.md#L19-L86)。

Form3D 导出的 GLB 已将毫米换成米，并将内部的 X、Y、Z 映射成 X、Z、−Y。导出器从脚踝中心确定水平原点，取身体、袜子与鞋底网格中的最低点确定地面。再按肘、腕和指节的实际坐标求解手臂及手指旋转。原生手掌最初竖立，沿前臂末段逐步转平，以保留腕口接缝。逐级求出新关节位置后，将姿态写入网格、法线、形态键位移、节点平移和逆绑定矩阵。蒙皮权重和关节编号仍沿用导出网格。

| 模板 | 人形骨骼数 | 适配内容 |
| --- | ---: | --- |
| Sick | 53 | 躯干、肩、四肢、足趾、眼骨、双手 30 个指节 |
| 原生全身 | 47 | 躯干、四肢与双手 30 个指节，眼睛使用形态键 |

两套映射均验证父子关系。Sick 的拇指近、中、远三节，按解剖顺序对应 VRM 1.0 的掌骨、近节和远节。没有实际关节的部位不会伪造映射。[标准骨名与层级](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/humanoid.md#L34-L159)。

## 表情、视线和第一人称

形态键名称由每个网格的 `extras.targetNames` 解析。VRM 引用网格所在节点及其形态键局部序号。眨眼、单眼眨眼、五个元音、微笑、惊讶、视线方向按已有形态键映射。Sick 的左右微笑和惊讶可合为标准双侧表情，也能分别调用。混合表情保留用户定义的名称及各形态键权重。原名和标准名有时是同一动作的两个入口。[预设与自定表情](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/expressions.md#L139-L205)、[形态键绑定](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/expressions.md#L284-L296)。

Sick 采用眼骨追踪，原生全身用四向视线表情。视线原点由眼骨或虹膜中心相对头骨计算。第一人称显式隐藏脸、眼睛、头发和头皮，其他部件按标准自动处理头骨权重。[视线位置及类型](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/lookAt.md#L61-L91)、[第一人称遮挡规则](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/firstPerson.md#L28-L47)。

## 动态和材质

弹簧按实际父子顺序组合，每段写入回弹、拖拽、米制碰撞半径和重力方向、大小。最后一个关节只定义末端，拥有相同碰撞体的链共享碰撞组。工程中的球、胶囊、参考骨和发束末端均可映射。普通发组默认跟随头骨，只有启用发骨随动的组拥有独立弹簧。该格式不携带 Form3D 的布料求解器。[弹簧链、碰撞组与末关节定义](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_springBone-1.0/README.md#L331-L429)。

MToon 1.0 会忽略顶点颜色，因此使用顶点晕染、发色渐变与挑染、金属、法线或材质通道贴图的表面保留 glTF 材质。兼容的表面采用 MToon 并同时保留 glTF 底色和基础贴图。接口传入 `meta.mtoon=false` 可关闭该转换。[顶点颜色与版本](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_materials_mtoon-1.0/README.md#L139-L161)、[底色和阴影贴图](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_materials_mtoon-1.0/README.md#L261-L337)。

## 文件信息与复核

角色名称和作者数组需要由导出方填写。版本默认 `1.0`，许可链接写入规范固定地址。Sick 模板保留登记的来源链接及第三方许可声明。[VRM 模型信息字段与默认值](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/meta.md#L15-L46)。

下表为导出接口接受的可选许可字段。未传入时该项保持省略，由读取端沿用规范默认值。原模型与修改版的再分发分别设置。[字段类型与枚举](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/schema/VRMC_vrm.meta.schema.json)、[选项含义](https://github.com/vrm-c/vrm-specification/blob/94e82dd346fa6cf0337c4421728640e5252dd38e/specification/VRMC_vrm-1.0/meta.md#L129-L220)。

| `meta` 字段 | 默认值 | 其他可选值 |
| --- | --- | --- |
| `avatarPermission` | `onlyAuthor` 仅作者 | `onlySeparatelyLicensedPerson` 另行授权者，`everyone` 所有人 |
| `commercialUsage` | `personalNonProfit` 个人非营利 | `personalProfit` 个人营利，`corporation` 含企业 |
| `allowRedistribution` | `false` 禁止再分发原版 | `true` 允许再分发原版 |
| `modification` | `prohibited` 禁止修改 | `allowModification` 允许修改，`allowModificationRedistribution` 允许修改及再分发修改版 |
| `creditNotation` | `required` 需要署名 | `unnecessary` 无需署名 |

命令示例需使用实际版本号、署名及新文件路径。

```json
{"op":"designer_export","if_rev":1,"out":"角色.vrm","meta":{"name":"角色","authors":["作者署名"],"version":"1.0"}}
```

[自动测试](../../tests/test_designer_vrm.py) 使用内存工程验证鞋底接地、腕口连续、手指指向、逆绑定、表情混合、弹簧链、材质选择和输入保护。另用 [现有回放检查器](../studio/avatar_check.py) 对两套双马尾成品进行 three-vrm 加载、表情逐项位移与复位、转头和 24 帧静置检查。Sick 识别 23 个活动名称，原生全身识别 30 个名称，含标准别名。每套有 32 个弹簧关节，静置最大角度偏移约 1.75°，glTF Validator 均为零错误和零警告。该结果只覆盖当前模板、这组配置和本机运行库，未验证其他引擎的材质外观及物理表现。
