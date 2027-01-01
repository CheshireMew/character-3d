# 正面脸型与眼神

`face_review` 只读。可量一张或多张原图，对照工程的指定修订，也能用已有渲染。只有填写 `out` 才保存新 PNG。想试改时用 `propose` 另存候选。空请求会继续建模，查版本用 `history` 或 `build_status`。

在 character-3d 根目录运行[内存示例](examples/face-detail.json)。它按顺序试改下颌、眼尾和瞳孔、睫毛与虹膜、最后一笔反光。各步不会启用候选。示例用独立的参数头，读数只适用于它。

~~~powershell
python -X utf8 -B -m form3d --file form3d/examples/face-detail.json
~~~

## 固定一个起点

下面是已有四次候选的工程。最后一笔反光从第 3 版另存为第 4 版，看累计变化仍与第 0 版比。换项目时从工作记录查实际起点。把文件名、机位和锚点换成本次实物。

~~~json
{
  "op":"face_review", "head":"sample", "base":0, "rev":4, "show":"series",
  "initial":{"label":"动工前"}, "model":{"label":"下颌与眼神"},
  "camera":{"size":[1120,1120],"center_mm":[0,0,0],"width_mm":300},
  "rows":{"cheek":110,"jaw":155},
  "references":[
    {"kind":"original","image":"art.png","anchors":[[186,227],[258,223]]},
    {"kind":"redraw","image":"detail.png","anchors":[[506,842],[765,827]]}
  ],
  "out":{"eyes":"eyes-04.png","head":"head-04.png","marks":"marks-04.png"}
}
~~~

- `rev` 是要看的修订，省略时读已启用版。看候选要写明 `rev`。结果里 `active_rev` 是已启用版，`model.parent` 是直接上版，`base` 是对照起点。`since_base` 给累计改动，`last_step` 只给这一步动过的部件与通道。
- 有起点的工程返回下次可直接提交的 `repeat`。改其中的 `rev`，补新版本标签和输出路径。它保留起点、机位、定标点、参考、表情和指定裁框。上一版候选的手工测点须按新画面更新。换工程或比较范围后重新核对。
- `series` 排原画、起点、当前候选，`changes` 只排两版模型，`current` 只排指定参考与当前版。临时只看当前版就切换 `show`，保留起点。多张参考各占一行。
- `out.eyes` 与 `out.head` 给双眼和整头无标线图。`out.marks` 在双眼图标出青色眼角连线、紫色水平线、红色开口高度、蓝色虹膜中点和黄色瞳心。只给需要的路径，父目录须存在，不覆盖旧文件。
- `boxes.eyes` 与 `boxes.head` 按左、上、右、下填写。原点是定标点中点，单位是换算后的像素。如 `{"eyes":[-265,-92,265,78],"head":[-610,-810,610,340]}`。两版模型共用起点的机位和变换。耳尖或呆毛被切掉时扩大相机画幅和整头裁框。

## 原图、重绘与导入的模型

只看对齐图，可仅给图源和锚点。比较具体读数时，在原尺寸图上取点。原点在左上，向右、向下为正。画面左眼填 `left`，通常对应角色自己的右眼。看不清的项目省略。

下面的请求只读手册数据和示例测点。另存为 UTF-8 JSON，用 `python -X utf8 -B -m form3d --file 路径` 运行。

~~~json
{
  "op":"face_review","span":224,"show":"current",
  "references":[
    {"kind":"original","index":"examples/nyxie/nyxie-ai-modeling-guide.index.json","id":"face.art430"},
    {"kind":"redraw","index":"examples/nyxie/nyxie-ai-modeling-guide.index.json","id":"face.artHD"}
  ],
  "model":{
    "label":"示例取点","size":[1120,1232],"anchors":[[448,717],[672,717]],
    "eyes":{
      "left":{"inner":[501,725],"outer":[376,703],"upper":[448,694],"lower":[448,752],
              "pupil":[448,717],"pupil_size":[16,22],"iris":[[407,717],[485,717]]},
      "right":{"inner":[619,725],"outer":[744,703],"upper":[672,694],"lower":[672,752],
               "pupil":[672,717],"pupil_size":[16,22],"iris":[[635,717],[713,717]]}
    },
    "points":{"chin":[560,932]},"widths":{"jaw":[[465,882],[656,882]]}
  }
}
~~~

