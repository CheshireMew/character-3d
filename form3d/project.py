"""Public project operations on immutable scenes and versioned edits."""
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import model_state, project_releases, project_revision
from .editing import compare, dependencies, edit_scene
from .part_changes import changed_channels, enforce
from .project_storage import ProjectStore, pack_part as pack_part, scene_patches
from .serialization import encode as encode, store as store, unpack as unpack
from .sources import build
from .topology import same_topology
from .validation import require


class Project:
    def __init__(self, path):
        self._storage = ProjectStore(path)
        self.scope = None
        self.on_activate = None
        self.pending_images = {}

    @property
    def path(self):
        return self._storage.path

    @property
    def db(self):
        return self._storage.db

    @property
    def cache(self):
        return self._storage.cache

    @property
    def head(self):
        return self._storage.head

    def connect(self, create=False):
        return self._storage.connect(create)

    def write(self, create=False):
        return self._storage.write(create)

    def save_copy(self, path):
        self._storage.save_copy(path)

    def close(self):
        self._storage.close()
        self.pending_images.clear()

    def version(self, rev):
        return self._storage.version(rev)

    def version_count(self):
        return self._storage.version_count()

    def iter_versions(self, *, newest_first=True, limit=-1, offset=0):
        return self._storage.iter_versions(newest_first=newest_first, limit=limit, offset=offset)

    def history(self):
        return self._storage.history()

    def scene(self, rev):
        return self._storage.scene(rev)

    def remember(self, rev, scene):
        self._storage.remember(rev, scene)

    def design(self, rev):
        return self._storage.design(rev)

    def record_release(self, result):
        return project_releases.record_release(self, result)

    def releases(self, rev, *, release_id=None):
        return project_releases.releases(self, rev, release_id=release_id)

    def visual(self,rev):
        from .character_materials import painted
        return painted(self.scene(rev),self.design(rev))

    @contextmanager
    def limit_changes(self, request):
        """A scope lasts through one command, including automatic proposals made by build."""
        previous = self.scope
        self.scope = {k: request[k] for k in ("editable", "protect") if k in request}
        try:
            yield
        finally:
            self.scope = previous

    def create(self, sources, rig=None, chains=None, design=None, *, procedural=False):
        require(self.db is None and (self.path == ":memory:" or not Path(self.path).exists()),
                "工程已存在，请另选文件名", "exists")
        parts = {} if procedural and sources==[] and not rig and not chains else build(sources, rig, chains)
        from .character import prepare
        from .character import infer
        spec0 = prepare(parts, {} if design is None else design, infer(parts))
        if self.scope:
            from .part_changes import validate_scope
            validate_scope(parts, spec0, self.scope)
        with self.write(create=True) as db:
            self._storage.initialize(db, parts)
            for row in sources:
                if row["kind"]=="snapshot":
                    from .follow import import_samples
                    import_samples(db,parts,row["path"])
            self._storage.create_root(db, spec0)
            self._storage.activate(db, 0, self.on_activate)
        self.cache[0] = parts
        result = dict(head=0, parts=len(parts), vertices=sum(len(p.v) for p in parts.values()),
                      triangles=sum(len(p.f) for p in parts.values()))
        if any((p.origin or {}).get("kind") == "base" for p in parts.values()):
            from .bases import summary
            result["reuse"] = summary(parts, spec0)
        return result

    def check_scene(self, base, scene, info, *, released=()):
        return project_revision.check_scene(self, base, scene, info, released=released)

    def prepare_revision(self, base, scene, info, *, released=()):
        return project_revision.PreparedRevision(self, base, scene, info, released=released)

    def save(self, base, scene, info, activate=False):
        return self.prepare_revision(base, scene, info).commit(activate=activate)

    def _commit(self, base, scene, info, activate=False):
        changes = scene_patches(self.scene(base), scene)
        design_changed = "design" in info and info["design"] != self.design(base)
        saved = self.version(base)[1].get("designer")
        # A lock-only revision changes controls without duplicating geometry.
        controls_changed = "designer" in info and info["designer"] != saved
        require(changes or design_changed or controls_changed or "modeling" in info,
                "造型和样式均未改变", "unchanged")
        info["parts"] = [name for name, _ in changes]
        with self.write() as sql:
            if activate:
                self.expect(base)
            refs = project_revision.prepare_designer(self, sql, base, info, saved, design_changed, self._storage)
            rev = self._storage.append(sql, base, info, changes)
            if activate:
                self._storage.activate(sql, rev, self.on_activate)
        for ref in refs:
            self.pending_images.pop(ref, None)
        self.remember(rev, scene)
        return dict(rev=rev, base=base, head=self.head, parts=info["parts"],
                    patch_bytes=sum(len(d) for _, d in changes))

    def expect(self, revision):
        self._storage.expect(revision)

    def propose(self, base, edits, label="", design=None, *, activate=False):
        require(edits or design is not None, "至少指定一项修改")
        start = self.scene(base)
        constraints = self.design(base)
        if design and any(e.get("op")=="section_fit" for e in edits):
            from .character import prepare
            constraints = prepare(start,design,constraints)
        scene, results = edit_scene(start, edits, constraints) if edits else (start, [])
        reads = dependencies(self.scene(base), edits)
        info = dict(op="propose", label=label, edits=edits, reads=reads)
        for edit in edits:
            if edit["op"]=="anatomy" and "_finger_bones" in scene[edit["part"]].origin:
                from .anatomy import gestures
                n=edit["part"]
                old=gestures(self.scene(base)[n])
                update={k:v for k,v in gestures(scene[n]).items()
                        if self.design(base).get("poses",{}).get(k)==old[k] and v!=old[k]}
                if update:
                    design=dict(design or {},poses={**update,**(design or {}).get("poses",{})})
        if design is not None:
            from .character import prepare
            info["design"] = prepare(scene, design, self.design(base))
            info["rebound"]=[[section,k] for section,rules in design.items() for k in rules]
        return dict(**self.save(base, scene, info, activate=activate), edits=results)

    def merge(self, left, right, label=""):
        a, ours = self.version(left)
        b, theirs = self.version(right)
        require(a is not None and a == b and left != right, "只合并不同的同基线提案", "not_siblings")
        require(ours["op"] != "restore" and theirs["op"] != "restore", "恢复操作不可合并")
        x, y = set(ours["parts"]), set(theirs["parts"])
        require(not ("design" in ours and "design" in theirs and ours["design"] != theirs["design"]),
                "两项提案修改了不同的角色资料，请先统一对应关系", "conflict")
        conflicts = (x & y) | (x & set(theirs.get("reads",[]))) | (y & set(ours.get("reads",[])))
        require(not conflicts, "修改同一部件或接触依赖，请重新求解", "conflict", parts=sorted(conflicts))
        source = self.scene(right)
        result = dict(self.scene(left))
        for name in theirs["parts"]:
            if name in source:
                result[name] = source[name]
            else:
                result.pop(name,None)
        info = dict(op="merge", label=label, parents=[left, right],
                    reads=sorted(set(ours.get("reads",[])+theirs.get("reads",[]))))
        model_state.merge_state(self, a, ours, theirs, info)
        for change in (ours, theirs):
            if "design" in change:
                info["design"] = change["design"]
                info.setdefault("rebound",[]).extend(change.get("rebound",[]))
        return self.save(a, result, info)

    def apply(self, rev, expected):
        with self.write() as db:
            self.expect(expected)
            base, _ = self.version(rev)
            require(base == expected, "提案基线和当前版本不同", "stale", base=base, head=expected)
            project_revision.guard_switch(self, rev, expected)
            if self.scope and self.version(rev)[1].get("scope") != self.scope:
                enforce(self.scene(base), self.scene(rev), self.design(base), self.design(rev), self.scope)
            self._storage.activate(db, rev, self.on_activate)
        return dict(head=rev, previous=expected)

    def restore(self, rev, expected):
        self.expect(expected)
        project_revision.guard_switch(self, rev, expected)
        info = dict(op="restore", source=rev, design=self.design(rev))
        model_state.restore_state(self, expected, rev, info)
        controls = self.version(rev)[1].get("designer")
        if controls is not None or self.version(expected)[1].get("designer") is not None:
            info["designer"] = controls
        return self.save(expected, self.scene(rev), info, activate=True)

    def diff(self, base, rev):
        before, after = self.scene(base), self.scene(rev)
        shared = [k for k in before if k in after]
        rebuilt = {k for k in shared if not same_topology(before[k],after[k])}
        changes = [compare(before[k],after[k]) for k in shared
                   if k not in rebuilt and before[k] is not after[k]]
        old,new=self.design(base),self.design(rev)
        surfaces={}
        for k in sorted(old.get("materials",{}).keys() | new.get("materials",{}).keys()):
            a,b=(d.get("materials",{}).get(k,{}) for d in (old,new))
            changed=sorted(field for field in a.keys()|b.keys() if a.get(field)!=b.get(field))
            if changed:
                surfaces[k]=changed
        channels = {}
        for name in sorted(before.keys() | after.keys()):
            changed = changed_channels(before.get(name), after.get(name), old, new, name)
            if changed:
                channels[name] = changed
        return dict(base=base, rev=rev, design_changed=old!=new,materials=surfaces,channels=channels,
                    changes=[r for r in changes if r["moved"]],
                    added=sorted(after.keys()-before.keys()), removed=sorted(before.keys()-after.keys()),
                    rebuilt=sorted(rebuilt),
                    styles=[k for k in shared if before[k].style != after[k].style],
                    weights=[k for k in shared if not np.array_equal(before[k].skin,after[k].skin)],
                    morphs=[k for k in shared if not np.array_equal(before[k].morphs,after[k].morphs)],
                    area_guards=[k for k in shared if (before[k].origin or {}).get("_area")!=(after[k].origin or {}).get("_area")],
                    paint=[k for k in shared if not np.array_equal(before[k].art,after[k].art)],
                    normals=[k for k in shared if before[k] is not after[k] and
                             not np.array_equal(before[k].shading,after[k].shading)])
