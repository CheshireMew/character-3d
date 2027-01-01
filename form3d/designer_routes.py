"""Designer request routing independent of HTTP transport and SQLite storage."""
from pathlib import Path

from . import designer_api as api, designer_assets as assets
from .designer_export import build_glb, export_scene
from .file_info import stamp
from .model_state import state_at
from .serialization import b64
from .validation import Problem, fields, require


def _check_request(workspace, path, data):
    require(isinstance(data, dict) and data.get("session") == workspace.session,
            "正在编辑的工程已切换，请重新载入", "stale")
    if workspace.db:
        workspace.db.expect(data.get("if_rev"))
        if path in ("/api/new", "/api/open", "/api/save"):
            axes = workspace.axes_rev()
            expected = data.get("if_axes_rev", axes if path == "/api/save" else 0)
            require(expected == axes, "中轴草稿已更新，请重新载入", "stale", axes_rev=axes)


def _image(db, data):
    fields(data, "session if_rev image ref")
    if "image" in data:
        from .designer_materials import stamp_image
        stamp_image(data["image"], (1, 1))
        return dict(ref=assets.stage(db, data["image"]))
    return dict(image=assets.fetch(db, data["ref"]))


def _materials(workspace, data):
    if data is not None and "material_patch" in data:
        data = dict(data)
        recipe = dict(data.get("recipe", {}))
        require("materials" not in recipe, "请只提交一种材质修改")
        recipe["materials"] = assets.apply_patch(workspace.current["recipe"], data.pop("material_patch"))
        data["recipe"] = recipe
    if data and data.get("recipe", {}).get("materials"):
        data = dict(data, recipe=assets.convert(workspace.db, data["recipe"], compact=True))
    return data


def _structure(workspace, data):
    from .modeling import edit, schema

    require(data is not None, "缺少结构请求")
    fields(data, "session if_rev action steps label rev")
    db = workspace.db
    action = data["action"]
    if action == "state":
        history = [dict(rev=rev, label=info.get("label") or info["op"])
                   for rev, _, info in db.iter_versions()]
        return dict(state=state_at(db, db.head), history=history, schema=schema())
    if action == "restore":
        db.restore(data["rev"], data["if_rev"])
    elif action == "view":
        rev = data["rev"]
        return dict(packet=workspace.mesh.packet(db.scene(rev), db.design(rev)))
    else:
        require(action in ("preview", "apply"), "未知操作")
        query = dict(if_rev=data["if_rev"], steps=data["steps"], label=data.get("label", "结构调整"),
                     preview=action == "preview", activate=action == "apply")
        result = edit(db, query, preview_packet=workspace.mesh.packet)
        if action == "preview":
            return result
    workspace.sync()
    return workspace.model()


def _review(db, path, data):
    from . import designer_review

    if path.endswith("_status"):
        return designer_review.status(db)
    if path.endswith("_image"):
        from .review import tasks

        require(data and type(data.get("task")) is int, "请选择复核记录")
        item = next((t for t in tasks(db.connect()) if t["id"] == data["task"]), None)
        require(item and item["rounds"], "没有对应复核图")
        record = item["rounds"][-1]
        file = Path(record["path"])
        require(file.suffix.lower() == ".png" and file.is_file() and stamp(file) == record.get("file"),
                "复核图不存在或已更改")
        return dict(data=b64(file.read_bytes()))
    require(data is not None, "发起复核需要说明制作人员")
    return designer_review.submit(db, data)


def _history(db, current_base):
    items = []
    for rev, _, info in db.iter_versions():
        saved = info.get("designer") or {}
        base = saved.get("base", info["source"] if info["op"] == "restore" else rev)
        if rev == current_base or base == current_base:
            items.append(dict(rev=rev, label=info.get("label") or ("初始造型" if not saved else "恢复造型"),
                              values=saved.get("values", {}), locks=saved.get("locks", []),
                              recipe=assets.convert(db, saved.get("recipe", {}), compact=True)))
    return dict(history=items)


def _hair_axes(db, path, data):
    if path == "/api/preview_hair_panels":
        fields(data, "session if_rev if_axes_rev bob")
        require("bob" in data, "请传短发参数")
        return api.dispatch(db, dict(
            op="designer_preview_hair_panels", if_rev=data["if_rev"],
            if_axes_rev=data.get("if_axes_rev"), bob=data["bob"], head=True,
            views=["front", "three", "side", "back"], size=620,
        ))
    action = path.split("/")[-1]
    query = {k: v for k, v in data.items() if k != "session"}
    if action == "get_hair_axes":
        query.pop("if_rev", None)
    require(not {"out", "image", "backImage", "sideImage"}.intersection(query), "工作台预览不接收文件路径")
    return api.dispatch(db, dict(query, op="designer_" + action))


