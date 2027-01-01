"""Persistent build checkpoints and resumable run metadata."""

import json
from copy import deepcopy
from time import perf_counter

from .file_info import stale, stamp
from .serialization import encode
from .validation import require


def status(db, key=None):
    conn = db.connect()
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='build_runs'").fetchone():
        return dict(head=db.head, state="not_run")
    row = conn.execute(
        "SELECT id,result FROM build_runs ORDER BY id DESC LIMIT 1"
        if key is None
        else "SELECT id,result FROM build_runs WHERE id=?",
        () if key is None else (key,),
    ).fetchone()
    require(row, "找不到该次建模记录", "not_found")
    data = json.loads(row[1])
    data.update(
        run=row[0], current=data["rev"] == db.head and not stale(db.design(data["rev"])), head=db.head
    )
    sources = []
    if data.get("speech"):
        sources.append(data["speech"]["source"])
    for entry in data.get("reconstruction", []):
        sources.extend(entry["inputs"])
    baseline = data.get("delivery", {}).get("look", {}).get("comparison", {}).get("source")
    if baseline:
        sources.append(baseline)
    for source in sources:
        try:
            if stamp(source["path"]) != source:
                data["current"] = False
        except (ValueError, OSError):
            data["current"] = False
    if data.get("delivery", {}).get("release"):
        record = next(iter(db.releases(data["rev"], release_id=data["delivery"]["release"])), None)
        data["current"] = bool(data["current"] and record and record["current"])
    return data


def _record(sql, result):
    sql.execute("CREATE TABLE IF NOT EXISTS build_runs(id INTEGER PRIMARY KEY,rev INTEGER,result TEXT)")
    if "run" in result:
        sql.execute(
            "UPDATE build_runs SET rev=?,result=? WHERE id=?", (result["rev"], encode(result), result["run"])
        )
    else:
        result["run"] = sql.execute(
            "INSERT INTO build_runs(rev,result) VALUES(?,?)", (result["rev"], encode(result))
        ).lastrowid


class BuildRun:
    """Checkpoint in the same transaction as each activated revision, including repairs."""

    def __init__(self, q):
        self.result = {}
        self.started_at = None
        self.request = q
        self.stage = "create" if "sources" in q or "capture" in q else "open"
        self.commits = []

    def resume(self, rev):
        q = self.request
        return dict(
            if_rev=rev,
            repair=q.get("repair", True),
            **deepcopy(self.result["options"]),
            **{k: q[k] for k in ("editable", "protect", "authors") if k in q},
        )

    def checkpoint(self, sql, rev):
        commits = [*self.commits, dict(stage=self.stage, rev=rev)]
        record = dict(
            self.result,
            start=self.result.get("start", rev),
            rev=rev,
            state="incomplete",
            partial=True,
            commits=commits,
            stage=self.stage,
            resume=self.resume(rev),
        )
        _record(sql, record)
        self.result.update(run=record["run"], commits=commits)
        self.commits = commits

    def mark(self, key):
        result = self.result
        elapsed = perf_counter() - self.started_at
        result["steps"].append(key)
        result["seconds"][key] = round(elapsed - sum(result["seconds"].values()), 4)

    def flag(self, message, level="review", **detail):
        result = self.result
        result["issues"].append(dict(code=message, **detail))
        priority = ("measured", "review", "pending", "fail")
        if priority.index(result["state"]) < priority.index(level):
            result["state"] = level

    def fail(self, db, exc, code):
        rev = self.commits[-1]["rev"]
        result = self.result
        detail = dict(
            partial=True,
            run=result["run"],
            rev=rev,
            head=db.head,
            stage=self.stage,
            commits=self.commits,
            resume=self.resume(rev),
        )
        result.update(state="fail", failure=dict(code=code, message=str(exc)), **detail)
        with db.write() as sql:
            _record(sql, result)
        return detail


def save_run(db, result, rev, t0):
    result["head"] = db.head
    result["current"] = db.head == rev and not stale(db.design(rev))
    result["elapsed_s"] = round(perf_counter() - t0, 3)
    with db.write() as sql:
        db.expect(rev)
        _record(sql, result)
    return result
