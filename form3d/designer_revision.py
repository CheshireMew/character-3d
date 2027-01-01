"""Keep structural work separate from the absolute Designer parameter stack."""
from dataclasses import fields, replace

import numpy as np

from .geometry import Part
from .validation import require
from .part_changes import changed_channels
from .topology import same_topology


MISSING = object()


def _same(a, b):
    if a is b:
        return True
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return np.array_equal(a, b)
    return a == b


def _merge(old, structural, proposed, path):
    if _same(old, structural):
        return proposed
    if _same(old, proposed) or _same(structural, proposed):
        return structural
    if all(isinstance(value, dict) or value is MISSING for value in (old, structural, proposed)):
        # Reset can remove the entire Designer poses group. Preserve any extra
        # entries the structural editor added to that same group.
        original = {} if old is MISSING else old
        structural = {} if structural is MISSING else structural
        proposed = {} if proposed is MISSING else proposed
        out = {}
        for key in dict.fromkeys((*structural, *proposed)):
            value = _merge(original.get(key, MISSING), structural.get(key, MISSING),
                           proposed.get(key, MISSING), path + "/" + key)
            if value is not MISSING:
                out[key] = value
        return out
    require(False, "结构修改和造型调整发生冲突，请先协调该项", "conflict", channel=path)


def _part(name, old, structural, proposed):
    if not changed_channels(old, proposed, {}, {}, name):
        return structural
    if not changed_channels(old, structural, {}, {}, name):
        return proposed
    if not changed_channels(structural, proposed, {}, {}, name):
        return structural
    require(old and structural and proposed and same_topology(old, structural)
            and same_topology(old, proposed), "结构和造型同时改变了部件或拓扑，请先重新绑定",
            "conflict", part=name)
    updates = {}
    for field in fields(Part):
        key = field.name
        a, b, c = (getattr(p, key) for p in (old, structural, proposed))
        if key == "v" and not _same(a, b) and not _same(a, c):
            # Carry the artist's displacement once, independent of edit order.
            updates[key] = b + (c - a)
        else:
            updates[key] = _merge(a, b, c, name + "/" + key)
    return replace(proposed, **updates)


def _groups(state):
    """Parts sharing a binding must have the same captured rest pose."""
    for key, link in state["links"].items():
        yield ("link", key), (link, {link["parent"], link["part"]})
    for key, entry in state["recipes"].items():
        if entry.get("kind") == "drape":
            parts = {p["part"] for p in entry["panels"]}
            parts.update(entry.get("supports", ()))
            parts.update(k for pair in entry.get("prevent_new", ()) for k in pair)
            yield ("drape", key), (entry, parts)


def inherit(db, base, info, saved, revision, design_changed):
    """Capture only edited parts and dependencies, never rebind unrelated links."""
    from .model_state import state_at

    controls = dict(saved)
    if "base" not in saved:
        return controls
    if design_changed:
        controls["design_anchor"] = revision
    touched = set(info["parts"])
    # New structural objects become paintable inputs. Keep their first mesh
    # separate from later captures, which can already contain authored paint.
    added = touched - db.scene(base).keys() - db.scene(saved["base"]).keys()
    if added:
        sources = dict(saved.get("sources", {}))
        sources.update(dict.fromkeys(sorted(added), revision))
        controls["sources"] = sources
    if touched or "modeling" in info:
        previous = state_at(db, base)
        before = dict(_groups(previous))
        after = dict(_groups(info.get("modeling", previous)))
        # Even a fixed attachment with zero initial displacement changes its
        # binding. Detaching must also keep the last visible world position.
        for groups in (before, after):
            for key, (_, parts) in groups.items():
                if before.get(key) != after.get(key):
                    touched.update(parts)
        pending = [parts for _, parts in after.values()]
        while pending:
            count = len(touched)
            for parts in pending:
                if parts & touched:
                    touched.update(parts)
            if len(touched) == count:
                break
            pending = [parts for parts in pending if not parts <= touched]
    if touched:
        anchors = dict(saved.get("anchors", {}))
        anchors.update(dict.fromkeys(sorted(touched), revision))
        controls["anchors"] = anchors
    return controls


def _by_revision(controls):
    grouped = {}
    for name, rev in controls.get("anchors", {}).items():
        grouped.setdefault(rev, []).append(name)
    return grouped


def rest_scene(db, controls):
    scene = dict(db.scene(controls["base"]))
    for rev, names in _by_revision(controls).items():
        actual = db.scene(rev)
        for name in names:
            if name in actual:
                scene[name] = actual[name]
            else:
                scene.pop(name, None)
    return scene


def _inputs(db, controls):
    base = controls["base"]
    mesh, design = db.scene(base), db.design(base)
    if controls.get("sources"):
        mesh = dict(mesh)
        for name, rev in controls["sources"].items():
            mesh[name] = db.scene(rev)[name]
    anchor = controls.get("design_anchor")
    if anchor is not None:
        # Designer motion may reference poses or expressions created by a
        # structural step. Never pre-populate names owned by Designer itself.
        saved = db.version(anchor)[1]["designer"]
        authored = saved["recipe"].get("motion", {})
        actual = db.design(anchor)
        design = dict(design)
        for section in ("poses", "expressions"):
            rows = actual.get(section, {})
            added = rows.keys() - authored.get(section, {}).keys() - design.get(section, {}).keys()
            if added:
                design[section] = {**design.get(section, {}), **{k: rows[k] for k in rows if k in added}}
    return mesh, design


def rebuild(db, current, result, cache):
    from .designer_recipe import rebuild as evaluate
    from .designer_assets import convert

    def materials(spec):
        return convert(db, {"materials": spec}, compact=False)["materials"]

    def render(mesh, design, values, recipe, cache=None):
        return evaluate(mesh, design, values, recipe, cache, resolve_materials=materials)

    if cache is not None and cache.get("sources") != current.get("sources"):
        cache.clear()
        cache["sources"] = current.get("sources")
    scene, design = render(*_inputs(db, current), result["values"], result["recipe"], cache)
    grouped = _by_revision(current)
    design_anchor = current.get("design_anchor")
    if design_anchor is not None:
        grouped.setdefault(design_anchor, [])
    if not grouped:
        return scene, design
    # The workspace retains just the affected parts of each nominal render.
    # An unrelated structural edit must not reset the rest pose of a fitted mesh.
    merged = dict(scene)
    previous = cache.get("anchors", {}) if cache is not None else {}
    references = {}
    for rev, names in grouped.items():
        reference = previous.get(rev)
        if reference is None or set(reference[0]) != set(names):
            saved = db.version(rev)[1]["designer"]
            old, old_design = render(*_inputs(db, saved), saved["values"], saved["recipe"])
            reference = ({n: old.get(n) for n in names}, old_design)
        references[rev] = reference
        old, old_design = reference
        actual = db.scene(rev)
        for name in names:
            part = _part(name, old[name], actual.get(name), scene.get(name))
            if part is None:
                merged.pop(name, None)
            else:
                merged[name] = part
        if rev == design_anchor:
            design = _merge(old_design, db.design(rev), design, "design")
    if cache is not None:
        cache["anchors"] = references
    return merged, design
