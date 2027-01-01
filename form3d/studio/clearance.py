"""Validate the actual approved static assembly before playing any performance."""
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import registry as reg
from ..project_storage import current_revision, part_origins, snapshot
from ..review import _angles as _angles, approved, require_project as require_project, whole_review

MOTION = frozenset({"serve","plan","compose","arrange","check","render","turn"})


def _require(condition, reason):
    if not condition:
        raise ValueError("静态审查未通过：" + reason)


def _path(item, *, root=None):
    return reg.directory(item["character"], root=root) / "reviews" / (reg.key(item["version"])+".json")


def _proof(item, project):
    """Read only the immutable source specs and review ledger, never the mesh blobs."""
    from ..review import tasks
    reg.require_ready(item)
    src = item["files"]["runtime"]
    doc = reg.glb(src["path"])
    meshes = [m.get("name") for m in doc["meshes"]]
    _require(all(meshes) and len(set(meshes))==len(meshes),"播放版需有唯一网格名")
    path = Path(project).resolve(strict=True)
    with snapshot(path) as con:
        head = current_revision(con)
        _require(head==0,"请对最终导出的播放版重新建立静态检查工程")
        parts = part_origins(con)
        _require(parts and all(o and o.get("kind")=="studio" and o["character"]==item["character"]
                and o["version"]==item["version"] and o["_runtime"]==src for o in parts.values()),
                "检查工程与当前角色或播放文件不匹配")
        _require(set(meshes)=={o["mesh"] for o in parts.values()},"检查工程缺少角色部件")
        entries = tasks(con)
        _require(entries and all(t["rev"]==head and t["state"]=="accepted" for t in entries),
                 "还有待改、待审或受阻项目，或尚未登记任务")
        panels = []
        assembly = False
        for t in entries:
            r = t["rounds"][-1]
            _require(approved(t, entries, head),
                     f"任务 {t['id']} 需要独立复核")
            stamp = reg.stamp(r["path"])
            _require(stamp==r.get("file"),"复审图片已变更或缺少文件记录，请重新出图审查")
            if whole_review(t, r, set(parts)):
                assembly = True
            panels.append(dict(task=t["id"],round=len(t["rounds"]),reviewer=r["reviewer"],file=stamp))
        _require(assembly,"需一项覆盖全部部件且未裁切的正、侧、背整体复审")
    return dict(character=item["character"],version=item["version"],runtime=src,
                master=item["files"]["master"],project=str(path),reviews=panels)


def attach(item, project):
    data = _proof(item, project)
    dest = _path(item)
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp = dest.with_suffix("."+uuid4().hex+".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")
    tmp.replace(dest)
    return dict(approved=True,receipt=str(dest),**data)


def check(item, *, root=None):
    try:
        reg.require_ready(item)
        dest = _path(item, root=root)
        _require(dest.is_file(),"缺少本版独立审查记录，请先执行 studio review，再由独立审查者确认并执行 studio approve")
        record = json.loads(reg.read(dest))
        _require(record==_proof(item,record["project"]),"证据或审查记录已经改变")
        return dict(approved=True,receipt=str(dest))
    except (OSError,sqlite3.Error,KeyError,TypeError,IndexError,ValueError,AttributeError) as exc:
        return dict(approved=False,reason=str(exc))


def require_motion(item, *, root=None):
    # Re-read the registry even in a persistent server.
    current = reg.status(item["character"],item["version"],root=root)
    _require(current["files"]==item["files"],"播放文件已改变")
    reg.require_ready(current)
    _require(not item.get("followActive") or current["active"],"活动版本已更改")
    result = check(current, root=root)
    if not result["approved"]:
        raise ValueError(result["reason"])
    return result


def start(item, project, out, authors):
    from contextlib import closing
    from ..project import Project
    from ..review import update
    from ..static_review import submit

    reg.require_ready(item)
    _require(isinstance(authors,list) and authors and all(isinstance(a,str) and a.strip() for a in authors),
             "请如实列出参与制作的人员或 Agent")
    target=Path(out)
    _require(not target.exists() and target.suffix.lower()==".png" and target.parent.is_dir(),"请提供新 PNG 的有效路径")
    with closing(Project(project)) as db:
        db.create([dict(kind="studio", character=item["character"], version=item["version"],
                        split_iris=item["character"] == "nyxie" and item["version"] == "Fusion10-Lite-R1")])
        task = update(db, dict(op="review_open", parts=list(db.scene(0)), title="最终播放版静态整体与结构"))
        return submit(db, dict(op="static_review", task=task["task"], authors=authors, mode="material",
                               camera=dict(size=[440, 820]), views=["front", 45, "side", "back"], out=str(target)))


if __name__=="__main__":
    import os
    import sys
    try:
        require_motion(json.loads(os.environ["FORM3D_SELECTION"]))
    except (ValueError,KeyError,OSError,sqlite3.Error) as exc:
        sys.exit(str(exc))
