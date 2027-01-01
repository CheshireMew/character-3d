"""SQLite storage for Form3D scenes, ordered versions and activation history."""
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import re
import sqlite3

from .serialization import encode, store, unpack
from .validation import require


@contextmanager
def snapshot(path, *, timeout=5.0):
    """Read metadata consistently across queries without loading the geometry engine."""
    connection = sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True, timeout=timeout)
    try:
        connection.execute("BEGIN")
        yield connection
    finally:
        connection.close()


def current_revision(db):
    return db.execute("SELECT rev FROM commits ORDER BY seq DESC LIMIT 1").fetchone()[0]


def file_revision(path, rev=None):
    with snapshot(path) as db:
        head = current_revision(db)
        if rev is not None and not db.execute("SELECT 1 FROM versions WHERE id=?", (rev,)).fetchone():
            raise ValueError("找不到 Form3D 工程版本")
        return head


def current_info(path, *, timeout=5.0):
    with snapshot(path, timeout=timeout) as db:
        row = db.execute(
            "SELECT id,info FROM versions WHERE id=(SELECT rev FROM commits ORDER BY seq DESC LIMIT 1)"
        ).fetchone()
        return (row[0], json.loads(row[1])) if row else (None, {})


def part_origins(db):
    return {name: json.loads(spec)["origin"] for name, spec in db.execute("SELECT name,spec FROM parts")}


def project_file(home, name):
    require(
        isinstance(name, str)
        and re.fullmatch(r"[\w \-]{1,64}", name)
        and name.strip() == name
        and not Path(name + ".f3d").is_reserved(),
        "工程名请用 1 到 64 个中文、字母、数字、空格、短横线或下划线",
    )
    return Path(home) / (name + ".f3d")


def pack_part(part):
    meta = dict(color=part.color, locked=part.locked, origin=part.origin, style=part.style)
    arrays = {k: getattr(part,k) for k in ("v","f","art","skin","source_ids","guide","shading",
                                           "morphs","corners","texture")
              if getattr(part,k) is not None}
    return encode(meta), arrays


def scene_patches(original, scene):
    """Encode changed channels only unless a part needs a complete new mesh."""
    import numpy as np
    from .topology import same_topology

    changes = [(name, store(removed=True)) for name in original if name not in scene]
    for name, part in scene.items():
        if original.get(name) is part:
            continue
        if (name not in original or not same_topology(original[name],part)
                or part.color != original[name].color or part.locked != original[name].locked
                or not np.array_equal(part.corners,original[name].corners)
                or not np.array_equal(part.texture,original[name].texture)
                or not np.array_equal(part.source_ids,original[name].source_ids)):
            meta, arrays = pack_part(part)
            changes.append((name,store(part=np.array(meta),**arrays)))
            continue
        indices = np.flatnonzero((original[name].v != part.v).any(axis=1))
        data = {}
        for key in ("art","skin","guide","shading","morphs"):
            raw=getattr(part,key)
            if not np.array_equal(raw,getattr(original[name],key)):
                data[key]=raw if raw is not None else np.empty(0)
        if part.style != original[name].style:
            data["style"] = np.array(encode(part.style))
        if part.origin != original[name].origin:
            data["origin"] = np.array(encode(part.origin))
        if len(indices) or data:
            changes.append((name, store(indices=indices, values=part.v[indices], **data)))
    return changes


