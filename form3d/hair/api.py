"""Shared hair engine for Form3D scenes and existing versioned designs."""

import argparse

from functools import partial
from pathlib import Path

from ..blender_process import blender_path
from ..validation import fields, require
from . import cli
from .cli import leaf
from .inputs import BLENDER_ACTIONS as BLENDER_ACTIONS, SOURCE_FIELDS as SOURCE_FIELDS, DOCUMENT_FIELDS, _definition as _definition, _ARGS as _ARGS, _value as _value, arguments, legacy_home, source as source

# Native queries use the same revisions as inspect, render, hair_edit and apply.
# Keep the mesh comparison hair_audit separate from Blender's triangle audit.
SCENE_ACTIONS = {
    "hair_inspect": "inspect",
    "hair_check": "check",
    "hair_sheet": "sheet",
    "hair_probe": "probe",
    "hair_build": "build",
    "hair_preview": "preview",
    "hair_blender_audit": "audit",
}


MODIFY = {"hair_recipe": "edit", "hair_solve": "solve", "hair_fit_head": "fit-head"}
ASSETS = {
    "hair_analyze_head": "analyze-head",
    "hair_trace": "trace-reference",
    "hair_atlas": "atlas",
}


COMMANDS = {
    op: "rev collection "
    + " ".join(
        key for key in DOCUMENT_FIELDS[action] if key not in ("revision", "plan")
    )
    for op, action in SCENE_ACTIONS.items()
}
for op, action in MODIFY.items():
    COMMANDS[op] = "base label collection " + " ".join(
        k for k in DOCUMENT_FIELDS[action] if k not in ("revision", "plan")
    )
for op, action in ASSETS.items():
    COMMANDS[op] = " ".join(DOCUMENT_FIELDS[action])
COMMANDS["hair_add"] = "base source label"
COMMANDS["hair_bind"] = " ".join(DOCUMENT_FIELDS["bind"])
COMMANDS["hair"] = "action project design collection " + " ".join(
    sorted({field for row in DOCUMENT_FIELDS.values() for field in row})
)


def document_request(argv):
    """Accept the existing project/action spelling on the Form3D command line."""
    parser = argparse.ArgumentParser(
        prog="form3d hair",
        description="Form3D 发型模块。--db 指定工程，旧发型项目名仅用于读取。",
    )
    parser.add_argument("project", nargs="?", type=leaf, help="项目名")
    parser.add_argument("--db", default=":memory:", help="Form3D 工程")
    parser.add_argument("--collection", help="工程中的发型集合")
    parser.add_argument("--blender", help="Blender 可执行文件")
    cli.arguments(parser)
    values = vars(parser.parse_args(argv))
    if "design" in values and not values.get("project") and values["design"] == "main":
        values.pop("design")
    return values.pop("db"), {
        "op": "hair",
        **{
            k: v
            for k, v in values.items()
            if v is not None and v is not False and v != []
        },
    }


def scene_action(db, q):
    from .engine import Design
    from .collections import collection, styled

    action = SCENE_ACTIONS[q["op"]]
    args = arguments(
        action,
        {k: v for k, v in q.items() if k not in ("op", "rev", "collection", "blender")},
        scene=True,
    )
    rev = q.get("rev", db.head)
    parts, spec = collection(db.scene(rev), q.get("collection"))
    model = Design(styled(parts, db.scene(0), spec))
    independent = next(iter(parts.values())).origin.get("independent", False)
    args.design = next(iter(parts.values())).origin["collection"]
    names = {part.origin["lock"] for part in parts.values()}
    if args.lock:
        require(args.lock in names, "未在当前工程导入指定发束", lock=args.lock)
    if args.only:
        require(set(args.only) <= names, "only 包含未在当前工程导入的发束")
    partial_design = names != model.locks.keys()
    if (
        partial_design
        and action in ("build", "preview", "probe", "audit")
        and not args.only
    ):
        args.only = sorted(names)
    result = cli.evaluate(
        model, args, partial(blender_path, q), rev, folder=Path.cwd(), home=Path.cwd()
    )
    if partial_design:
        # Rules and parent links can refer to unimported strands.
        result.update(imported=sorted(names), check_scope="full_design")
    if independent:
        result["independent_source"] = True
    return dict(rev=rev, collection=args.design, **result)


def propose(db, q):
    """Run recipe edits, binding solves and fitting against the actual scene."""
    from .engine import Design
    from .collections import collection, styled

    action = MODIFY[q["op"]]
    base = q["base"]
    current = db.scene(base)
    before, spec = collection(current, q.get("collection"))
    require(not any(p.locked for p in before.values()), "发型已锁定", "locked")
    first = next(iter(before.values()))
    cid = first.origin["collection"]
    original = styled(before, db.scene(0), spec)
    args = arguments(
        action,
        {
            k: v
            for k, v in q.items()
            if k not in ("op", "base", "label", "collection", "blender")
        },
    )
    args.design = cid
    result, fit = cli.revise(args, partial(blender_path, q), original, base)
    require(result is not None, "头模贴合仍有未解决的接触", "collision", fit=fit)
    model = Design(result)
    old = Design(original)
    names = None
    if set(old.locks) != {p.origin["lock"] for p in before.values()}:
        names = [p.origin["lock"] for p in before.values()]
        require(
            set(names) <= model.locks.keys(), "局部发型的配方修改不能移除已导入的发束"
        )
    saved = save_design(db, q, base, before, model, names)
    return dict(
        **saved,
        changed=model.changes_from(old),
        passed=True,
        **({"fit": fit} if fit else {}),
    )