手册中有校正点和双眼测点时按 `index` 与生效图号读取。便携索引只标识图源，出图时还需给对应原文件 `image`，尺寸须一致。没有手册时直接在各参考项填写与 `model` 相同的取点字段。

已有 Blender 渲染在 `model.image` 填当前文件，`initial.image` 填起点。分别写不同的实际版名 `label`，先核实机位、姿势、光照与画框相同，工具会检查尺寸。只给 `initial` 标定，`model` 共用它的变换。只读数据可用 `size` 代替文件。导入的单片脸或贴图眼睛需要在实际机位上标注 `model.eyes`。工程修订与外部渲染分开使用。

## 读数的含义

1. `anchor` 默认 `pupils`。各参考和起点分别把双瞳连线旋平，等比缩至 `span`，默认 224。不能用定标后的瞳距证明眼距相同。量眼距或注视方向时选 `fixed`，在各来源的 `anchors` 从左到右填同一对没动的水平标志。模型起点可以用顶层 `anchors`。这一步不能消除偏航、俯仰或透视差。
2. `inner` 取上睑鼻侧收口，`outer` 取眼白外尖，避开笔锋。`tilt_deg` 为外眼角上扬角，`one_px_deg` 是读偏一像素高差对应的大致角度。小原图放大后精度不变。
3. `upper` 和 `lower` 沿旋正后过瞳心的竖线取上睫下缘、下睑内缘，填写它们在原图的坐标。`pupil_size` 是旋正后、缩放前的黑瞳宽高，`iris` 是经过瞳心的虹膜横向两端。`from_inner_pct` 从内角向外，`from_top_pct` 从上缘向下，`inward_pct` 从虹膜中点向鼻侧为正，分母是虹膜宽。
4. `widths` 比同名、同高的可见跨度，高度错开时列入 `different_heights`。`points` 记鼻、口、下巴的位置。参数头的 `rows` 指定定标线下方高度。`sections` 各行的 `bare` 是单独头面的投影宽，`visible` 是整图可见脸面左右端跨度，`covered_between` 记录跨度中未显出脸面的长度。三维实际截面用 `sections` 命令另量。
5. 原生网格眼测量时只移开独立高光，出图时恢复。遮挡或裁切看 `unavailable`，缺定标就补固定锚点。`aligned` 仅表示对齐，`partial` 有缺测，`measured` 表示有读数。三者都不能代替看图。
6. `vs_references` 逐张给当前减参考，`vs_initial` 给当前减起点。长度按统一标尺，百分比的差为百分点。正面几何位移除以 `normalized_px_per_mm` 可换算毫米。阴影和遮挡不能据此直接改网格。

## 单独试改

`propose.base` 选择工作底稿。`editable` 只列允许变化的对象，`protect` 另列明确保护项。下颌局部先查截面，再用 `section_fit` 限高度和不动的中央区。整头 `anatomy` 会随脸形重新计算贴合深度。

原生分层眼用 `eye_detail`。几何修改需给 `limit_mm`。同一参数再次指定时替换旧值，未指定的参数继承。先用 `inspect` 查真实对象名。

| 部件 | 可调字段 | 联动和边界 |
| --- | --- | --- |
| `sclera` | `outer_lift_mm` 抬高或压低眼尾 | 同侧上睫根跟随，须同时允许 `lashes`。内角、眉毛、虹膜和黑瞳固定 |
| `pupil` | `width_mm`、`height_mm`、向鼻的 `inward_pct`、向下的 `drop_mm` | 偏移按原生虹膜直径的百分比输入。结果按可见横宽另量。眼球注视目标保持原样 |
| `lashes` | `profile` 从鼻侧至眼尾给 2–33 个正的厚度倍率 | 保留睫根和眼白开口，按原画取每只眼的粗细变化 |
| `iris` | `tones` 从上往下给至少两档十六进制颜色 | 写独立顶点色，已有底图或绘制时先查材质。用 `material` 查看 |
| `glint` | `width_mm`、`height_mm`、`offset_mm`（向右、向上）、`lean_mm` 和从画面左到右的 `profile` | 逐眼调主反光的大小、落点、斜度和边缘，不挪瞳心 |

实际委托建模时可在 `build` 附 `face_review`，从 `checks.face` 看最终修订。缺测进入复核。独立查询与工作候选仍用只读命令及 `propose`，取点与输出路径不自动套给下一次建模。静帧、侧转、眨眼及播放器验收分别判断。
