"""Public command documentation. Built on demand from the registered interfaces."""

from .. import __version__, workflow, modeling, bases, relief, look, face_review
from ..hair import api as hair_design, split, rebuild
from ..view import MODES


def describe(commands, batch_stops):
    from ..character import SCHEMA

    schema = dict(
        version=__version__,
        units="mm",
        up="+Z",
        front="-Y",
        pixel_compare=dict(
            inputs="reference and model image files, out new directory, optional profile JSON object or path",
            profile="title anchors reference_mask model_mask regions ignore edge_threshold edge_tolerance_px edge_margin_px color_tolerance heat_max",
            coordinates="Native model pixels. Identity requires equal sizes. anchors: {name:[[ref_x,ref_y],[model_x,model_y]]}. Similarity only.",
            masks="White foreground mask file or {background:[[y,r,g,b],...],distance:rgb_radius,sides:[top,bottom,left,right]}. Otherwise use alpha, then frame.",
            regions="Named {box:[x0,y0,x1,y1], polygons:[[[x,y],...]], reference_mask, model_mask}. Right and bottom exclusive.",
            outputs="Offline viewer, overview, five PNGs, metrics. Symmetric nearest edges and CIE76 differences on common area and interior. See ../references/pixel-compare.md.",
        ),
        studio_styles=dict(actions=["list", "show", "history", "save", "adapt", "apply", "reset"],
                           channels=["realtime", "illustration"],
                           source="Preset ID for save. Use revision to pin the source and expected for updates."),
        blend_delivery=dict(
            common="Absolute .blend source. Optional profile inline or absolute .json. See ../references/delivery.md.",
            blend_review="Optional frames, rig, legs {left,right} triples of hip/knee/ankle bone names, feet {left,right} mesh patterns, prop {object,hand,grip,tip} in object-local Blender units, floor_mm. No writes.",
            blend_clean="New .blend out. Clears weak append paths and packed single-file image paths. Stops for external dependencies. Reopens output.",
            turn_sheet="New .png out. Same scale front, side (right +X or left -X), back. Optional frame pose exclude height samples margin side gpu rotate_lights box_mm lighting (auto|scene|neutral) respect_culling.",
            studio_illustrate="New .png or .blend out. Source .blend/.glb or character and version. profile.featureLines for feature/skin boundary and hairLines for internal hair, both 0..1.",
        ),
        design=SCHEMA,
        workflow=workflow.schema(),
        modeling=modeling.schema(),
        designer=dict(
            templates=["sick", "native", "full"],
            controls="designer_state.controls",
            catalog="designer_catalog sections: presets, looks, sculpt, strands, wardrobe, materials, motion. Supply a complete object per changed recipe section.",
            measure="designer_measure accepts lengths in cm, headRatio in head units and optional allow_scale. Preview the returned values before writing.",
            protection="expected compares old control values. freeze and release persist part protection. protect applies to this call only.",
            export="designer_export writes a new .glb or .vrm. VRM needs meta.name and meta.authors. Animated GLB needs a reviewed project.",
            changes="if_rev is required. values is a partial map of absolute control values. lock, unlock and reset take arrays of group names or control IDs. reset also accepts all.",
            preview="Optional out PNG. focus head|body, views front|three|side|back, size in pixels per view, mode material|clay, expression from designer_state.expressions.",
        ),
        atlas_review="named groups of parts pixels [padding tiles reuse]",
        control_audit="control and surfaces[name].mesh use part IDs or {npz: path} in mm. Optional surfaces[name].binding NPZ has ix,w rows in render vertex order. Supply tolerance_mm.",
        follow=dict(
            clearance="part against gap_mm limit_mm [method=clearance view]",
            attach="part against method=attach max_bind_mm limit_mm [vertices]",
        ),
        live_fit=dict(
            common="part against limit_mm [strength]",
            playback="GLB or VRM 1.0: source [out follow checks modules contacts | contact_map]. Omitted rules use scene extras",
            contacts="Mesh layers or false. contact_map is a JSON file containing contacts. watch=[{id, parts, against, maxCrossings?, maxInside?, noRegression?}]",
            layers="contacts.solver=exact|realtime. realtime accepts panel hem={dropMM,fadeMM} and optional offline refinePasses=0..64. See PLAYBACK-FIT.md",
            playback_axes="glTF node names, local POSITION in metres, +Y up, front +Z, *_mm in mm",
            selection="part [primitive range vertices count] against [target_primitive target_count target_bounds_mm] [id]",
            checks="array of {clip,seconds,expressions,pose} with optional fields, checked before writing out",
            protect="GLB/VRM: node names or {part,primitive} kept fixed by the fitting step",
            fit_checks="GLB/VRM: rule id -> {max_gap_mm | anchor_mm, min_gap_mm}. Failed contacts prevent writing out",
            clearance="gap_mm [view anchor radius_mm search_mm smooth rigid patch_mm pull_mm]",
            normal="method=normal gap_mm [search_mm smooth cushion_mm pull_mm]",
            pull="GLB/VRM only. Optional pull_mm <= limit_mm needs explicit search_mm > gap_mm. No cushion, patch or radius",
            bend="playback only: method=bend chain radius_mm length_mm gap_mm limit_mm [search_mm slope rim_mm]",
            damping="playback clearance, bend, normal: optional release_ms for continuous playback",
            attach="method=attach max_bind_mm [vertices]",
            names="Blender object names with optional material on against and group on part",
            output="omit out for an in-memory check",
        ),
        clip=dict(
            fields=["name", "times", "views", "timing"],
            timing="root loop fps tolerance_mm tolerance_deg tolerance_value supports",
            supports="bone start end [offset_mm tolerance_mm]",
        ),
        studio_source=["character", "version", "meshes", "split_iris", "locked"],
        source_options=dict(
            common="style bind paint",
            paint="uv corner_uv rgba",
            rig="name parent head_mm tail_mm",
            chains="name parent points_mm",
            bind="bone name or {bones power from faces max_mm side axis ends}",
        ),
        parted_source=dict(
            fields="id layout center_mm color locked cap",
            layout="roots sections flow",
            roots=["fore", "rear"],
            section=[
                "name",
                "fore|seam|rear",
                "azimuth_deg",
                "layer",
                "three half widths",
                "[x,y,z,half_width] rows",
            ],
            join="a b edges split free min_thickness_mm",
            measured="at camera pixel half_mm weight source",
        ),
        locks_source=dict(
            fields="edges spans mode steps ease root pivot_mm unit chains against gap_mm blend_mm color locked min_thickness_mm min_bend_radius_mm",
            span="id range bend_mm thick_mm camber_mm lift_mm tint taper_from",
            edge="shared split free left right normal second_per_mm",
        ),
        base_source=dict(
            fields=bases.SOURCE.split(),
            objects={k: dict(v) for k, v in bases.PARTS.items()},
            roles=["head", "body", "assembly", "all"],
            mount=["bone", "from_bone", "height_mm", "anchor_mm"],
            shots=["view", "rotate", "expressions", "label"],
            dimensions=["width_height", "depth_height", "eye_separation"],
        ),
        panel_source="id rails samples closed mirror sag_mm thick_mm cut returns color locked source bind".split(),
        panel_return="rail span smooth tuck_mm".split(),
        eye_roundness=[-0.8, 0.8],
        wrap_source="id waist parent span gap_mm thick_mm closed samples color locked source folds bind puff opacity fold_shade".split(),
        ruffle_pair_source="id parent edge line interval layer samples count phase_deg upper lower bind".split(),
        hoop_source="id center_mm normal up radius_mm wire_mm samples color locked bind".split(),
        waist="width band peak fullness_mm pinch_mm count phase_deg".split(),
        puff="bulge_mm peak count pinch twist_deg phase_deg".split(),
        sewing_source="id gather_ratio parent line edge interval layer detail samples count width_mm height_mm gap_mm slider phase_deg turn_deg lift_mm rows curl_deg gather_mm scallop_mm opacity fold_shade color locked bind".split(),
        anatomy=dict(
            head="id center_mm height_mm width_mm depth_mm jaw chin_mm nose_mm lip_mm sockets_mm neck_mm eyes mouth color locked portrait_shape portrait_tint",
            body="id origin_mm scale shoulders_mm hips_mm waist_mm arm_mm hands color locked",
            eyes="distance_mm height_mm width_mm tilt_deg iris iris_mm pupil gaze eyelash_mm brow",
            mouth="width_mm height_mm smile_mm color depth_mm opening_mm teeth tongue",
            limb="id joints_mm radii_mm sides support color locked",
            hand="id wrist_mm side rotate width_mm depth_mm palm_mm lengths_mm spread_deg opposition_deg web_mm articulate socket color locked",
        ),
        review_verdict=["accept", "revise", "blocked"],
        runtime_review=workflow.RUNTIME,
        runtime_clip=workflow.CLIP,
        runtime_framing="camera parts margin_px",
        parting_flow="anchors joins rear_spread root_weights side_arch overlays relief crown_sweep measured profiles edge_shade",
        parting_profile="paired lock -> rows of [t, outward_mm, back_mm, up_mm, relative_half_width]",
        contact_modes=["clear", "fit", "allow", "internal"],
        wardrobe_review="views resolution padding poses stress",
        budget="triangles error_mm changed_px depth_mm poses parts ratios",
        bake="parts resolution padding",
        appearance="cameras tolerance blender_out",
        static_reference=["image", "crop_px", "image_anchors", "mask", "lineart", "anchors", "opacity"],
        static_columns=(
            "reference base candidate base_lines lines cutaway no_iris delta error "
            "coverage unlit diffuse raking normals clay overlay cut_clay cut_overlay base_clay base_overlay base_cut_clay base_cut_overlay"
        ).split(),
        cover_rule="view_index target cover line_px side band_px tolerance_px".split(),
        compose_pick="rev part geometry style material whole".split(),
        edit_scope="editable and protect are lists of part IDs or roles from the base revision",
        mirror_trim="source: single mesh or face role. axis points to the copy, flare_deg opens it outward.",
        clay_compare=dict(
            source="path or rev, label, scale, yaw_deg, offset_mm",
            shot="label camera views",
            output="PNG or offline HTML, static bind geometry",
        ),
        surface_check="part bounds_mm min_angle_deg crease_deg".split(),
        section_check="part axis at_mm bounds_mm".split(),
        contact_check="part against bounds_mm against_bounds_mm max_gap_mm anchor_mm min_gap_mm outside".split(),
        detail_source="optional GLB source [base_source], +Y up in bind space. groups: alias -> {mesh,group,index?}",
        studio_groups="studio_compare.expect_groups: mesh name -> group name -> expected number of nonempty ranges",
        hoop_check="part center_mm normal up seed_mm".split(),
        mask_layer=["visible", "isolated"],
        commands={k: v.split() for k, v in commands.items()},
        batch_stop_states=list(batch_stops),
        hair_web=dict(
            sections="x y z half_width_x half_width_y half_width_z half_depth",
            tips="share handle_mm end_mm",
            volume="step_mm views",
        ),
        edits=dict(
            brush="part, vertex|point_mm, radius_mm, delta_mm, limit_mm, [core_mm, preserve]",
            profile_sculpt="part, sections, limit_mm, [axis, right, mirror_x_mm, radius_mm, fade_mm, ribs]",
            canvas_sculpt="part, layer, limit_mm (use model_canvas.edits)",
            arap="part, vertex|point_mm, radius_mm, delta_mm, limit_mm, [core_mm, preserve]",
            conform="part, against, gap_mm, limit_mm, [view]",
            reshape="part, set, limit_mm, [row or ridge]",
            section_fit="part, axis, bounds_mm, core_mm, fade_mm, targets_mm, limit_mm, [window_mm]",
            retrace="part, set, limit_mm, [edge for locks; see parting_flow, including profiles and edge_shade for parted]",
            stabilize="part, limit_mm, [clips | triangles], [weight_limit, pose_limit_mm]",
            anatomy="part, set, limit_mm",
            style="part, set",
            base_fit="part, values, limit_mm, [follow]",
        ),
        hair=dict(
            source=hair_design.SOURCE_FIELDS.split(),
            actions=hair_design.DOCUMENT_FIELDS,
            scene=hair_design.SCENE_ACTIONS,
            edits=hair_design.MODIFY,
            scopes=["all", "group", "lock", "detail"],
            fields="scope part group side at station delta_mm spread_mm twist_deg pin_tip neighbors_mm strength radius material limit_mm",
            contacts=["report", "protect", "resolve"],
            relations=["merge", "fit", "separate"],
        ),
        modes=list(MODES),
        camera=["center_mm", "width_mm", "size", "view"],
        view=[
            "front",
            "three",
            "side",
            "back",
            "left",
            "top",
            "yaw_deg",
            {"yaw_deg": 45, "elevation_deg": 25},
        ],
    )

    specific = _sources(schema)
    _hair(schema)
    _reviews(schema)
    schema["sources"] = list(specific)
    common = ["kind", *schema["source_options"]["common"].split()]
    schema["source_fields"] = {
        k: list(dict.fromkeys(common + (v.split() if isinstance(v, str) else v))) for k, v in specific.items()
    }
    return schema


