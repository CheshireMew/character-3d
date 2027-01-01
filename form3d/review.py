"""Optional issue list for external reviewers. No agent or model runs here."""
import json
from pathlib import Path

# Studio reads the task ledger on every asset request. Keep the geometry
# and editing dependencies local to operations that actually validate or write.


def label(value):
    from .validation import require
    require(isinstance(value,str) and value.strip(),"请填写非空名称或说明")
    return value.strip()


def tasks(sql):
    exists = sql.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='static_tasks'").fetchone()
    if not exists:
        return []
    return [dict(json.loads(raw), id=i) for i,raw in sql.execute("SELECT id,data FROM static_tasks ORDER BY id")]


def queue(db):
    items=tasks(db.connect())
    head=db.head
    open_items=[t for t in items if t["state"]!="accepted"]
    ready=[t["id"] for t in open_items if t["state"]=="open"]
    return dict(head=head, tasks=items, next_id=ready[0] if ready else None,
                pending_ids=[t["id"] for t in open_items if t["state"]=="pending"],
                blocked_ids=[t["id"] for t in open_items if t["state"]=="blocked"],
                stale_ids=[t["id"] for t in items if t["state"]=="accepted" and t["rev"]!=head],
                open_ids=[t["id"] for t in open_items],
                accepted_at_head=bool(items) and all(t["state"]=="accepted" and t["rev"]==head for t in items))


def shows_candidate(row):
    # Legacy default layouts always included the shaded candidate. An explicit
    # column selection must contain it. New records use the rendered layout.
    columns = row.get("rendered_columns", row.get("columns"))
    return columns is None or "candidate" in columns


def evidence_valid(row):
    from .file_info import stamp
    try:
        return bool(row.get("file")) and stamp(row["path"]) == row["file"]
    except (OSError, ValueError, KeyError):
        return False


def _angles(cameras):
    names={"front":0,"side":90,"left":270,"back":180,"three":45}
    views=set()
    for camera in cameras:
        v=camera["view"]
        if isinstance(v,dict):
            if v.get("elevation_deg")!=0:
                continue
            v=v["yaw_deg"]
        if isinstance(v,str):
            v=names.get(v)
        if type(v) in (float,int):
            views.add(v%360)
    return views


def whole_review(task, row, parts):
    views = _angles(row["cameras"])
    return (set(task["parts"]) == set(row["focus"]) == parts
            and shows_candidate(row) and not row.get("clipped")
            and {0, 180} <= views and bool({90, 270} & views)
            and row["mode"] in {"anime", "studio", "material", "shaded"})


def independent(reviewer, task, entries):
    parts = set(task["parts"])
    return reviewer.casefold() not in {
        author.casefold() for item in entries if parts.intersection(item["parts"])
        for author in item["authors"]
    }


def approved(task, entries, rev):
    row = task["rounds"][-1]
    return (row["verdict"] == "accept" and row["rev"] == rev and bool(task["authors"])
            and independent(row["reviewer"], task, entries))


def require_project(db,rev):
    """Apply the same static prerequisite to locally authored animation."""
    from .validation import require
    status=queue(db)
    require(rev==db.head and status["accepted_at_head"],"播放动作前需完成当前静态装配的独立复审","static_review")
    names=set(db.scene(rev))
    overall=False
    for t in status["tasks"]:
        r=t["rounds"][-1]
        require(approved(t, status["tasks"], rev),
                "缺少独立复审记录","static_review")
        require(evidence_valid(r),
                "请用持久工程保存并核对静态证据","static_review")
        overall |= whole_review(t, r, names)
    require(overall,"需要包含当前模型且未裁切的正面、侧面、背面整体复审","static_review")


def can_renew(db, task):
    if db.path == ":memory:" or task["state"] not in ("pending", "accepted"):
        return False
    last = task["rounds"][-1]
    return (not evidence_valid(last) or
            (task.get("assembly") and (last.get("clipped") or not shows_candidate(last))))


def evidence(q,report):
    from .validation import require
    # Persist only the input and the fixed views, never a model or image blob.
    require("path" in report,"提交复审需要新的静态对比图")
    data=dict(base=report["base"],rev=report["rev"],path=report["path"],
              cameras=[r["camera"] for r in report["rows"]],focus=report["focus"],
              hide=report["hide"],protect=report["protect"],target_layer=report["target_layer"],
              mode=report["mode"],without_iris=q.get("without_iris",False),
              mask_layer=report["mask_layer"],columns=q.get("columns"),rows_px=q.get("rows_px",[]),
              references=q.get("references"),pairs=q.get("pairs"),only=q.get("only"))
    data["rendered_columns"] = list(report["columns"])
    data["protected_changes"]=[r["protected_changes"] for r in report["rows"]]
    data["intersections"]=report.get("intersections",[])
    data["registered"]=report.get("registered",{})
    data["registration"]=q.get("registered")
    return data


