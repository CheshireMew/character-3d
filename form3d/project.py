"""SQLite keeps immutable part data once and absolute replacements for changed rows."""
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import sqlite3

import numpy as np

from .editing import compare, dependencies, edit_scene
from .geometry import Part, require
from .sources import build


def encode(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":"), ensure_ascii=False)


def store(**arrays):
    stream = BytesIO()
    np.savez_compressed(stream, **arrays)
    return stream.getvalue()


def unpack(blob):
    with np.load(BytesIO(blob), allow_pickle=False) as source:
        return dict(source)


class Project:
    def __init__(self, path):
        self.path = str(path)
        self.db = None
        self.cache = OrderedDict()

    def close(self):
        if self.db:
            self.db.close()
        self.db = None
        self.cache.clear()

    def connect(self, create=False):
        if self.db is None:
            if self.path != ":memory:":
                path = Path(self.path)
                require(path.is_file() or create, "工程不存在，请先 create", "not_found")
                if create:
                    require(not path.exists(), "工程路径已存在，请另选文件名", "exists")
            self.db = sqlite3.connect(self.path, isolation_level=None)
        if not create:
            require(self.db.execute("PRAGMA user_version").fetchone()[0] == 1, "不支持的工程版本")
        return self.db

    @contextmanager
    def write(self, create=False):
        db = self.connect(create)
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise

    def create(self, sources, rig=None, chains=None):
        require(self.db is None and (self.path == ":memory:" or not Path(self.path).exists()),
                "工程已存在，请另选文件名", "exists")
        parts = build(sources, rig, chains)
        with self.write(create=True) as db:
            db.execute("CREATE TABLE parts (name TEXT PRIMARY KEY, spec TEXT, mesh BLOB)")
            db.execute("CREATE TABLE versions (id INTEGER PRIMARY KEY, parent INTEGER, info TEXT)")
            db.execute("CREATE TABLE patches (id INTEGER, name TEXT, data BLOB, PRIMARY KEY(id,name))")
            db.execute("CREATE TABLE commits (seq INTEGER PRIMARY KEY, rev INTEGER)")
            db.execute("PRAGMA user_version=1")
            for name, part in parts.items():
                spec = dict(color=part.color, locked=part.locked, origin=part.origin, style=part.style)
                arrays = dict(v=part.v, f=part.f)
                for key in ("art", "skin"):
                    if getattr(part, key) is not None:
                        arrays[key] = getattr(part, key)
                if part.source_ids is not None:
                    arrays["source_ids"] = part.source_ids
                if part.guide is not None:
                    arrays["guide"] = part.guide
                if part.shading is not None:
                    arrays["shading"] = part.shading
                db.execute("INSERT INTO parts VALUES(?,?,?)", (name, encode(spec), store(**arrays)))
            db.execute("INSERT INTO versions VALUES(0,NULL,?)", (encode({"op": "create"}),))
            db.execute("INSERT INTO commits(rev) VALUES(0)")
        self.cache[0] = parts
        return dict(head=0, parts=len(parts), vertices=sum(len(p.v) for p in parts.values()),
                    triangles=sum(len(p.f) for p in parts.values()))

    @property
    def head(self):
        return self.connect().execute("SELECT rev FROM commits ORDER BY seq DESC LIMIT 1").fetchone()[0]

    def version(self, rev):
        require(type(rev) is int and rev >= 0, "版本需为非负整数")
        row = self.connect().execute("SELECT parent,info FROM versions WHERE id=?", (rev,)).fetchone()
        require(row, f"不存在版本 {rev}", "revision")
        return row[0], json.loads(row[1])

    def scene(self, rev):
        require(type(rev) is int, "版本需为整数")
        db = self.connect()
        if 0 not in self.cache:
            self.cache[0] = {n: Part(n, **json.loads(spec), **unpack(mesh))
                             for n, spec, mesh in db.execute("SELECT name,spec,mesh FROM parts ORDER BY rowid")}
        if rev in self.cache:
            self.cache.move_to_end(rev)
            return self.cache[rev]
        chain, cur = [], rev
        while cur not in self.cache:
            chain.append(cur)
            cur = self.version(cur)[0]
        scene = dict(self.cache[cur])
        changed, guides, shading, origins, styles = {}, {}, {}, {}, {}
        attrs = {}
        for v in reversed(chain):
            for name, data in db.execute("SELECT name,data FROM patches WHERE id=?", (v,)):
                if name not in changed:
                    changed[name] = scene[name].v.copy()
                patch = unpack(data)
                attrs.setdefault(name,{}).update({key:patch[key] for key in ("art","skin") if key in patch})
                changed[name][patch["indices"]] = patch["values"]
                if "origin" in patch:
                    origins[name] = json.loads(str(patch["origin"]))
                if "style" in patch:
                    styles[name] = json.loads(str(patch["style"]))
                if "guide" in patch:
                    guides[name] = patch["guide"]
                if "shading" in patch:
                    shading[name] = patch["shading"] if patch["shading"].size else None
        for name, vertices in changed.items():
            scene[name] = replace(scene[name], v=vertices, guide=guides.get(name, scene[name].guide),
                                  shading=shading.get(name,scene[name].shading),
                                  origin=origins.get(name,scene[name].origin),
                                  style=styles.get(name,scene[name].style),**attrs.get(name,{}))
        self.remember(rev, scene)
        return scene

    def remember(self, rev, scene):
        self.cache[rev] = scene
        if len(self.cache) > 6:
            self.cache.pop(next(k for k in self.cache if k != 0))

    def save(self, base, scene, info, activate=False):
        original = self.scene(base)
        changes = []
        for name, part in scene.items():
            if original[name] is part:
                continue
            indices = np.flatnonzero((original[name].v != part.v).any(axis=1))
            data = {}
            for key in ("art","skin"):
                raw=getattr(part,key)
                if raw is not None and not np.array_equal(raw,getattr(original[name],key)):
                    data[key]=raw
            if part.style != original[name].style:
                data["style"] = np.array(encode(part.style))
            if part.origin != original[name].origin:
                data["origin"] = np.array(encode(part.origin))
            if part.guide is not None and not np.array_equal(part.guide, original[name].guide):
                data["guide"] = part.guide
            if not np.array_equal(part.shading,original[name].shading):
                data["shading"] = part.shading if part.shading is not None else np.empty(0)
            if len(indices) or data:
                changes.append((name, store(indices=indices, values=part.v[indices], **data)))
        require(changes, "造型和样式均未改变", "unchanged")
        info["parts"] = [n for n, _ in changes]
        with self.write() as db:
            if activate:
                self.expect(base)
            rev = db.execute("INSERT INTO versions(parent,info) VALUES(?,?)", (base, encode(info))).lastrowid
            db.executemany("INSERT INTO patches VALUES(?,?,?)", [(rev, n, d) for n, d in changes])
            if activate:
                db.execute("INSERT INTO commits(rev) VALUES(?)", (rev,))
        self.remember(rev, scene)
        return dict(rev=rev, base=base, head=self.head, parts=info["parts"],
                    patch_bytes=sum(len(d) for _, d in changes))

    def expect(self, revision):
        current = self.head
        require(type(revision) is int and current == revision, "当前版本已变化，请读取最新版本",
                "stale", head=current, expected=revision)

    def propose(self, base, edits, label=""):
        scene, results = edit_scene(self.scene(base), edits)
        reads = dependencies(self.scene(base), edits)
        info = dict(op="propose", label=label, edits=edits, reads=reads)
        return dict(**self.save(base, scene, info), edits=results)

    def merge(self, left, right, label=""):
        a, ours = self.version(left)
        b, theirs = self.version(right)
        require(a is not None and a == b and left != right, "只合并不同的同基线提案", "not_siblings")
        require(ours["op"] != "restore" and theirs["op"] != "restore", "恢复操作不可合并")
        x, y = set(ours["parts"]), set(theirs["parts"])
        conflicts = (x & y) | (x & set(theirs["reads"])) | (y & set(ours["reads"]))
        require(not conflicts, "修改同一部件或接触依赖，请重新求解", "conflict", parts=sorted(conflicts))
        source = self.scene(right)
        result = {**self.scene(left), **{n: source[n] for n in y}}
        info = dict(op="merge", label=label, parents=[left, right],
                    reads=sorted(set(ours["reads"]+theirs["reads"])))
        return self.save(a, result, info)

    def apply(self, rev, expected):
        with self.write() as db:
            self.expect(expected)
            base, _ = self.version(rev)
            require(base == expected, "提案基线和当前版本不同", "stale", base=base, head=expected)
            db.execute("INSERT INTO commits(rev) VALUES(?)", (rev,))
        return dict(head=rev, previous=expected)

    def restore(self, rev, expected):
        self.expect(expected)
        return self.save(expected, self.scene(rev), dict(op="restore", source=rev), activate=True)

    def diff(self, base, rev):
        before, after = self.scene(base), self.scene(rev)
        changes = [compare(part, after[n]) for n, part in before.items() if part is not after[n]]
        return dict(base=base, rev=rev, changes=[r for r in changes if r["moved"]],
                    styles=[k for k in before if before[k].style != after[k].style],
                    weights=[k for k in before if not np.array_equal(before[k].skin,after[k].skin)],
                    paint=[k for k in before if not np.array_equal(before[k].art,after[k].art)],
                    normals=[k for k in before if before[k] is not after[k] and
                             not np.array_equal(before[k].shading,after[k].shading)])

    def history(self):
        db = self.connect()
        versions = [dict(rev=r, base=b, **json.loads(s)) for r, b, s in
                    db.execute("SELECT id,parent,info FROM versions ORDER BY id")]
        return dict(head=self.head, versions=versions,
                    commits=[r[0] for r in db.execute("SELECT rev FROM commits ORDER BY seq")])
