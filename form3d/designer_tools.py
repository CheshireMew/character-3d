"""MCP tool declarations shared by single-project and library sessions."""
from .designer_recipe import SECTIONS
from .designer_hair_axes import GROUPS
from .designer_axis_cut import CHOICES, COUNTS, RANGES
from .designer_bob import SHAPES, CONTROLS
from .hair.growth import LIMITS as LOCK_LIMITS, SEED_MAX
from .hair.bob import CONTROLS as BOB_GROW_CONTROLS, FRINGES as BOB_GROW_FRINGES, CUTS
from .modeling import STEPS
from .model_state import SECTIONS as MODEL_SECTIONS

STRING = {"type": "string"}
STRINGS = {"type": "array", "items": STRING}
FLAG = {"type": "boolean"}
INDEX = {"type": "integer", "minimum": 0}
OBJ = {"type": "object"}
PARAMS = dict(type="object", additionalProperties={"type": "number"})
PAGED = dict(offset=INDEX, limit=dict(type="integer", minimum=1, maximum=100))
EDIT = dict(
    if_rev=INDEX,
    strand=dict(type="object", description="按 id 单束调整 length 长度、width 宽度、thickness 厚度、puff 蓬松、twist 扭转、bend 弯向、curl 回弯、split 分叉。连续发面用 tips 数组指定 share、length、curl、fork。新建另传 group。"),
    values=PARAMS,
    expected=PARAMS,
    recipe=dict(
        type="object",
        properties={name: OBJ for name in SECTIONS},
        additionalProperties=False,
        description="strands.cut.style 可选 short、bob、long、twin。locks 按区设置 length、bend、curl、split、tips。strands.trace 传 image、origin、pixelsPerMm、locks 数组拟合正面墨线。frontLock 锁正面，profile、tipDepth 调纵深，underlap 调遮盖。省略 style 使用旧版参数发束。",
    ),
    variation=dict(
        type="object",
        properties=dict(
            seed={"type": "integer"},
            groups=STRINGS,
            amount=dict(type="number", minimum=0, maximum=1),
            fromDefault=FLAG,
        ),
    ),
    reset=STRINGS,
    lock=STRINGS,
    unlock=STRINGS,
    unlock_strand_groups=dict(
        **STRINGS,
        description="仅在有意修改已锁定的单独发组时列出原发组 ID。最终锁状态以 groups 中的 locked 为准。",
    ),
    freeze=STRINGS,
    release=STRINGS,
    protect=STRINGS,
    editable=STRINGS,
)


def tool(name, description, props, required=(), read=True):
    if "out" in props:
        read = False
    return dict(
        name="form3d_" + name,
        description=description,
        annotations=dict(readOnlyHint=read, destructiveHint=False, openWorldHint=False),
        inputSchema=dict(
            type="object", properties=props, required=list(required), additionalProperties=False
        ),
    )


