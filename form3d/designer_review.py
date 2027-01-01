"""Use the project's existing independent static review ledger in the editor and stdio tools."""

from pathlib import Path
from uuid import uuid4
from .validation import require, fields
from . import review


def status(db):
    from .validation import Problem

    result = review.queue(db)
    reason = ""
    try:
        review.require_project(db, result["head"])
    except Problem as exc:
        reason = str(exc)
    rows = []
    for task in result["tasks"]:
        last = task["rounds"][-1] if task["rounds"] else {}
        rows.append(
            dict(
                task=task["id"],
                title=task["title"],
                rev=task["rev"],
                state=task["state"],
                round=len(task["rounds"]),
                authors=task["authors"],
                renewable=bool(task.get("assembly") and review.can_renew(db, task)),
                **{k: last[k] for k in ("path", "reviewer", "note", "clipped") if k in last},
            )
        )
    return dict(rev=result["head"], ready=not reason, reason=reason, tasks=rows)


def submit(db, data):
    from .static_review import submit as submit_review

    fields(data, "session if_rev authors")
    db.expect(data["if_rev"])
    require(db.path != ":memory:", "请先保存工程，再发起静态复核")
    authors = data["authors"]
    require(
        isinstance(authors, list) and authors and all(isinstance(a, str) and a.strip() for a in authors),
        "请填写所有参与当前静态装配的人员或 Agent 名称",
    )
    parts = list(db.scene(db.head))
    tasks = review.tasks(db.connect())
    entry = next((t for t in reversed(tasks) if t.get("assembly")), None)
    if (entry and entry["rev"] == db.head and entry["state"] in ("pending", "accepted")
            and not review.can_renew(db, entry)):
        return status(db)
    if entry:
        number = entry["id"]
    else:
        number = review.update(
            db,
            dict(
                op="review_open", parts=parts, title="角色整体静态复核", assembly=True, rev=data["if_rev"]
            ),
        )["task"]
    source = Path(db.path)
    folder = source.parent / "reviews" / source.stem
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"v{data['if_rev']}-{uuid4().hex[:8]}.png"
    q = dict(
        op="static_review",
        rev=data["if_rev"],
        task=number,
        authors=authors,
        mode="material",
        columns=["candidate"],
        camera=dict(size=[640, 680]),
        views=["front", 45, "side", "back"],
        out=str(out),
    )
    if entry and entry["rounds"]:
        last = entry["rounds"][-1]
        q.update(
            mode=last["mode"],
            columns=last["columns"] if review.shows_candidate(last) else ["candidate"],
            camera=dict(size=last["cameras"][0]["size"]),
            views=[c["view"] for c in last["cameras"]],
        )
        if q["columns"] is None:
            del q["columns"]
    submit_review(db, q, if_rev=data["if_rev"])
    return status(db)