class ProjectStore:
    def __init__(self, path):
        self.path = str(path)
        self.db = None
        self.cache = OrderedDict()

    def save_copy(self, path):
        source = self.connect()
        with Path(path).open("xb"):
            pass
        dest = sqlite3.connect(path)
        try:
            source.backup(dest)
        finally:
            dest.close()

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
            require(create or self.path != ":memory:", "工程不存在，请先 create", "not_found")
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

    @staticmethod
    def initialize(db, parts):
        db.execute("CREATE TABLE parts (name TEXT PRIMARY KEY, spec TEXT, mesh BLOB)")
        db.execute("CREATE TABLE versions (id INTEGER PRIMARY KEY, parent INTEGER, info TEXT)")
        db.execute("CREATE TABLE patches (id INTEGER, name TEXT, data BLOB, PRIMARY KEY(id,name))")
        db.execute("CREATE TABLE commits (seq INTEGER PRIMARY KEY, rev INTEGER)")
        db.execute("PRAGMA user_version=1")
        for name, part in parts.items():
            spec, arrays = pack_part(part)
            db.execute("INSERT INTO parts VALUES(?,?,?)", (name, spec, store(**arrays)))

    @staticmethod
    def append(db, parent, info, changes):
        rev = db.execute("INSERT INTO versions(parent,info) VALUES(?,?)", (parent, encode(info))).lastrowid
        db.executemany("INSERT INTO patches VALUES(?,?,?)", [(rev, name, data) for name, data in changes])
        return rev

    @staticmethod
    def create_root(db, design):
        db.execute("INSERT INTO versions VALUES(0,NULL,?)", (encode(dict(op="create", design=design)),))

    @staticmethod
    def activate(db, rev, on_activate):
        db.execute("INSERT INTO commits(rev) VALUES(?)", (rev,))
        if on_activate:
            on_activate(db, rev)

    @staticmethod
    def next_revision(db):
        # Only inside BEGIN IMMEDIATE, before inheriting structural anchors.
        return db.execute("SELECT MAX(id)+1 FROM versions").fetchone()[0]

    @property
    def head(self):
        return current_revision(self.connect())

    def expect(self, revision):
        current = self.head
        require(type(revision) is int and current == revision, "当前版本已变化，请读取最新版本",
                "stale", head=current, expected=revision)

    def version(self, rev):
        require(type(rev) is int and rev >= 0, "版本需为非负整数")
        row = self.connect().execute("SELECT parent,info FROM versions WHERE id=?", (rev,)).fetchone()
        require(row, f"不存在版本 {rev}", "revision")
        return row[0], json.loads(row[1])

    def design(self, rev):
        while rev is not None:
            rev, info = self.version(rev)
            if "design" in info:
                return info["design"]
        return {}

    def scene(self, rev):
        from .geometry import Part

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
        # Compact vertex patches between structural changes. A recipe may also
        # add a lock, remove it, or rebuild its cross-sections at a different size.
        pending = {}
        for v in reversed(chain):
            for name, data in db.execute("SELECT name,data FROM patches WHERE id=?", (v,)):
                patch = unpack(data)
                if "removed" in patch or "part" in patch:
                    pending.pop(name,None)
                    if "removed" in patch:
                        scene.pop(name)
                    else:
                        meta = json.loads(str(patch.pop("part")))
                        scene[name] = Part(name, **meta, **patch)
                    continue
                if name not in pending:
                    pending[name] = dict(v=scene[name].v.copy())
                attrs = pending[name]
                attrs["v"][patch["indices"]] = patch["values"]
                for key in ("origin","style"):
                    if key in patch:
                        attrs[key] = json.loads(str(patch[key]))
                for key in ("guide","art","skin","shading","morphs"):
                    if key in patch:
                        attrs[key] = patch[key] if patch[key].size else None
        for name, attrs in pending.items():
            scene[name] = replace(scene[name], **attrs)
        self.remember(rev, scene)
        return scene

    def remember(self, rev, scene):
        self.cache[rev] = scene
        if len(self.cache) > 6:
            self.cache.pop(next(k for k in self.cache if k != 0))

    def version_count(self):
        return self.connect().execute("SELECT count(*) FROM versions").fetchone()[0]

    def iter_versions(self, *, newest_first=True, limit=-1, offset=0):
        order = "DESC" if newest_first else "ASC"
        rows = self.connect().execute(
            f"SELECT id,parent,info FROM versions ORDER BY id {order} LIMIT ? OFFSET ?", (limit, offset)
        )
        for rev, parent, raw in rows:
            yield rev, parent, json.loads(raw)

    def history(self):
        versions = [dict(rev=rev, base=parent, **info)
                    for rev, parent, info in self.iter_versions(newest_first=False)]
        commits = self.connect().execute("SELECT rev FROM commits ORDER BY seq")
        return dict(head=self.head, versions=versions, commits=[row[0] for row in commits])