TRIPLES = dict(type="array", items=dict(type="array", items=dict(type="number"), minItems=3, maxItems=3))
AXES_PATCH = dict(
    bob=dict(type="object", additionalProperties=False,
        description="新手短发。传 {} 用当前或默认值，只给 seed 随机生成。length 长度、volume 蓬松度、flare 下摆外展、curl 内卷、nape 后颈收短、tuft 呆毛（0 关闭）均为 0 到 1。fringe 刘海 cross 交叉、sweep 斜扫、curtain 中分。direction 左右方向。单独使用，重新给 seed 会重新抽取未指定项。用 preview_hair_panels 预览，保存时传回实际采用的 bob。",
        properties={**{k:dict(type="number", minimum=0, maximum=1) for k in CONTROLS},
            "air":dict(type="number", minimum=0, maximum=1, description="额外飘束的外展弧度，0 贴合主体，1 充分展开。"),
            "bias":dict(type="number", minimum=0, maximum=1, description="分缝和两侧发根的偏斜程度。0 居中，direction 决定方向。"),
            "weave":dict(type="number", minimum=0, maximum=1, description="后脑交叠程度。联动中央主束、两侧回弯和后颈层的覆盖顺序，direction 控制方向。"),
            "relief":dict(type="number", minimum=0, maximum=1, description="发束截面变化。提高后发根渐宽，左右边缘独立变化，中段厚脊偏向一侧，发梢收薄。"),
            "stagger":dict(type="number", minimum=0, maximum=1, description="错开脸颊和后颈发梢的高度，让分支跟随母束一段再离开。"),
            "sweepBack":dict(type="number", minimum=0, maximum=1, description="侧发向后梳。加深后脑中下段并联动收起后颈两翼。"),
            "roundHem":dict(type="number", minimum=0, maximum=1, description="下缘圆弧。向后梳时联动抬高两侧发梢、填长后颈中央。"),
            "shape":dict(type="string", enum=list(SHAPES), description="layered 层次短发、airy 轻盈外展、sleek 收拢短发。自动分配后发层次、侧发分叉和转弯位置。"),
            "fringe":dict(type="string",enum=CHOICES["fringe"]), "direction":dict(type="integer",enum=[-1,1]),
            "seed":dict(type="integer", minimum=0, maximum=2147483647)}),
    cut=dict(type="object", additionalProperties=False,
        description="按参数生成分层短发或中长发。首次替换手绘稿加 replace=true，之后只传改动项。length 从头顶到下摆，width 总宽，opening 两侧内缘间距，cheek 贴脸发梢在原点下方的距离，fall 刘海长，tuft 呆毛高度（0 或 14–82），均为头部毫米。fringe 交叉 cross、分开 curtain、斜扫 sweep。direction 取 1 或 -1。curl 内卷、weave 后发交叠、feather 分叉量、air 飘束与主体间距均为 0–1。wrap 取 0–1，越高越沿太阳穴向后包，联动刘海、贴脸发束和耳侧发面。sideCurl 取 0–1，控制 local 侧发主束发梢向脸颊方向的内收。graduation 为 0–1，控制 cascade 后发上层收短和下摆露出程度。layers 后发层数，wisps 每侧飘束数。back 取 cascade 生成交叠弧形后发，取 drape 沿头型下垂。flyaway 取 local 从同一鬓发分出可独立回卷的耳侧发梢，取 trailing 从头顶绕到后方。parting 取 shared 让两侧和后发从中分共根展开，loose 保留独立起点。保留同名发束的局部微调。",
        properties={
            **{k: dict(type=t, minimum=lo, maximum=hi, default=default)
               for t, specs in (("number", RANGES), ("integer", COUNTS))
               for k,(lo,default,hi) in specs.items()},
            **{k: dict(type="string" if isinstance(v[0],str) else "integer",enum=v,default=v[0])
               for k,v in CHOICES.items()},
        }),
    axes=dict(type="array", items=dict(
        type="object", required=["id"], additionalProperties=False,
        properties=dict(
            id=STRING, label=STRING, group=dict(type="string", enum=list(GROUPS)),
            flow=dict(type="object", description="曲面主束。沿 layout.surface 从内到外列出。用 offset、sweep、curl、drop、width、thickness、rootWidth、depth（毫米）和 belly、flare、hook（比例）。forks 按 at 升序，每项可设 id、at（下落比例）、side（-1左或1右）、share（取宽比例）、splay、stagger（缩短）、lift（毫米）、bend（1.2到4，越大越晚张开）。marks 每项用 kind=line 或 groove、start、end、across、drift、width，groove 可设 depth。按主轴 id 局部改参数，数组整项替换。"),
            showFrom=dict(type="object", description="按视角设置被遮挡的前段比例，例如 back 为 0.6 时只显示后 40%。不改变几何。"),
            section=dict(type="object", description="可选截面参数 width、thickness（毫米）、taper（0.2 至 0.85）、twist（度），保存时不生成实体。"),
            parent=dict(type="string", description="父轴 ID。空串改为主轴。分支不重复连接点。"),
            node=dict(type="integer", minimum=1, description="父轴内部控制点序号，起点为 0。与 at 二选一。"),
            at=dict(type="number", description="沿父轴弧长的位置，0 到 1 之间。"),
            mirror=dict(type="boolean", description="主轴整树沿 X=0 镜像，生成的编号以 ~ 结尾。"),
            points=dict(**TRIPLES, description="头部毫米 [右,后,上]。主轴绝对坐标，分支为相对连接点的偏移。"),
            front=dict(**TRIPLES, description="正面 [像素X,像素Y,向后深度毫米]，主轴和分支均为绝对位置。需要 frame。"),
            back=dict(**TRIPLES, description="背面 [像素X,像素Y,向后深度毫米]，需要 backFrame，自动反转水平坐标。"),
            side=dict(type="array",items=dict(type="array",items=dict(type="number"),minItems=2,maxItems=2),description="与 front 或 back 对应的右视 [像素X,像素Y]，用 sideFrame 解算深度。"),
        ))),
    frame=dict(type="object", properties=dict(origin=dict(type="array", items=dict(type="number")),
               pixelsPerMm=dict(type="number")), required=["origin","pixelsPerMm"], additionalProperties=False),
    remove=dict(**STRINGS, description="按编号移除整棵子树"),
    replace=dict(type="boolean", description="从空树开始，默认按编号局部更新"),
    restore=dict(**INDEX, description="恢复指定草稿，写入时产生新的草稿版本"),
)