def _sources(schema):
    specific = {k: schema["anatomy"][k] for k in ("body", "head", "hand", "limb")}
    specific.update(
        {k: schema[k + "_source"] for k in ("studio", "panel", "wrap", "sewing", "ruffle_pair", "hoop")}
    )
    specific.update({k: schema[k + "_source"]["fields"] for k in ("base", "parted", "locks")})
    specific.update(
        loft="id sections sides color locked",
        profile="id sections ridge steps sides color locked source",
        drape="input id parent span gap_mm color locked source",
        field="id color locked shapes cell_mm bounds_mm",
        processed="input id color locked refine trim",
        mesh="vertices triangles id color locked normals",
        file="path scale_mm id color locked",
        snapshot="path",
        hair=schema["hair"]["source"],
        hairlab=schema["hair"]["source"],
        strand_cards="plan curl",
        sculta="id color locked code part",
        lock_bank="paths only prefix color locked orient",
        hair_web="id sections tips split columns steps tail_steps groove color locked volume follow min_thickness_mm max_fork_deg min_bend_radius_mm",
        ear="id center_mm side tall_mm deep_mm rim_mm lean flare tilt cell_mm locked color",
    )
    from ..hair.native import SOURCE, schema as native_schema

    specific["hairdeck"] = SOURCE
    schema["hairdeck"] = native_schema()
    from ..hair.wall import SOURCES

    specific.update(SOURCES)
    schema["hair_arch"] = dict(
        output="id (+X) and opposite (-X) are mirrored editable hair_sweep solids",
        chart="origin_mm [part_x,base_y,top_z], height_mm; arch {root,turn,end,span,inset,[start,pitch,sweep]} as fractions of height",
        stations="[[projected_arc_0_to_1, y_offset_mm, width_mm, depth_mm, roll_deg],...]; tips authored on +X",
    )
    from ..measured import SOURCE_FIELDS

    specific["measured"] = SOURCE_FIELDS
    schema["measured_source"] = dict(
        fields=SOURCE_FIELDS,
        path="directory with measurements.json and surfaces.npz, Y up, millimeters",
        unwrap="part key -> {resolution, padding}, generate new UVs only on unpainted charts",
        selection="all listed parts unless only is supplied; generic or nyxie_fusion06 adapter",
        adjustments="part key -> offset_mm (Form3D XYZ), span (loft) or curvature (quadratic)",
    )
    return specific


