"""Prepare and validate the same scene for a preview and a later commit."""
from .part_changes import enforce
from .topology import same_topology
from .validation import require


class PreparedRevision:
    """Keep the checked scene and the associated metadata together until commit."""

    def __init__(self, project, base, scene, info, *, released=()):
        self.project = project
        self.base = base
        self.info = info
        self.scene = project.check_scene(base, scene, info, released=released)

    def commit(self, *, activate=False):
        return self.project._commit(self.base, self.scene, self.info, activate)


def check_scene(project, base, scene, info, *, released=()):
    from .modeling import prepare_revision
    original = project.scene(base)
    previous = project.design(base)
    scene = prepare_revision(project, base, scene, info)
    for name, part in scene.items():
        stack = (part.origin or {}).get("_surface_stack")
        if stack:
            other = (stack["mirror"] or {}).get("part", name)
            if original.get(name) is not part or original.get(other) is not scene.get(other):
                from .surface_layers import consistent
                consistent(project.scene(stack["base"]),scene,name,stack)
    if info["op"] not in ("restore","hair_rebuild"):
        from .hair.surface_constraints import validate_edits
        scene=validate_edits(original,scene)
    design = info.get("design", previous)
    controls = project.version(base)[1].get("designer") or {}
    keep = set(controls.get("frozen", ())) - set(released)
    if keep:
        enforce(original, scene, previous, design, {"protect": sorted(keep)})
    missing = set((info.get("designer") or {}).get("frozen", ())) - scene.keys()
    require(not missing, "冻结的部件不存在", "mapping", parts=sorted(missing))
    if project.scope:
        enforce(original, scene, previous, design, project.scope)
        info["scope"] = project.scope
    if design:
        from .character import validate
        validate(scene, design)
        # A face interval or vertex landmark must never silently change meaning.
        for n in original.keys() & scene.keys():
            if info["op"]!="restore" and original[n] is not scene[n] and not same_topology(original[n],scene[n]):
                from .character import indexed
                prior=list(indexed(previous,n))
                stale=[k for k in indexed(design,n) if k in prior and
                       k not in info.get("rebound",[])]
                require(not stale,"拓扑已变化，请重新指定该部件的分区或控制点", "mapping", part=n, entries=stale)
    return scene


def guard_switch(project, rev, expected):
    # A candidate may predate the locks on the active version.
    if project.version(expected)[1].get("designer"):
        from .designer_controls import guard_restore
        guard_restore(project, rev, expected)


def prepare_designer(project, sql, base, info, saved, design_changed, storage):
    """Persist any inherited controls and referenced images in the revision transaction."""
    if saved and info["op"] not in ("designer", "restore"):
        from .designer_revision import inherit

        revision = storage.next_revision(sql)
        info["designer"] = inherit(project, base, info, saved, revision, design_changed)
    if "recipe" not in (info.get("designer") or {}):
        return ()
    from .designer_assets import persist

    info["designer"] = dict(info["designer"])
    return persist(project, sql, info["designer"])