AXES_PATCH["backFrame"] = AXES_PATCH["frame"]
AXES_PATCH["sideFrame"] = AXES_PATCH["frame"]
AXES_PATCH["axes"]["items"]["properties"]["flow"]["description"] += (
    " arc.view 选 front、back 或 side，侧视坐标为 [向后,向上]，arc.side=1 朝画面右侧展开，-1 朝左，root、widest、tip 分别是发根、最宽处、发梢的 [右,上] 毫米。arc.arch 取 0–1 调发根的包头程度。侧发可在 forks 里设 arc:{widest,tip,kick}，共享上段，分叉后各自回卷。entry 起笔下倾量为 0–0.42，kick 末梢回勾，swing 向外飘出的程度，reach 和 radius 控制深度，tuck 设发尾内收比例 0–0.7。sweepBack 为发尾远离观察者的毫米数，配合 mantle 可让飘束绕到耳后。pair=true 自动镜像。"
    " spine 为绝对三维中心线点列 [右,后,上] 毫米。profile 每站 [进度,左宽倍率,右宽倍率,厚度倍率,倾角度,拱高倍率]。"
    " rails 每站 [进度,左半宽倍率,右半宽倍率,厚度倍率,厚脊横向位置]，进度从 0 递增到 1，倍率 0.1–2，位置 0.18–0.82。支持 arc 的独立弧形分叉。"
    " forks[].follow 为 0–0.55，越大分叉越久跟随主束方向，at 仍是真实的切口位置。"
    "主束或 forks 各分支可设 upturn 末端抬升毫米、turnAt 起卷进度和 path 三维附加偏移点列，省略起点。adjust 为拟合返回的平移和宽度增量。"
)
AXES_PATCH["layout"] = dict(type="object",description="发面方案。panels 从内向外，各项用 roots 列出合为同一网格的主轴，按截面方向排列。可设 id、cuts、view、depth、rootWidth、lift、cheek、arch、groove。cuts 以相邻轴 a/b 为键，值为 [分叉比例,缝宽毫米]。seams 各项为 [左组,右组,覆盖比例,重叠毫米,可选的左组承担比例]，seamTolerance 限制投影漏缝毫米数。head=true 时 seat 指定根部目标间距，避让后读取 rootGapMm。clearance 为发面避让间距。step 纵向步长，columns 每梢列数，level 0 或 1，minimum 最小叉宽，maxTriangles 面数上限。")
AXES_PATCH["layout"]["description"] += (
    " joinRoots=true 焊接沿中线起笔的镜像前发，返回 rootWelds。镜像侧发指定 arc.part=true 连接居中的 mantle.part。前后发可用 arc.join 指向同高度、同视角、向对侧展开的另一束。views 可加 top 核对头顶。fairDepth 设为 0–1 调整弧形发束前后深度的平滑程度。cohesion 设为 0–1 控制分叉贴合和上段贴合，默认 0。mantle.silhouette.inset 为外侧飘束预留毫米数。"
    " 共享曲面模式改用 surface 替代 panels 和 seams。surface 指定 view、root [水平,向外,高度]、drop、reach、tuck、radius、puff（毫米）、arch（曲率指数）和 wrap（0–1，绕过太阳穴）。"
    "由 axes 中 flow 主轴顺序决定层次。guard 可设 cover 覆盖比例、maxGap、maxDrift、maxReversal（额外回折上限，默认 1）、rootFloor（可见独立发根的最低高度）、maxForehead（刘海外表面到额头的最大前后距离，需 head=true）、minProfile（0–1，左右眼高和脸颊前缘的最低可见比例，需 head=true）、minTurnIn（带独立弧形分叉的侧发从正面和斜侧面看至少要内收多少毫米）、flankGap（两侧发面透空间隙上限，毫米）、combDelta（毫米）、maxAngle（度）、maxPinch（比例）、strict 超标拦截。"
    "曲面草稿可仅传变动的 surface、guard 字段。flow.forks 传数组即全替换，传对象按分支 ID 局部更新，例如 {\"锁名.1\":{\"splay\":4}}。"
    "侧发后发在 layout.mantle 指定 radii [横向,纵深,顶部半径] 与 equator 转垂直的高度，可加 lining {front,temple,end,thickness,tuck} 连续底层。"
    "flow.around 指定绕头角（0 前、90 右、180 后），start 为离头顶的角度，end 为末端高度。可设 pair 镜像、roll 弯回比例、puff 蓬度、puffAt 蓬起位置、tuck 内收。上卷使用 flow.loop {root:[右,后,上], radius,turn,pitch,yaw,rise}。mantle 允许单设 step 和 columns。"
    "共同分缝使用 mantle.part {offset,crest,gap} 和 lining，侧束 anchor 沿分缝取角度，前负后正。flow.bend 三个毫米数控制上、中、末端弯曲，lanes 按横截面顺序给每条末轴一组三个附加弯曲量，分叉前共享网格。"
    "mantle.balance {maxShift,spacing} 联合分层并限制最大位移。layout.over 为 [外层ID,内层ID] 的数组。guard.visibility 数组按 {view,rect:[左,下,右,上],panels:[ID],min,max} 检测选定区域内这组发面的可见比例。"
    "guard.joins 数组按 {panels:[发面A,发面B],heights:[下,上],views:[front,three,side],maxGap:0} 逐高度检查两束间的投影缝宽（毫米），不计后层遮挡。views 可传水平角度。head=true 可在 guard.joins[].exposed 识别露出的头部部件。"
    "mantle.silhouette 统一调整绕头发束、自由中轴与底层的正面轮廓。halfWidth 为单侧宽度、widestAt 为最宽处高度、roundness 为圆度指数（2 椭圆），hem 为下摆控制高度、flare 为相对半宽的外扩量（负数内收），高度与宽度均为头部毫米。可选 tolerance 限制采样偏差。预览返回 guard.silhouette，局部更新仅传改动字段，传 null 关闭。"
)
STANDALONE_HAIR = ("form3d_grow_hair_lock", "form3d_grow_hair_bob", "form3d_grow_hair_panels")
STANDALONE_LOOK = ("form3d_look_inspect","form3d_look_blend","form3d_look_study")