def _hair(schema):
    schema["hair_split"] = split.SCHEMA
    schema["surface_sculpt"] = relief.SCHEMA
    schema["look_blend"] = look.SCHEMA
    from ..art_reference import GUIDE_SCHEMA
    schema["look_study"] = dict(guide=GUIDE_SCHEMA,regions="named camera boxes [left,top,right,bottom]",
                                marks_px="named art points [x,y]; repeat in camera pixels per stage",
                                stages="[{label,image,change?,marks_px?}], first stage is the fixed baseline")
    from ..hair.strand_review import SCHEMA as strand_schema

    schema["hair_strand_review"] = strand_schema
    schema["hair_reconstruction_review"] = dict(
        source="form3d.hair-reconstruction.1 directory containing one GLB and one *-3D.json",
        fit="in-memory trial: limit_mm radius_mm max_stretch passes details",
        flow="in-memory hair_fit options; use rounds:0 and passes:0 for correspondence only",
        details="true returns all pairs, owners, exact marks and nearby samples",
        preview="optional new .html, referencing the original comparison PNGs; no model changes",
        state="review identifies differences to inspect, measured never grants visual approval",
    )
    schema["hair_checks"] = dict(
        fields="checks: list of {name,part,kind,...}. Read with hair_connectivity. Enforced on hair_split, hair_sculpt and hair_rebuild before saving.",
        rest="base required. Compare part and its closed pieces together along path_px. Optional joined (extra piece IDs), against (occluders), limit_mm.",
        protect="through [limit_mm=0] compares root-to-progress vertex samples against base",
        arch="part (+X), opposite (-X), axis_x_mm, max_root_mm, opening [[arc_fraction,min_outward_mm],...], min_return_mm, mirror_mm, [through]. Measures evaluated sections.",
        exposure="camera, [interval [from,to]], [min_visible] [max_visible] (0..1). Samples projected area against all solids. Without limits only measurability is tested. Cropped, tied or empty samples fail.",
        rays="camera {view,size,width_mm,center_mm}, path_px [[x,y],...] in that camera, on solid geometry only",
        cover="target material along the stroke [max_mm for the first chord]",
        clear="no intersection with target [or against parts]",
        front="target overlaps and is ahead of the closest hit in against",
        visible="Frontmost solids along path_px (excludes hair_ribbon). Optional then [part,...] lists successive owners. crossings_px [[x,y],...] + tolerance_px check ordered boundaries on that path. max_shift_px protects their positions vs base. Gaps and ties fail.",
        outline="unique projected border along outward [dx,dy], search_px, tolerance_px [against]",
    )
    schema["hair_sculpt"] = dict(
        target="unlocked unbound hair_wall, hair_sweep or hair_web. Owned ribbons follow. from_flow protects the start. Candidate only.",
        strokes="list of {kind,path_px,radius_mm,...}. Camera as in hair_checks. Optional against lists occluding solids.",
        crease="depth_mm: recess only the visible skin",
        outline="outward search_px tolerance_px: move the measured silhouette to path_px",
    )
    schema["hair_compare_views"] = rebuild.VIEWS
    schema["hair_wall"] = dict(
        tips="share length bend_mm offset_mm path_mm",
        default_tips="One tip, including with layers. Supply tips or forks to cut.",
        profiles="root mid tip",
        guides_mm="rail / station / xyz",
        relief=dict(
            fields="face_mm back_mm rim_mm strokes pitch_mm",
            face_mm="Station / transverse sample / XYZ, front skin. One back_mm offset per station.",
            rim_mm="A single perimeter from the first to last point of the final station. Each span omits its inherited start.",
            strokes="width_mm depth_mm [rail start_mm end_mm] [path_mm stop]. No slots. The backing stays intact.",
            rail="Interior grid column counting from zero, through the crown.",
            stop="Zero-based rim span. The stroke follows path_mm to this span's endpoint.",
            pitch_mm="Sample spacing for the continuous lower face.",
        ),
        forks=dict(
            fields="guides_mm depth_mm steps split_u groove forks",
            shape="Two children share the last row of the parent. Each child omits that row. Repeat forks for later cuts.",
            rails="Two boundaries per segment. A third, middle guide may shape the crease before the cut.",
            terminal="Meet at one tip and set its depth to zero. Use separate fork segments instead of tips or layers.",
            split_u="Fraction across the last row. Columns are specified per tip.",
            fair_mm="Optional smoothing length along joined columns. Roots and tips stay fixed.",
            root_fill="part_normal fold_axis offset_mm",
        ),
        edges_mm="instead of guides_mm: two clamped cubic B-splines, paired XYZ controls, shared tip; depth_mm scalar or one per pair ending in zero",
        edge_fit=dict(
            fields="views controls smooth limit_mm preserve_view",
            preserve_view="with edges_mm, keep both projected splines fixed in this orthographic view; check the actual silhouette separately",
            views="named views: camera usage weight a_px b_px tip_px image crop extract a_span b_span snap_px",
            marks="a_px / b_px: [t,x,y] rows, tip_px: [x,y]. Camera pixels after crop. Visible spans [t0,t1].",
            usage="fit or holdout. Without edges_mm supply full rank marks in nonparallel views; controls 4..6.",
        ),
        layers="inset_mm heights_mm fine wisps seed; generates under, flow, crest and optional fine, wisps",
        support="part direction gap_mm blend_mm limit_mm",
        finish="base ends shine band_mm crown_band_mm fade_mm strength seed",
    )


def _reviews(schema):
    from ..appearance import FEATURES, FILE_FEATURES
    from ..features import SCHEMA as feature_rules

    schema["feature_check"] = feature_rules
    schema["material_options"] = dict(
        pattern="kind: weave/fibers/brushed; size repeats relief variation; needs UV; produces normal + ORM",
        finish="kind: skin/hair/metal/cloth; strength color width level; needs Form3D Studio",
        lighting="key/fill/rim: direction (Y up) color (#rrggbb) intensity",
    )
    schema["look_check"] = dict(
        mesh=list(FEATURES),
        whole_file=list(FILE_FEATURES),
        requires={"*": ["normals"], "mesh_name": ["uv", "base"]},
        scope="GLB declarations only",
    )
    from ..refit import REFIT
    from ..fit_review import REVIEW

    schema["refit"] = dict(**REFIT, fit_review=REVIEW)
    from ..motion_review import SCHEMA as motion_review_schema

    schema["motion_review"] = motion_review_schema
    from ..eye_detail import CONTROLS

    schema["face_review"] = face_review.SCHEMA
    schema["edits"]["eye_detail"] = "part set limit_mm (limit only for geometry). See eye_detail"
    schema["eye_detail"] = CONTROLS