def _export_structure(workspace, data):
    from .modeling import edit

    workspace.structure_draft(data)

    def export(scene, design):
        if data.get("format") == "anim":
            raise Problem("static_review", "带动作的工程需要先保存调整并复核动作")
        return build_glb(workspace.db, data["if_rev"], scene, draft=True, design=design,
                         vrm=data.get("meta", {}) if data.get("format") == "vrm" else None)

    return edit(workspace.db, dict(if_rev=data["if_rev"], **data["structure"], preview=True),
                preview_packet=export)["packet"]


def _preview(workspace, data, *, export):
    db = workspace.db
    cache = None if export else workspace.mesh.preview_cache
    result, scene, design = api.evaluate_full(db, workspace.current, data, cache)
    if export:
        dirty = any(result[k] != workspace.current[k] for k in ("values", "recipe"))
        return export_scene(db, result, scene, design, draft=dirty, animation=data.get("format") == "anim",
                            vrm=data.get("meta", {}) if data.get("format") == "vrm" else None)

    modeling = state_at(db, db.head) if data.get("pose") or data.get("expression") else None
    return workspace.mesh.packet(scene, design, data.get("expression"), data.get("pose"), data.get("previous"),
                                 modeling=modeling)


_EDIT_FIELDS = "session if_rev values recipe lock unlock relock unlock_strand_groups freeze release refreeze"


def _edit(workspace, path, data):
    db = workspace.db
    require(data is not None, "地址不存在", "not_found")
    db.expect(data.get("if_rev"))
    if path in ("/api/preview_hair_panels", "/api/get_hair_axes", "/api/preview_hair_axes", "/api/edit_hair_axes"):
        return _hair_axes(db, path, data)
    if path == "/api/save":
        fields(data, _EDIT_FIELDS + " if_axes_rev name reset label structure")
        workspace.save_as(data)
        return workspace.model()
    if path == "/api/measure":
        fields(data, _EDIT_FIELDS + " targets allow_scale")
        return api.measure(db, workspace.current, data)
    if path == "/api/export" and data.get("structure"):
        return _export_structure(workspace, data)
    fields(data, _EDIT_FIELDS + " reset label expression pose variation meta format target previous")
    if path == "/api/check-hair":
        return api.dispatch(db, dict(data, op="designer_check_hair"))
    if path == "/api/target":
        from .designer_sculpt import sparse

        now = api.resolve(workspace.current, data)
        return sparse(workspace.mesh.baseline, now["values"], now["recipe"], data["target"])
    if path == "/api/variation":
        change = dict(data)
        variation = change.pop("variation")
        now = api.resolve(workspace.current, change)
        return api.resolve(now, dict(variation=variation))
    if path == "/api/apply":
        workspace.current, scene, changed = api.apply(db, workspace.current, data)
        return {
            **workspace.info(),
            **workspace.mesh.packet(scene, db.design(workspace.current["rev"])),
            "changed": changed,
        }
    if path in ("/api/preview", "/api/export"):
        return _preview(workspace, data, export=path == "/api/export")
    raise Problem("not_found", "地址不存在")


def dispatch(workspace, path, data=None):
    if path == "/api/projects":
        files = sorted(workspace.home.glob("*.f3d"), key=lambda p: p.stat().st_mtime, reverse=True)
        return dict(projects=[p.stem for p in files], folder=str(workspace.home))
    if path.startswith("/texture/"):
        require(workspace.mesh, "请先加载工程")
        return workspace.mesh.image(path)
    if path == "/api/head":
        return dict(session=workspace.session, rev=workspace.db.head if workspace.db else None,
                    axes_rev=workspace.axes_rev())
    if path == "/api/model":
        workspace.sync()
        return workspace.model()
    if data is not None:
        _check_request(workspace, path, data)
        if path == "/api/new":
            workspace.load(template=data["template"])
            return workspace.model()
        if path == "/api/open":
            target = workspace.named(data["name"])
            require(target.is_file(), "工程不存在", "not_found")
            workspace.load(target)
            return workspace.model()
    workspace.sync()
    if path == "/api/image":
        return _image(workspace.db, data)
    data = _materials(workspace, data)
    if path == "/api/structure":
        return _structure(workspace, data)
    if path in ("/api/review_status", "/api/review_submit", "/api/review_image"):
        return _review(workspace.db, path, data)
    if path.startswith("/api/look"):
        return workspace.library.handle(workspace, path, data)
    if path == "/api/history":
        return _history(workspace.db, workspace.current["base"])
    return _edit(workspace, path, data)