TOOLS = [
    tool("look_inspect","列出 Blender 场景内的灯光、材质、对象和可调节点。",dict(source=STRING),("source",)),
    tool("look_blend","按材质名调整 tint、roughness、normal、flow、shade、shadow、outline 和节点输入。材质内 objects 隔离到指定网格，其余对象保留共享材质。lights 按灯光名给出。另存新文件。",
         dict(source=STRING,out=STRING,materials=OBJ,lights=OBJ),("source","out"),False),
    tool("look_study","同镜头原画对照。guide.anchors 固定原画到机位点对，guide.exclude 按原因排除原画矩形或多边形。regions 给机位矩形。stages 依次给 label、image、change。可在原画和每个阶段给同名 marks_px 对照标志点。",
         dict(reference=STRING,regions=OBJ,guide=OBJ,marks_px=OBJ,stages=dict(type="array",items=OBJ)),("reference","regions","stages")),
    tool("surface_import","将 GLB 导入新的 Blender 文件，列出其中的网格对象。无需工程。",
         dict(source=STRING,out=STRING),("source","out"),False),
    tool("surface_start","从 .blend 中选取对象，新建曲面工程和 .npz 快照。parts 按部件名给 {object,locked?,material?}。",
         dict(source=STRING,snapshot=STRING,parts=OBJ,frame=INDEX,anchor=STRING,uv=FLAG),
         ("source","snapshot","parts"),False),
    tool("surface_guides","从局部三角面恢复两边、中线、高低线和截面，单位毫米。region 可给 faces、vertices、box_mm、seed_mm、radius_mm、axis、across、range_mm。",
         dict(part=STRING,rev=INDEX,region=OBJ,steps=INDEX,samples=INDEX),("part",)),
    tool("surface_layers","读取独立雕刻层、保护区和镜像配置。含原始控制点，可按 id 更新。",
         dict(part=STRING,rev=INDEX),("part",)),
    tool("surface_sculpt","任意网格的分层雕刻。layers 每层给 id、tool，可用 enabled、strength 或重交 tool 调整。tool.kind 为 raise、groove、flatten、narrow、sharpen、bend、section、reshape 或 fit。首次给 limit_mm。默认返回候选版本，preview 只计算，activate 将候选直接设为当前。详见 RELIEF.md。",
         dict(part=STRING,base=INDEX,region=OBJ,layers=dict(type="array",items=OBJ),
              protect=OBJ,mirror=OBJ,view_limits=OBJ,limit_mm=dict(type="number"),preview=FLAG,activate=FLAG,label=STRING),
         ("part","base","layers"),False),
    tool("surface_blend","将指定版本的雕刻层逐层写入新的 .blend 文件，保留来源网格。仅针对捕获姿势。",
         dict(out=STRING,rev=INDEX),("out",),False),
    tool("hair_strand_review",
         "按真实细发路径和半径检查发根、额前覆盖或发饰遮挡。source 为 {path} 静态 AnyHair UE Groom .abc 或 {path,space} 的 xyz/radius NPZ。"
         "shots 各含 camera 和 regions，每区给 name、box_px、part 或 depth_mm、可选 min_cover/max_cover。只测量，不改工程。",
         dict(source=OBJ, baseline=OBJ, protect_mm=dict(type="number", minimum=0),
              rev=INDEX, context=OBJ, scalp=STRING, max_root_mm=dict(type="number", minimum=0),
              shots=dict(type="array", items=OBJ), samples=dict(type="integer", minimum=1, maximum=8),
              out=STRING), ("source",)),
    tool("grow_hair_panels", "分组中轴与连续发面。stage=guides 只画中轴与切口，model 才连面并细分。默认分层中发，seed 控制发尾错落，length 长度倍数、part 分缝、volume 蓬松、curl 卷度。也可用 sheets 传任意发面。edits 按 groups 返回的 id 修改，如 {共用发面名:{splitMm:4,tips:{0:[0,0,-3]}}}。level 0 到 3、isolate、head 选择预览。cage (.obj)、wire (.png)、glb 和离线 html 保存整套发型。无需工程。",
         dict(seed=dict(type="integer",minimum=0,maximum=2147483647),
              length=dict(type="number",minimum=.88,maximum=1.12),
              part=dict(type="number",minimum=-.25,maximum=.25),
              volume=dict(type="number",minimum=0,maximum=1),curl=dict(type="number",minimum=0,maximum=1),
              stage=dict(type="string",enum=["guides","model"]),isolate=STRINGS,
              edits=dict(type="object",additionalProperties=dict(type="object",additionalProperties=False,
                  properties=dict(splitMm=dict(type="number",minimum=-12,maximum=12),
                                  thickness=dict(type="number",minimum=.55,maximum=1.5),
                                  tips=dict(type="object",additionalProperties=TRIPLES["items"],description="从 0 编号，位移 [右,后,上] mm")))),
              sheets=dict(type="array",description="自定义替换预设。每排三维点依次为边、中轴、边、中轴、边。每个尖一条中轴，相邻共边。单位毫米。",
                  items=dict(type="object",additionalProperties=False,required=["id","rows","tips"],
                  properties=dict(id=STRING,level=dict(type="integer",minimum=0,maximum=3),
                    rows=dict(type="array",items=TRIPLES),thicknessMm=dict(type="number",minimum=.2,maximum=20),
                    tips=dict(type="array",items=dict(type="object",required=["end"],additionalProperties=False,
                                  properties=dict(end=TRIPLES["items"],direction=TRIPLES["items"])))))),
              level=dict(type="integer",minimum=0,maximum=3),head=FLAG,views=STRINGS,
              size=dict(type="integer",minimum=128,maximum=2048),mode=dict(type="string",enum=["contour","geometry"]),
              out=STRING,cage=STRING,wire=STRING,glb=STRING,html=STRING),
         ("seed",),False),
    tool("grow_hair_bob", "在标准头模上生成分层发型。cut 选 auto 按种子选轮廓、crop 短碎发、flip 外翘中发、long 长直发、bob 原内扣短发（默认）。seed 固定布局，六个比例为款内长度、蓬松、卷度、层次、碎发、不对称。level 0 里层、1 主体、2 外层、3 全部。head 控制预览头模。glb 保存整套头发，不含头模。无需工程。",
         dict(seed=dict(type="integer",minimum=0,maximum=SEED_MAX),
              cut=dict(type="string",enum=["auto","bob",*CUTS]),
              **{k:dict(type="number",minimum=0,maximum=1) for k in BOB_GROW_CONTROLS},
              fringe=dict(type="string",enum=list(BOB_GROW_FRINGES)),level=dict(type="integer",minimum=0,maximum=3),
              head=FLAG, views=STRINGS,size=dict(type="integer",minimum=128,maximum=2048),
              mode=dict(type="string",enum=["contour","geometry"]),out=STRING,glb=STRING),
         ("seed",),False),
    tool("get_hair_axes", "读取中轴草稿、分叉和独立版本历史。samples=true 同时获取含镜像的三维采样。",
         dict(axes_rev=INDEX, samples=FLAG)),
    tool("preview_hair_axes", "仅预览中轴和分叉，不写工程、不生成实体。默认返回 SVG，out 可另存 .svg 或交互 .html。image 为正面参考图路径。isolate 选轴及其后代。",
         dict(if_rev=INDEX, if_axes_rev=INDEX, **AXES_PATCH, samples=FLAG,
              views=STRINGS, isolate=STRINGS, image=STRING, backImage=STRING, sideImage=STRING, out=STRING), ("if_rev",)),
    tool("edit_hair_axes", "编辑三维中轴草稿，不改实体。主轴指定 points 或 front。分支指定 parent 和 node 或 at，自动跟随父轴。支持多级分叉及局部修改。",
         dict(if_rev=INDEX, if_axes_rev=INDEX, label=STRING, **AXES_PATCH), ("if_rev","if_axes_rev"), False),
    tool("preview_hair_panels","多中轴合面、分叉收尖和低模细分，检查发面碰撞。可用 layout.surface 和 axes[].flow 自动沿共享曲面生成分叉。layout 可复用已保存的方案。head=true 在工程头部上预览。cage 保存以四边形为主的 OBJ，wire 保存低模线框，glb 单独保存发型。image 为原稿，compare 保存叠图，projection 指定视角。",
         dict(if_rev=INDEX,if_axes_rev=INDEX,**AXES_PATCH,sections=OBJ,head=FLAG,views=STRINGS,
              fit=dict(type="object",description="多视角拟合。targets 每项 id、view、points 像素点列，可选 span、weight、tip、fork、holdout。images 按视角给线稿路径。iterations 0 只测量，1 到 8 自动校正。limitMm 限幅，snapPx 搜索黑线。返回 fit.patch 可传给 edit_hair_axes 的 axes。"),
              size=dict(type="integer",minimum=128,maximum=2048),mode=dict(type="string",enum=["contour","geometry","compare"]),
              out=STRING,glb=STRING,cage=STRING,wire=STRING,image=STRING,compare=STRING,sheet=dict(type="string",description="逐束正面与侧面检查图 PNG。保留整组避让后的形状。"),
              solid=dict(type="string",description="同时保存相同机位、相同几何的无描边白模 PNG，用来检查发束厚度和折痕。"),
              inner=dict(type="string",description="短发里层检查图 PNG。沿用整组避让结果，隐藏外层，保留内刘海、耳侧和后颈。"),projection=dict(type="string",enum=["front","back","side"])),
         ("if_rev","if_axes_rev"),False),
    tool("grow_hair_lock", "独立生成单束白模。seed 固定样式，forks 为侧枝数。length、width、thickness 用毫米，lean 起向、bend 主弯、curl 尾卷、depth 前后弯和 twist 扭转用度。split 为首次分叉相对位置，spread 控制张开程度。无需工程，可另存 PNG 和 GLB。",
         dict(seed=dict(type="integer", minimum=0, maximum=SEED_MAX),
              **{k:dict(type="integer" if k == "forks" else "number", minimum=a, maximum=b)
                 for k,(a,b) in LOCK_LIMITS.items()},
              views=STRINGS, size=dict(type="integer",minimum=128,maximum=2048),
              mode=dict(type="string",enum=["contour","geometry"]), out=STRING, glb=STRING),
         ("seed",), False),
    tool("preview_hair_lock", "仅将 root 这一棵中轴树生成为无色三维预览，不改变模型。sections 用各轴编号指定 width、thickness（毫米）、taper（0到1）、twist（度）。可另存 PNG 和单束 GLB。",
         dict(if_rev=INDEX, if_axes_rev=INDEX, root=STRING, **AXES_PATCH, sections=OBJ,
              views=STRINGS, size=dict(type="integer",minimum=128,maximum=2048),
              mode=dict(type="string",enum=["contour","geometry"]), out=STRING, glb=STRING),
         ("if_rev","if_axes_rev","root"),False),
    tool(
        "create",
        "在当前空工程中创建角色，不能覆盖已有工程。",
        dict(template={"type": "string", "enum": ["sick", "native", "full"]}),
        ("template",),
        False,
    ),
    tool(
        "get_state",
        "查询当前版本、参数、保护状态和部件。传 sections 数组读取各组完整的编辑配置。",
        dict(sections=STRINGS, rev=INDEX),
    ),
    tool(
        "list_controls",
        "按名称、分组、ID、部位检索滑杆，带当前值、上下限、生成方式和锁状态。",
        dict(query=STRING, group=STRING, **PAGED),
    ),
    tool(
        "measure",
        "读取全身模板的尺寸。指定 targets 时联合反求可用的体型参数和偏差，供预览或写入。",
        dict(if_rev=INDEX, values=PARAMS, targets=PARAMS, allow_scale=FLAG),
        ("if_rev",),
    ),
    tool(
        "catalog",
        "获取本模板的造型预设或分组数据。传 id 查询单个预设，details=true 包含所有配置。",
        dict(section=dict(type="string", enum=["presets", "looks", *SECTIONS]), id=STRING, details=FLAG),
        ("section",),
    ),
    tool(
        "fit_hair_edges",
        "根据头部坐标系的正交参考图拟合发束左右两边，返回可合并到单束的 points、spans、width 和误差。不会写入工程。",
        dict(if_rev=INDEX, fit=OBJ, prior=dict(type="array", items={})),
        ("if_rev", "fit"),
    ),
    tool(
        "check_hair",
        "检查当前或预览发束的发根覆盖、过薄截面、悬空、反复弯折、穿插和自交。返回缺口位置和发束编号，不写入。",
        dict(**EDIT),
        ("if_rev",),
    ),
    tool(
        "preview",
        "只预览，不改工程。默认返回多角度图和实际受影响的部件，inline=false 只检查改动。支持姿势和表情。",
        dict(
            **EDIT,
            inline=FLAG,
            views=STRINGS,
            size=dict(type="integer", minimum=128, maximum=2048),
            focus=dict(type="string", enum=["head", "body"]),
            isolate=dict(type="array", items=STRING, description="只显示这些发束编号，保留成型时的层间位置。底层用 back。"),
            mode=dict(type="string", enum=["material", "clay", "geometry", "illumination", "contour"]),
            pose=OBJ,
            expression=STRING,
        ),
        ("if_rev",),
    ),
    tool(
        "edit",
        "按最新版本一次写入一组绝对值。expected 校验旧值，lock 锁参数，freeze 冻结部件，protect 仅本次保护。",
        dict(**EDIT, label=STRING),
        ("if_rev",),
        False,
    ),
    tool("history", "按时间倒序查询版本和修改摘要。", PAGED),
    tool(
        "restore",
        "恢复指定历史版本，创建新版本并保留现有历史。",
        dict(rev=INDEX, if_rev=INDEX),
        ("rev", "if_rev"),
        False,
    ),
    tool("review_status", "检查当前版本静态复核状态，附复核图的本地路径。", {}),
    tool(
        "review_submit",
        "按当前静态装配生成四视图并提交独立复核，须如实列出全部制作者。",
        dict(if_rev=INDEX, authors=STRINGS),
        ("if_rev", "authors"),
        False,
    ),
    tool(
        "review_verdict",
        "仅供未参与制作的独立复核者查看实际复核图后提交结论。",
        dict(
            if_rev=INDEX,
            task=INDEX,
            round=INDEX,
            reviewer=STRING,
            verdict=dict(type="string", enum=["accept", "revise", "blocked"]),
            note=STRING,
        ),
        ("if_rev", "task", "round", "reviewer", "verdict", "note"),
        False,
    ),
    tool(
        "export",
        "将已保存版本导出为新 GLB 或 VRM 文件，不覆盖原文件。VRM 需要 meta.name 和 meta.authors 数组。",
        dict(if_rev=INDEX, out=STRING, meta=OBJ, animation=FLAG),
        ("if_rev", "out"),
        False,
    ),
]