def save_design(db, q, base, before, model, names=None):
    """Replace only this collection, preserving the rest of the character."""
    from dataclasses import replace

    import numpy as np

    from .collections import parts_from_design

    require(not any(p.locked for p in before.values()), "发型已锁定", "locked")
    current = db.scene(base)
    first = next(iter(before.values()))
    cid = first.origin["collection"]
    row = {"color": first.color, "independent": first.origin.get("independent", False)}
    if names is not None:
        row["only"] = names
    rest = {k: p for k, p in current.items() if k not in before}
    for p in parts_from_design(model, row, cid):
        require(p.name not in rest, "新发束与其他部件重名", part=p.name)
        prior = before.get(p.name)
        if prior is not None:
            if prior.skin is not None or prior.art is not None:
                require(
                    np.array_equal(prior.f, p.f) and prior.v.shape == p.v.shape,
                    "改变带蒙皮或绘制数据的发束拓扑需要重新绑定",
                    part=p.name,
                )
            p = replace(
                p, color=prior.color, style=prior.style, art=prior.art, skin=prior.skin
            )
        rest[p.name] = p
    require(
        all(k in rest or (p.skin is None and p.art is None) for k, p in before.items()),
        "不能直接去掉已有蒙皮或绘制数据的发束",
    )
    return db.save(
        base,
        rest,
        dict(
            op=q["op"], label=q.get("label", ""), reads=sorted(before), collection=cid
        ),
    )


def legacy(q, action):
    """Read old revision files without maintaining a parallel line of history."""
    from .engine import Design

    require(
        action in {*SCENE_ACTIONS.values(), "history"} and "collection" not in q,
        "旧项目只读。请在 create.sources 中指定旧项目，再对工程提案、应用或恢复。",
    )
    home = legacy_home(q)
    files = cli.versions(home)
    require(files, f"找不到原发型 {home}", "not_found")
    rev = q.get("revision", int(files[-1].stem[1:]))
    if action == "history":
        result = dict(
            versions=[
                {k: v for k, v in cli.payload(str(f)).items() if k != "spec"}
                for f in files
            ]
        )
    else:
        model = Design(cli.read_design(home, rev, q.get("plan")))
        args = arguments(
            action,
            {
                k: v
                for k, v in q.items()
                if k not in ("op", "project", "action", "blender")
            },
        )
        if args.out:
            args.out = leaf(args.out)
        result = cli.evaluate(
            model,
            args,
            partial(blender_path, q),
            rev,
            folder=home.parent.parent,
            home=home,
        )
        if action == "inspect":
            result["file"] = str(
                home / "plans" / (args.plan + ".json")
                if args.plan
                else home / f"r{rev:06d}.json"
            )
    return dict(action=action, revision=rev, design=home.name, result=result)


def alias(db, q):
    """Map the old action spelling onto the same engine, in the same Session."""
    action = q["action"]
    require(action in DOCUMENT_FIELDS, "未知发型操作，请用 schema 查看 hair.actions")
    fields(
        q, "op project design action collection " + " ".join(DOCUMENT_FIELDS[action])
    )
    if "project" in q and action not in ("schema", *ASSETS.values()):
        return legacy(q, action)
    require(
        "design" not in q or "project" in q,
        "design 仅用于指定旧项目，工程中请使用 collection",
    )
    args = {
        k: v for k, v in q.items() if k not in ("op", "action", "design", "project")
    }
    if "project" in q and "out" in args:
        args["out"] = str(legacy_home(q) / leaf(args["out"]))
    if action == "schema":
        result = cli.assets(arguments(action, {}), partial(blender_path, q))
        result.update(fields=DOCUMENT_FIELDS, scene=SCENE_ACTIONS, edits=MODIFY)
        return dict(action=action, result=result)
    if action in ("create", "bind"):
        require("collection" not in args, "创建时由首束名称确定发型集合")
        if action == "create":
            args.setdefault("recipe", {})
        else:
            require(
                "npz" in args or ("object" in args and "blend" in args),
                "绑定需要 npz 或 blend 和 object",
            )
        return db.create([dict(kind="hair", **args)])
    if action == "history":
        return db.history()
    if action in ("apply", "restore"):
        rev = args.get("to") if action == "restore" else args.get("plan")
        require(str(rev).isdecimal(), "请使用 Form3D 的提案或历史版本编号")
        return getattr(db, action)(int(rev), args["revision"])
    if action in SCENE_ACTIONS.values():
        if "revision" in args:
            args["rev"] = args.pop("revision")
        require("plan" not in args, "请使用 revision 指定工程提案编号")
    elif action in MODIFY.values():
        args["base"] = args.pop("revision")
        if "plan" in args:
            args["label"] = args.pop("plan")
    op = next(
        k for k, v in {**SCENE_ACTIONS, **MODIFY, **ASSETS}.items() if v == action
    )
    return run(db, dict(op=op, **args))


def run(db, q):
    op = q["op"]
    fields(q, "op " + COMMANDS[op])
    if op == "hair":
        return alias(db, q)
    if op in SCENE_ACTIONS:
        return scene_action(db, q)
    if op in MODIFY:
        return propose(db, q)
    if op == "hair_add":
        from ..sources import build

        base = q["base"]
        current = db.scene(base)
        row = dict({"kind": "hair"}, **q["source"])
        require(row["kind"] in ("hair", "hairlab"), "需要发型来源")
        added = build([row])
        require(not current.keys() & added.keys(), "发束名称与已有部件冲突")
        return db.save(
            base, {**current, **added}, dict(op=op, label=q.get("label", ""), reads=[])
        )
    if op == "hair_bind":
        return alias(db, dict(q, op="hair", action="bind"))
    args = arguments(
        ASSETS[op],
        {k: v for k, v in q.items() if k not in ("op", "blender")},
        scene=True,
    )
    return cli.assets(args, partial(blender_path, q))