def preflight(db,q,report):
    from .validation import require
    items=tasks(db.connect())
    number=q["task"]
    require(type(number) is int and 1<=number<=len(items),"审查任务不存在")
    task=items[number-1]
    data=evidence(q,report)
    # A Designer assembly follows the current whole character. A new version may
    # have different garments, strands and bounds. Fixed part reviews stay fixed.
    assembly = task.get("assembly", False)
    advance = assembly and data["rev"] == db.head and data["rev"] != task["rev"]
    if assembly:
        require(shows_candidate(data) and data["base"] == data["rev"] == db.head and not data["hide"]
                and set(data["focus"]) == set(db.scene(db.head)),
                "整体复核需要展示当前版本的全部部件", "review_setup")
    else:
        require(set(task["parts"])<=set(data["focus"]),"审查目标缺少任务部件")
    require(isinstance(q["authors"],list) and q["authors"],"申报参与本部件制作的人员或 Agent")
    authors=[label(a) for a in q["authors"]]
    renew = task["rev"] == data["rev"] and can_renew(db, task)
    require(task["state"]!="pending" or advance or renew,"已有待审记录，请先提交结论")
    if task["rounds"]:
        last=task["rounds"][-1]
        require(renew or last["rev"]!=data["rev"] or last.get("verdict")=="blocked","返修后需要提交新的版本","revision")
        defaults={"mask_layer":"visible","rows_px":[]}
        for key in ("cameras","focus","hide","protect","mode","target_layer","mask_layer","columns","rows_px",
                    "without_iris","references","pairs","only","registration"):
            if advance and key == "focus":
                continue
            if assembly and key == "columns" and not shows_candidate(last):
                continue
            if (advance or (renew and assembly)) and key == "cameras":
                def views(row):
                    return [(cam["view"], cam["size"]) for cam in row["cameras"]]
                require(views(data) == views(last), "整体复核需保留视角和分辨率", "review_setup")
                continue
            require(data[key]==last.get(key,defaults.get(key)),f"复审条件变化，请核对 {key}","review_setup")
    return data, authors


def update(db,q,report=None):
    op=q["op"]
    if op=="review_queue":
        return queue(db)
    from .validation import require
    from .serialization import encode
    with db.write() as sql:
        items=tasks(sql)
        if op=="review_open":
            names=q["parts"]
            rev=q.get("rev",db.head)
            scene=db.scene(rev)
            require(isinstance(names,list) and names and set(names)<=scene.keys(),"任务需要现有部件 ID")
            task=dict(title=label(q["title"]),parts=names,state="open",rev=rev,authors=[],rounds=[])
            if q.get("assembly"):
                require(rev == db.head, "工程版本已变化", "stale")
                require(set(names)==set(scene),"请列出全部部件")
                task["assembly"]=True
            sql.execute("CREATE TABLE IF NOT EXISTS static_tasks(id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
            number=sql.execute("INSERT INTO static_tasks(data) VALUES(?)",(encode(task),)).lastrowid
        else:
            number=q["task"]
            require(type(number) is int and 1<=number<=len(items),"审查任务不存在")
            task=items[number-1]
            rounds=task["rounds"]
            if op=="static_review":
                data, authors=preflight(db,q,report)
                data["clipped"]=any(r["candidate"]["isolated"]["touches_frame"] or
                                    not r["candidate"]["isolated"]["pixels"] for r in report["rows"])
                # Memory-only sessions can use virtual output streams.
                if db.path!=":memory:":
                    from .file_info import stamp
                    data["file"]=stamp(data["path"])
                task["authors"]=sorted(set(task["authors"]+authors))
                if rounds and task["state"] in ("pending", "accepted"):
                    rounds[-1].update(superseded_by=data["rev"], superseded_by_round=len(rounds)+1)
                if task.get("assembly"):
                    task["parts"] = data["focus"]
                task.update(state="pending",rev=data["rev"])
                rounds.append(data)
            else:
                require(task["state"]=="pending","需要先提交静态对比图")
                require(type(q["rev"]) is int and q["rev"]==task["rev"] and
                        type(q["round"]) is int and q["round"]==len(rounds),"轮次或版本已变化","stale")
                reviewer=label(q["reviewer"])
                require(independent(reviewer, task, items),"参与过该部件制作，需由其他人复审","not_independent")
                require(Path(rounds[-1]["path"]).is_file(),"缺少本轮对比图")
                if "file" in rounds[-1]:
                    from .file_info import stamp
                    require(stamp(rounds[-1]["path"])==rounds[-1]["file"],"本轮对比图已被改变","stale")
                verdict=q["verdict"]
                require(verdict in ("accept","revise","blocked"),"可选 accept、revise、blocked")
                note=label(q["note"])
                rounds[-1].update(reviewer=reviewer,verdict=verdict,note=note)
                task["state"]={"accept":"accepted","revise":"open","blocked":"blocked"}[verdict]
            sql.execute("UPDATE static_tasks SET data=? WHERE id=?",
                        (encode({k:v for k,v in task.items() if k!="id"}),number))
    return dict(task=number,state=task["state"],round=len(task["rounds"]),rev=task["rev"])