MODEL_STEP = dict(type="object", required=["kind"], properties={
    "kind": dict(type="string", enum=sorted(STEPS))}, additionalProperties=True,
    description="建模步骤。用 form3d_model_schema 查询每类步骤参数和单位。")
MODEL_STEPS = dict(type="array", items=MODEL_STEP, minItems=1)
MODEL_READS = ("inspect", "diff", "probe", "measure", "sections", "face_review","hair_reconstruction_review",
               "detail_check", "character", "fit_review", "motion_review", "character_review", "build_status",
               "rig_check","feature_check","hair_audit","control_audit","structure_audit","rims","review_queue")
REPORT_OPERATIONS = ("structure_audit", "face_review", "hair_reconstruction_review", "rig_check")


def report_outputs(operation, query):
    """These are the only persistent outputs of MODEL_READS, including nested ones."""
    for name in ("out", "preview"):
        if name in query:
            yield query, name
    if operation == "rig_check" and isinstance(query.get("appearance"), dict):
        if "blender_out" in query["appearance"]:
            yield query["appearance"], "blender_out"


VIEW_OPTIONS=dict(views=STRINGS,mode=STRING,size=dict(type="integer",minimum=128,maximum=2048),
                  focus=STRING,isolate=STRINGS,pose={},expression=STRING,out=STRING)
