"""Hair-axis revision history and public Designer operations."""

import json
from copy import deepcopy
from .serialization import encode
from .validation import fields, require
from .designer_axis_types import (
    GROUPS as GROUPS,
    NAMES as NAMES,
    FORMAT as FORMAT,
    EMPTY,
    number as number,
    identifier as identifier,
    vector as vector,
    rows_by_id as rows_by_id,
)
from .designer_axis_document import patch, resolve, interpolate as interpolate

PATCH = "axes remove replace restore frame backFrame sideFrame layout cut bob"
ACTIONS = {
    "get_hair_axes": "axes_rev samples",
    "edit_hair_axes": "if_rev if_axes_rev label " + PATCH,
    "preview_hair_axes": "if_rev if_axes_rev samples views isolate image backImage sideImage out " + PATCH,
    "preview_hair_lock": "if_rev if_axes_rev root sections views size mode out glb " + PATCH,
    "preview_hair_panels": "if_rev if_axes_rev sections views size mode out glb cage wire head image compare projection sheet inner solid fit "
    + PATCH,
}


def latest_revision(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hair_axes'").fetchone():
        return 0
    return conn.execute("SELECT COALESCE(MAX(id),0) FROM hair_axes").fetchone()[0]


def history(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hair_axes'").fetchone():
        return []
    return [
        {"axes_rev": i, "rev": r, "label": s}
        for i, r, s in conn.execute("SELECT id,model,label FROM hair_axes ORDER BY id DESC")
    ]


def read(conn, index):
    if index == 0:
        return deepcopy(EMPTY)
    require(type(index) is int and index > 0, "草稿版本号无效")
    row = conn.execute("SELECT data FROM hair_axes WHERE id=?", (index,)).fetchone()
    require(row, "找不到指定的中轴草稿", "revision")
    return json.loads(row[0])


def dispatch(db, q):
    action = q["op"].removeprefix("designer_")
    fields(q, "op " + ACTIONS[action])
    conn = db.connect()
    rev = db.head
    if action != "get_hair_axes":
        db.expect(q.get("if_rev"))
    past = history(conn)
    head = past[0]["axes_rev"] if past else 0
    ix = q.get("axes_rev", head)
    if "if_axes_rev" in q or action == "edit_hair_axes":
        require(
            type(q.get("if_axes_rev")) is int and q["if_axes_rev"] == head,
            "中轴草稿已更新，请重新读取",
            "stale",
            axes_rev=head,
        )
    if "restore" in q:
        require(
            not set(q).intersection(
                (
                    "axes",
                    "replace",
                    "frame",
                    "backFrame",
                    "sideFrame",
                    "remove",
                    "layout",
                    "cut",
                    "bob",
                )
            ),
            "恢复不能与编辑同时执行",
        )
        ix = q["restore"]
    require(type(ix) is int and 0 <= ix <= head, "找不到指定的中轴草稿", "revision")
    doc = patch(read(conn, ix), q)
    curves = resolve(doc)
    if "layout" in doc:
        roots = {r["id"] for r in curves if not r["parent"]}
        layout = doc["layout"]
        joins = layout.get("guard", {}).get("joins", [])
        if joins:
            if "surface" in layout:
                sources = {r["id"] for r in curves if "flow" in r}
                names = {r["id"] for r in curves if not r["parent"] and r.get("source", r["id"]) in sources}
                if layout.get("mantle", {}).get("lining") is not None:
                    names.add("underlayer")
            else:
                names = {p.get("id", p["roots"][0]) for p in layout["panels"]}
            unknown = {k for rule in joins for k in rule["panels"]} - names
            require(not unknown, f"joins 找不到发面 {sorted(unknown)}")
        require(
            all(set(panel["roots"]) <= roots for panel in doc["layout"].get("panels", [])),
            "发面引用了无效的主轴",
        )
    if action == "edit_hair_axes":
        label = q.get("label", "调整中轴")
        require(isinstance(label, str) and 0 < len(label) <= 120, "草稿名称无效")
        with db.write() as tx:
            db.expect(q["if_rev"])
            tx.execute(
                "CREATE TABLE IF NOT EXISTS hair_axes (id INTEGER PRIMARY KEY, model INTEGER, label TEXT, data TEXT)"
            )
            latest = tx.execute("SELECT COALESCE(MAX(id),0) FROM hair_axes").fetchone()[0]
            require(latest == head, "中轴草稿已更新，请重新读取", "stale", axes_rev=latest)
            require(doc != read(tx, head), "中轴草稿没有变化")
            tx.execute(
                "INSERT INTO hair_axes VALUES (?,?,?,?)",
                (head + 1, rev, label, encode(doc)),
            )
            ix = head = head + 1
    count = sum(not c["parent"] for c in curves)
    summary = {
        "roots": count,
        "branches": len(curves) - count,
        "junctions": len({(c["parent"], c["at"]) for c in curves if c["parent"]}),
        "tips": len(curves),
    }
    result = {"rev": rev, "axes_rev": ix, "latest": head, "counts": summary}
    if "bob" in doc:
        result["bob"] = doc["bob"]
    if "cut" in doc:
        result["cut"] = doc["cut"]
    if action == "get_hair_axes":
        result.update(history=past, draft=doc)
    if q.get("samples"):
        result.update(
            curves=curves,
            frame=doc.get("frame"),
            backFrame=doc.get("backFrame"),
            sideFrame=doc.get("sideFrame"),
        )
    if action == "preview_hair_lock":
        from .designer_axis_solid import preview

        require(
            not any("flow" in c and c["id"] == q.get("root") for c in curves),
            "共享曲面请使用 preview_hair_panels",
        )
        result.update(preview(curves, q))
    if action == "preview_hair_panels":
        from .designer_axis_panels import preview

        result.update(preview(db, curves, doc, q))
    if action == "preview_hair_axes":
        from .designer_axes_view import preview

        result.update(preview(curves, doc, q))
    return result
