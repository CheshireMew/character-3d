# 实时贴合、多帧诊断与交付检查

要让角色适应新动作和表情组合，用 `live_fit`。下文介绍 Blender 端，GLB 和 VRM 1.0 见[独立播放与验证](PLAYBACK-FIT.md)。要复查指定镜头的穿插位置或生成采样形态键，用 `capture → create` 导入采样，完成[当前版本的独立静态审查](fitting/README.md#复审与动作放行)后用 `pose_scan → writeback`。只修一个静态姿势时可用[单帧流程](AUTHORING.md#blender-姿势回写)。GLB 的动作检查见 `character_review.clips`。

## 跨动作实时贴合

`live_fit` 直接读取已保存的 Blender 角色。`part` 是要移动的网格物体名，`against` 是承托网格物体名。每条规则在原修改器末尾增加一个几何节点修改器。每次求值都读取当前形态键、骨骼和上游修改器的结果，无需动作名、帧表、常驻 Python 或自动执行脚本。Blender 5.2.6 Windows 已验证。

```json
{
  "op": "live_fit", "source": "actor.blend", "out": "actor-live.blend",
  "follow": [
    {"part":"Brow.L","against":"Face","material":0,"gap_mm":0.15,"limit_mm":3,"smooth":2},
    {"part":"Lashes.L","against":"Face","material":0,"gap_mm":0.12,"limit_mm":2,"radius_mm":0.12,"rigid":true},
    {"part":"Sleeve.L","against":"Body","method":"normal","gap_mm":0.65,"search_mm":18,"limit_mm":14,"cushion_mm":16},
    {"part":"Trim.L","against":"Sleeve.L","method":"attach","max_bind_mm":3,"limit_mm":12}
  ]
}
```

从 `character-3d` 目录运行 `python -X utf8 -B -m form3d --file job.json`。省略 `out` 仅在内存中试装并验证开关。填写尚不存在的 `.blend` 路径后，会另存并禁用脚本重开，验证当前姿势开启和关闭时的坐标。输出中的 `moved`、`peak_mm` 和 `at_limit` 分别表示当前姿势中移动超过 0.002 mm 的点数、最大位移和达到上限的点数。重新打开输出即可切动作，在修改器里调 `Strength` 或用视口、渲染开关停用。修改规则时从添加该层之前的文件重新生成，避免叠加同一层。

| 方法 | 适用情况 | 配置要点 |
|---|---|---|
| `clearance`，默认 | 眉毛、上眼线等保留原动作的横向走势 | 沿承托物局部 `view` 的朝向补足间距，默认正面 −Y。若头部在骨架里转动而脸物体的坐标轴不动，用 `anchor` 指向随头转动的物体。`radius_mm` 在中心射线旁再投四条射线，适合眼睑开口 |
| `normal` | 沿弯曲身体避让的衣物 | 使用当前最近表面和插值外法线。`cushion_mm` 给深度接触处的衣料留出渐变空间，缓冲宽度最多取当前最大间距缺口的 2.5 倍，整件无接触时不额外抬高。检查承托面的朝向、开口和相邻层 |
| `attach` | 沿布料移动的饰边或局部附着点 | 在文件当前姿势绑定一次，保存三角面、重心坐标和局部偏移。可选 `vertices` 限制到原网格的顶点编号。`max_bind_mm` 只用于初次绑定。已绑定点会按原三角面更新，原来的独立运动可能被抵消 |

定向避让默认逐点补足间距。`rigid:true` 让整个部件按最大需求平移，适合同一物体上需要保形的睫毛。仅根部穿插、梢部已合适时，用 `patch_mm` 让距离接触点一个半径内的区域一起平移，随后平滑减弱，到两倍半径恢复原动作。半径按空间直线距离计算，也能覆盖未焊接的相邻面。两种平移均使用该物体的最大缺口，左右眼应分开设置。两者互斥，也不能与顶点组或平滑同时使用。

长度均为毫米。每件只能指定一个承托面，允许按依赖顺序串联，避免循环。`material` 限制承托面材质槽，从 0 开始。`group` 使用随动件原有的顶点组权重。`strength` 为整体强度，默认 1。`limit_mm` 限制每次相对原动作的位移。定向和法线模式用 `gap_mm` 指定目标间距，`search_mm` 限制查找范围，默认取位移上限加目标间距。`smooth` 控制沿网格扩散修正的范围，默认 0。

附着要求随动网格独立、上游保留源点顺序，并在整个动作中保持目标拓扑。点数、面角数或受影响三角形的面角索引不符时，相关附着停用。换动作无需重绑，重拓扑或改变绑定区域后应重建。间距模式不会模拟布料惯性、自碰撞或连续碰撞。超出搜索范围、位移受限、权重不足或曲面过粗时可能仍有穿插。几何节点在 Blender 内生效，导出 GLB / VRM 时不能直接带走这一套求解逻辑。

### 用夜希复测

[夜希示例](examples/nyxie-live-fit.json)默认只读 Fusion01-Lite，在本机 `artifacts/midnight-cat` 下读取角色。运行 `python -X utf8 -B -m form3d.test_nyxie_live` 可在同一次安装后切换 `ef01`、`hello`、`laugh` 和 `think`，再复制 `compare` 修改左上臂并混合表情。测试在内存里调用夜希自己的动作脚本。`pairs` 是部件和承托面相交的三角形对数，`behind` 是顶点、边中点、三角形中心中穿入超过 0.002 mm 的点数，每项依次给出开启前后的结果。测试姿势只用于验证。

Fusion10-Lite 已有眉睫和袖子的专用修改器。用 `python -X utf8 -B -m form3d.test_nyxie_live form3d/examples/nyxie-live-fit-fusion10.json` 检查叠加在原修改器之后的局部修正。真实动作测试不另存母版。要生成可复用的工作文件，可在对应示例中加上 `out`，再通过 `python -X utf8 -B -m form3d --file job.json` 运行。

通用小场景可复用 `blender_fixture.py` 的 `rig.blend`，运行 `python -X utf8 -B -m form3d.test_live_fit rig.blend new.blend`。该测试在重开后新建动作和形态键，再改变缩放与旋转，检查强度、关闭还原和目标拓扑变动时的停用行为。

## 一次采样多个姿势

下面的部件名和坐标使用小型测试场景。将例子换成实际工程的对象、锚点和采样帧，用 `python -X utf8 -B -m form3d --db sleeve.f3d --file job.json` 运行。路径相对当前工作目录。输出使用新文件名。

```json
[
  {"op":"capture","source":"rig.blend","out":"poses.npz","frame":1,"frames":[1,6,12],"uv":true,
   "parts":{"Trim":{"object":"Trim"},"Cuff":{"object":"Cuff"},"Support":{"object":"Support","locked":true}}},
  {"op":"create","sources":[{"kind":"snapshot","path":"poses.npz"}]}
]
```

在同一工程提交覆盖全部部件的正、侧、背静态图。独立复审通过后再运行以下请求。

```json
[
  {"op":"pose_scan","rev":0,"follow":[
    {"part":"Trim","against":"Support","method":"clearance","gap_mm":96,"limit_mm":5},
    {"part":"Cuff","against":"Support","method":"attach","max_bind_mm":200,"limit_mm":10}
  ]}
]
```

`frame` 为参考姿势，缺省取 `frames` 最早一帧。采样自动加入参考帧、去重并按时间排序，在同一后台会话逐个求值。先选择接触前、首次接触、极限姿势和回落等有判断价值的位置。出现突变时加密相邻帧。物理模拟要先保证源动作能从磁盘复现，跳帧采样无法代替预滚。

部件共享同一参考拓扑和源点索引。若顶点数、面角连接顺序、材质槽、镜像方向或所选点索引改变，采样会停止。每一帧只另存求值后的顶点位置。`uv:true` 同时保留参考帧的渲染 UV，接缝仍按面角存储，不拆开编辑网格。`create` 将采样坐标压缩存进 .f3d，后续检查无需再次启动 Blender 或依赖快照路径。写回仍需要原始 .blend。

## 选用合适的规则

- `clearance` 用于眉毛陷入脸面、袖口局部穿插等只需要补足间距的情况。按 `view` 指定的观察方向，从顶点、边中点和面中心向承托面投射。默认正面。求解沿观察方向的最小外移量并复测，保留原动作的横向走势。`gap_mm` 是沿观察方向的要求，不能当作全方向防撞。投射不到表面时先限制部件范围或换机位。该方法从未经其他变形编辑的随动件出发。
- `attach` 用于贴在衣料上的装饰、沿眼睑的局部附着点。参考帧只查一次最近三角形，记录重心坐标和局部偏移。后续随原三角形移动和旋转，不会因为左右褶层靠近而临时换面。`max_bind_mm` 限制参考帧的最远附着距离。可用 `vertices` 指定随动件的局部顶点编号，未选点继续沿用原动作。先贴好参考姿态再选对应区，尤其要排除过近的另一层。在选定顶点上，结果以承托面为准，原有独立动作可能被抵消。
- `limit_mm` 限制每个采样帧的最大修正。`pose_scan` 允许查看超限的解并标出 `over_limit`。`writeback` 遇到超限、翻面、锁定、映射不明或母版不符会停止。每件只能指定一个独立承托面。承托面要与导入版一致。需要额外改动时先更新母版，再重采样。

`first` 指首个需要修正的采样帧，`worst` 按最大顶点位移选取。有问题的点在 `frames[].vertex` 和 `point_mm`，间距模式同时返回修正前后的 `behind`、最小距离和最差位置。没有修正需求时不写空版本。

## 同机位检查压眉

用 [README 中的 ef01 载入方法](README.md#重现夜希的压眉样本)切到示例动作，在快照配置中选 `face`、`brow.L`、`brow.R`，用脸作为 `anchor`。指定参考帧 226 和采样帧 212、219、226、233、240。将快照导入新工程后可执行下例。

```json
{"op":"pose_scan","frame":226,
 "follow":[
    {"part":"brow.L","against":"face","gap_mm":0.15,"limit_mm":2},
    {"part":"brow.R","against":"face","gap_mm":0.15,"limit_mm":2}],
 "camera":{"view":"front","size":[1280,480],"center_mm":[0,-112,1515],"width_mm":199},
 "out":"brows-226.png","pixel":[824,149]}
```

左边为采样原貌，右边为试算结果。`pixel` 使用单个画面的左上角像素坐标。`preview.probe.before` 和 `after` 分别提供前后命中顺序、三角面和源顶点。只显示规则中的部件。无需出图时省略 `out`，不查询像素时省略 `pixel`，两者都不需要时也省掉 `camera` 和 `frame`。

在本机旧 Fusion01 Lite 样本中，226 帧两侧眉毛共 1,692 个采样点被脸遮住。五帧中左眉所需位移最大在 233 帧，右眉在 226 帧。试算后这五帧的遮挡数均为零。已有随动修正的 Brow01 Lite 版本在同样的五帧无需外推。两份结果都是几何对照，未向夜希母版写入任何键。临时切换但没有保存到源工程的动作，在回写时可能与重开的姿势不同。

## 把修正叠加到原动作上

```json
{"op":"writeback","rev":0,"out":"rig-follow.blend","key":"Cuff.Follow","follow":[
  {"part":"Trim","against":"Support","method":"clearance","gap_mm":96,"limit_mm":5},
  {"part":"Cuff","against":"Support","method":"attach","max_bind_mm":200,"limit_mm":10}
]}
```

沿用试算的 `rev` 和 `follow`。通过源文件、顶点和姿势核对后，静态网格直接还原局部位移，线性蒙皮逐帧反求骨骼混合之前的增量。修正单独放在相对形态键上，每个对象的自定义属性 `Cuff.Follow` 控制总强度。保存时为 1，改成 0 可关闭。原动作和已有形态键保留。未改的采样帧充当零值锚点。相邻样本间线性插值，采样区间外的整数帧不应用修正。

回写在内存里检查后另存，重开后逐帧开关修正，比较所选顶点与承托面。`verified` 只覆盖列出的采样帧。检查动作中间的接触和回落，必要时增加采样。更换动作、时间轴或骨架后重新求解。多帧修正不会自动响应任意新的表情组合。全物体形态键的存储量随顶点数和有效修正帧数增加，长片优先按有问题的动作段处理。

## 循环、根运动和支撑点

沿用工程已有的静态审查要求。在 `character_review` 里按需传入 `timing`。这里的时间单位为秒，节点名为实际 glTF 名称。`times` 控制网格、接缝和相交检查，`timing` 单独采样节点，不会为每帧重新生成整套网格。

```json
{"op":"character_review","clips":[
  {"name":"walk","times":[0,0.25,0.5,0.75,1],
   "timing":{"loop":"travel","root":"Root","fps":30,
             "tolerance_mm":0.5,"tolerance_deg":0.5,"tolerance_value":0.01,
             "supports":[{"bone":"Foot.L","start":0.08,"end":0.32,"offset_mm":[0,0,-40]}]}}
]}
```

`stationary` 要求原地衔接，`travel` 只允许指定根节点的平移量不闭合。接缝还比较首尾两侧一步的增量，能发现姿势相同但速度不同的停顿。旋转按四元数相对角度计算。`root.delta_mm` 是起止位移，`distance_mm` 是采样路径长度。支撑点使用关节局部坐标的 `offset_mm`，默认跟踪节点原点。采样包括指定频率、原轨道键和支撑时段端点。只量脚跟着地的时间，脚尖支撑另列一段。漂移和循环超限会进入总报告的 `failures`。此处不包含演播室实时物理。

### 检查折脚和悬空

即使脚没有水平滑动，也可能一直悬空。给 `supports` 里的接触点指定世界高度 `height_mm`，例如地面为 0，桌面为 720。对准实际鞋底或指腹，用 `offset_mm` 补偿骨骼原点。高度误差与漂移共用该接触点的 `tolerance_mm`。结果里的 `gap_mm` 是最大悬空距离，`below_mm` 是最大下陷深度，两者都按毫米记录。

以下是一个可置于 `timing` 内的例子。节点名、脚底偏移、局部转轴和角度范围都要按待检查的角色设置。

```json
{
  "fps": 24,
  "supports": [
    {"bone":"Foot.L","offset_mm":[0,0,-65],"height_mm":0,"tolerance_mm":2,"start":0.4,"end":0.9}
  ],
  "bends": [
    {"chain":["UpperLeg.L","LowerLeg.L","Foot.L"],"limits_deg":[0,145]},
    {"chain":["LowerLeg.L","Foot.L","Toe.L"],"axis":[-1,0,0],"limits_deg":[65,120],"start":0.4,"end":0.9}
  ]
}
```

`chain` 顺次给出三个节点，测量从第一点到第二点、第二点到第三点的两个方向之间的夹角。直膝接近 0°，小腿与脚面垂直时接近 90°。省略 `axis` 时只看角度大小。给出中间节点局部坐标系的转轴时，先投影到垂直于轴的平面，再按右手定则区分正负。轴和偏移均使用 Form3D 的 XYZ 顺序。可先在中立姿势核对符号。节点重合或投影退化会报错。

每条规则可以单独指定 `start`、`end`，关节规则默认覆盖整个动作。报告列出角度极值和发生时刻。超限时 `failures` 分别记录 `bend`、`height` 和 `slip`。这些测量使用文件里的动画轨道。夜希在演播室里还会混合动作并实时修正衣物和关节，可再用[演播室动作检查](studio/README.md#检查连续动作)核对实际表演。

## 多件共用贴图

```json
{"op":"character_review","atlases":{"gloves":{
 "parts":["Glove.L","Glove.R"],"pixels":[2048,1024],"padding":6,
 "tiles":[1001,1002],"reuse":[["Glove.L#1","Glove.R#1"]]}}}
```

每组对应同一套实际纹理。按真实宽高测每米像素、局部拉伸、岛间距离和图块边缘留白，报告跨块、退化、越界与正面积重叠。`examples` 返回部件、岛号和面号。`reuse` 只声明确认要共用的部件或精确岛对。同岛折叠仍会报告。复用数包括许可的重叠和间距不足的三角形对。图块占用使用 256×256 采样估计。分组内的部件不重复做默认单图检查，其他部件仍沿用原来的 `uv` 设置。共图检查复用仓库内的 [UV 测量模块](../scripts/uv_atlas.py)，无需启动 Blender。

## 检查 VRM 成品

```json
{"op":"vrm_check","path":"live-lod1.vrm","baseline":"live.vrm",
 "require":["blink","happy","aa"],"settle":24,"max_drift_deg":8}
```

检查已导出的、自包含的 VRM 1.0 文件，无需 .f3d 数据库。只查一份时省略 `baseline`。使用本机 `local.json`、Node 和已有 [three-vrm 回放脚本](../scripts/avatar.mjs)。可用 `modules` 指定依赖工程目录，`poses` 指向[归一化骨骼动作 JSON](../references/exchange.md#从冷启动到动作)。静置步数 `settle` 按每秒 60 步计算。`require` 只填必须引起网格位移的表情，不把纯材质变化误判为几何动作。

`ok` 说明检查执行完毕。`passed` 表示基础格式、运行库加载、指定动作和比较项通过。遇到格式警告时 `state` 为 `review`，查 `report.warningCodes`。出现确定失效时为 `fail`。基准本身未通过时先检查基准。比较项包括缺失的人形骨、丢失的表情、原本会动但现在没有位移的表情、弹簧关节减少量。三角形数、文件字节数、静置最大角位移分别报告差值。减少绘制面数并不保证文件更小。回放无法证明角色在指定直播软件中的最终观感，这里的 `vrm_check` 只检查已有文件。[Designer](DESIGNER.md) 的 Sick 和原生全身模板支持导出 VRM 1.0，原生头部模板可导出 GLB。夜希支持的播放版使用 [studio vrm](studio/README.md#夜希的头发物理与-vrm-导出)。普通工程用 `rig_export` 输出 GLB。
