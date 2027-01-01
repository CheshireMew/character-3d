"""Parse inline and saved hair recipes independently of project command execution."""
import argparse
import math
from functools import partial
from pathlib import Path
from ..blender_process import blender_path
from ..validation import fields, require
from . import cli
from .cli import leaf


BLENDER_ACTIONS = {
    "analyze-head",
    "bind",
    "create",
    "fit-head",
    "edit",
    "probe",
    "preview",
    "audit",
    "build",
}


SOURCE_FIELDS = "kind recipe path project design revision plan only locked color head_from change blend head eye context blender lock npz object rows guide group radius independent"


DOCUMENT_FIELDS = {
    name: attr.split() + (["blender"] if name in BLENDER_ACTIONS else [])
    for name, attr in cli.ACTION_FIELDS.items()
}


def _definition():
    parser = argparse.ArgumentParser(add_help=False)
    cli.arguments(parser)
    return {arg.dest: arg for arg in parser._actions}


_ARGS = _definition()


def _value(field, value):
    """Validate JSON directly. No shell, argv conversion or parser exits."""
    name = field.dest
    if name in ("change", "recipe", "guide", "flow", "flank", "references") and isinstance(
        value, dict
    ):
        return cli.encode(value)
    if field.nargs == 0:
        require(type(value) is bool, f"{name} 需要布尔值")
        return value
    many = field.nargs is not None or name in ("eye", "context")
    if many:
        require(isinstance(value, list) and value, f"{name} 需要非空列表")
        if type(field.nargs) is int:
            require(len(value) == field.nargs, f"{name} 需要 {field.nargs} 个数值")
    for item in value if many else [value]:
        if field.type is int:
            require(type(item) is int, f"{name} 需要整数")
        elif field.type is float:
            require(
                type(item) in (int, float) and math.isfinite(item),
                f"{name} 需要有限数值",
            )
        else:
            require(isinstance(item, str) and item.strip(), f"{name} 需要非空字符串")
            if field.type is leaf:
                leaf(item)
        if field.choices:
            require(item in field.choices, f"{name} 需要以下选项之一 {field.choices}")
    return value


def arguments(action, values, *, scene=False):
    result = argparse.Namespace(**{k: f.default for k, f in _ARGS.items()})
    result.action = action
    for key, value in values.items():
        if key == "guide" and action == "bind":
            require(isinstance(value, str), "bind 的 guide 需要导向线对象名")
        if key == "out" and scene:
            require(isinstance(value, str) and value.strip(), "out 需要文件路径")
            result.out = str(Path(value).resolve())
        else:
            setattr(result, key, _value(_ARGS[key], value))
    cli.options(result)
    return result


def legacy_home(row):
    return cli.WORK / leaf(row["project"]) / "hair" / leaf(row.get("design", "main"))


def source(row):
    """Resolve a recipe or a named revision before Form3D creates any parts."""
    from .engine import document, edit_recipe, merge
    from .recipes import DEFAULTS

    def read(value):
        obj = value if isinstance(value, dict) else cli.payload(str(value))
        if independent:
            require("spec" not in obj, "独立发型不能导入历史修订，请直接提供配方")
        return obj.get("spec", obj)

    fields(row, SOURCE_FIELDS)
    independent = row.get("independent", False)
    require(type(independent) is bool, "independent 需要布尔值")
    if independent:
        # Reject legacy designs before reading their files or starting Blender.
        require("recipe" in row and not set(row).intersection(
            ("path","project","design","revision","plan","head_from","blend","npz","object")),
            "独立发型只接受新配方 recipe，不读取旧工程、绑定或头发数据")
    if "independent" in row:
        row = {k: v for k, v in row.items() if k != "independent"}
    inputs = [k for k in ("path", "recipe", "project") if k in row]
    if "project" in row:
        require(len(inputs) == 1, "请选择项目、配方或文件中的一种来源")
        fields(
            row, "kind project design revision plan only color locked change head_from"
        )
        spec = cli.read_design(legacy_home(row), row.get("revision"), row.get("plan"))
    elif "npz" in row or "object" in row or "blend" in row:
        action = (
            "bind" if "npz" in row or "object" in row or "lock" in row else "create"
        )
        fields(
            row,
            "kind only locked color change head_from "
            + " ".join(DOCUMENT_FIELDS[action]),
        )
        args = arguments(
            action, {k: row[k] for k in cli.ACTION_FIELDS[action].split() if k in row}
        )
        spec = cli.prepare(args, partial(blender_path, row))
    else:
        fields(row, "kind recipe path only locked color head_from change")
        require(len(inputs) == 1, "发型请选择 recipe、path 或 project 其中一种来源")
        value = row[inputs[0]]
        if (
            isinstance(value, str)
            and value.replace("\\", "/").startswith("examples/hairlab/")
            and not Path(value).exists()
        ):
            value = Path(__file__).parents[1] / "examples" / "hair" / Path(value).name
        spec = read(value)
        if "binding" in spec and "samples_npz" not in spec["binding"]:
            require(not independent, "独立配方不能引用原发束采样")
            require(
                isinstance(value, (str, Path)), "绑定需要带原始采样的配方或历史文件"
            )
            spec = cli.with_samples(spec, Path(value).parent)
    if set(spec) <= set(DEFAULTS):
        spec = {"recipe": spec}
    if "head_from" in row:
        head = read(row["head_from"])["head"]
        spec = dict(spec, head=merge(head, spec.get("head", {})))
    spec = document(spec)
    if "change" in row:
        change = row["change"]
        if not isinstance(change, dict):
            change = cli.payload(change)
        require(
            not {"format", "binding", "context"}.intersection(change),
            "配方修改不能替换格式、绑定或原始来源",
        )
        spec = edit_recipe(spec, change)
    if independent:
        require(not {"binding", "context", "styled_guides"}.intersection(spec),
                "独立配方不能载入旧发束、Blender 集合或已有导向线")
    return spec