TOOLS.extend([
    tool("model_schema","查询通用建模能力、步骤字段、约束、设计通道和建模流程。",{}),
    tool("model_canvas","点选与雕刻，按布长收褶、切分硬板并处理边缘，检查多视图与截面。读取重建参数或 .f3d。见 model_schema.model_canvas。",
         dict(file=STRING,design=OBJ,rev=INDEX,only=STRINGS,views=OBJ,changes=OBJ,
              **{k:dict(type="array",items=OBJ) for k in ("picks","actions","checks","sections")},
              image=OBJ,html=STRING,out=STRING),("views",),False),
    tool("model_refine","在原工程点选网格，分层精修轮廓、折痕、拓扑与材质。支持锁定结构、关闭单层及同机位多视图预览。见 model_schema.model_refine。",
         dict(source=STRING,blender=STRING,frame=dict(type="integer"),samples=INDEX,device=STRING,inline=FLAG,
              **{k:dict(type="array",items=OBJ) for k in ("layers","inspect","shots")},out=STRING),("source",),False),
    tool("model_rebuild","按原画配准控制网或非均匀收褶截面重建曲面，继承原网格权重。可输出同机位前后图、轮廓抽查与另存工程。见 model_schema.model_rebuild。",
         dict(source=STRING,blender=STRING,design=OBJ,frame=dict(type="integer"),samples=INDEX,
              device=STRING,shots=dict(type="array",items=OBJ),out=STRING),("source","design"),False),
    tool("model_sculpt","在 .blend 部件上按多截面、曲线棱线和软褶进行形态键塑形。支持同机位前后渲染、独立键补丁或另存工程。通过 model_schema 查询 profile_sculpt。",
         dict(source=STRING,blender=STRING,edits=dict(type="array",items=OBJ),key=STRING,
              frame=dict(type="integer"),samples=INDEX,device=STRING,shots=dict(type="array",items=OBJ),
              patch=STRING,out=STRING),("source","edits"),False),
    tool("model_build","新建或继续正常建模、装配、检查和导出。job 为 build 请求，已有工程须提供 if_rev。",
         dict(job=dict(type="object",properties=dict(if_rev=INDEX,modeling=MODEL_STEPS),
                       additionalProperties=True)), ("job",), False),
    tool("model_edit","在同一基线依次求解多项修改。preview 只预览，默认另存候选，activate 才启用。image 可指定 views、size、mode。",
         dict(if_rev=INDEX,steps=MODEL_STEPS,preview=FLAG,activate=FLAG,label=STRING,
              editable=STRINGS,protect=STRINGS,image=dict(type="object",properties=VIEW_OPTIONS,additionalProperties=False)),("if_rev","steps"),False),
    tool("model_state","读取项目约束、部件取舍、三维对应线、装配关系和配方，可限定分组及编号。",
         dict(rev=INDEX,section=dict(type="string",enum=list(MODEL_SECTIONS)),id=STRING)),
    tool("model_view","按版本、部件、姿势或动作时刻查看多机位图像。省略 out 直接返回 PNG。动作沿用工程复审要求。",
         dict(rev=INDEX,clip=STRING,seconds=dict(type="number",minimum=0),**VIEW_OPTIONS),read=False),
    tool("model_export","用当前交付流程输出 GLB 并回读检查，省略 out 时在内存校验。可配置贴图、烘焙和减面。",
         dict(rev=INDEX,out=STRING,atlas=OBJ,lod=OBJ,cameras=dict(type="array",items={}),wardrobe=OBJ,
              budget=OBJ,bake=OBJ,appearance=OBJ,look=OBJ),read=False),
    tool("model_merge","合并同一基线上的两份候选，检查部件、依赖和约束冲突，结果仍是候选。",
         dict(left=INDEX,right=INDEX,label=STRING,editable=STRINGS,protect=STRINGS),("left","right"),False),
    tool("model_audit","核对当前或指定修订，可用 against 指定另一修订的长期约束。",
         dict(rev=INDEX,against=INDEX)),
    tool("model_inspect","读取网格、测量、拾取、对照或建模状态。motion_review 可按动作检查衣层碰撞与装配，指定 source 或 character 时可省略 project。query 使用同名 CLI 字段。只读，保存或登记请使用 model_report。",
         dict(operation=dict(type="string",enum=list(MODEL_READS)),query=OBJ),("operation",)),
    tool("model_report","保存检查图或报告，structure_audit 可用 enqueue=true 登记工程复核任务。纯读取请用 model_inspect。",
         dict(operation=dict(type="string",enum=list(REPORT_OPERATIONS)),query=OBJ),
         ("operation","query"),False),
    tool("model_apply","启用已保存的同基线候选。基线不一致时拒绝。",dict(if_rev=INDEX,rev=INDEX),
         ("if_rev","rev"),False),
])
BY_NAME = {row["name"]: row for row in TOOLS}
