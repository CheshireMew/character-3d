# Form3D 演播室

在 character-3d 根目录运行。Windows 双击 [Studio.cmd](../Studio.cmd)，打开窗口显示的本机地址。页面顶栏显示角色和版本。默认加载该角色当前启用的版本。切换后请重启，原窗口会停止新导出。交互预览可跟随当前启用版本。制作、对照或复现时先核对 `versions` 和 `status`，再传 `--character` 与 `--version` 固定版本。原夜希目录的 Start.cmd、Compose.cmd、Export.cmd 已接入同一模块，旧启动器沿用 8419 端口。

在根目录的 `local.json` 中可以设置默认角色 `studioCharacter` 和端口 `studioPort`。不设置时使用 nyxie 和 8420。默认端口被占用时自动选择空闲端口。环境变量 `FORM3D_CHARACTER` 可以临时切换角色。命令行显式指定的 `--character` 和 `--port` 优先。

## 使用已有表演

```powershell
python -B -X utf8 -m form3d studio versions
python -B -X utf8 -m form3d studio status --character nyxie
python -B -X utf8 -m form3d studio serve --character nyxie --port 8420
```

下面的命令可以在另一个终端执行。离线渲染会自行启动临时服务，无需手动打开网页。

```powershell
python -m form3d studio actions
python -m form3d studio takes
python -m form3d studio render --action hello --frames 32 --view waist --size 1440x1620
python -m form3d studio plan --id Nyxie-Voice-08
python -m form3d studio render --id Nyxie-Voice-08 --format mp4 --size 1920x1080 --name 夜希_试播
python -m form3d studio check --size 832x468
```

夜希单动作预览用动作代码和帧号，帧号从 1 开始。有声视频用表演 ID。机位可选 auto、full、waist、host、close。视频格式可选 mp4、透明 mov 或 both。JSON 结果中 `images` 是预览图，`encode.files[].path` 是成片路径。视频重名会自动编号，手动复用同一 `--tag` 会更新该预览。

`check` 默认对每个动作取一个代表帧。夜希可用 `check --continuous` 逐帧模拟并报告碰撞体之间的最大重叠。`render --action paw --frames 14,34,52 --continuous` 会从开头逐帧计算到指定位置，保留衣服运动的惯性。碰撞体检查不覆盖全部网格穿插，复杂动作仍需看实际片段。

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
