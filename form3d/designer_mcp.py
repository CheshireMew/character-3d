"""Local MCP server for the same editable project used by Form3D Designer."""

import argparse
import contextlib
import json
from pathlib import Path
import sys

from .designer_recipe import SECTIONS
from .designer_tools import (
    BY_NAME, MODEL_READS, REPORT_OPERATIONS, STANDALONE_HAIR, STANDALONE_LOOK, TOOLS,
    report_outputs, tool,
    # Existing integrations also import the shared schema fragments directly.
    AXES_PATCH as AXES_PATCH, EDIT as EDIT, FLAG as FLAG, INDEX as INDEX,
    MODEL_STEP as MODEL_STEP, MODEL_STEPS as MODEL_STEPS, OBJ as OBJ, PAGED as PAGED,
    PARAMS as PARAMS, STRING as STRING, STRINGS as STRINGS, TRIPLES as TRIPLES,
    VIEW_OPTIONS as VIEW_OPTIONS,
)
from .project_storage import project_file
from .serialization import b64, encode
from .session import Session, COMMANDS
from .validation import Problem, require


PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


class ProjectLibrary:
    """Route each request by name so separate clients cannot switch each other's active project."""

    def __init__(self, folder):
        self.folder = folder.resolve()
        self.current = None
        self.tools = [tool("projects", "列出本机工作台的工程名。工程相关工具通过 project 指定同名工程。", {})]
        for item in TOOLS:
            if item["name"] in STANDALONE_HAIR+STANDALONE_LOOK or item["name"] in ("form3d_surface_import","form3d_model_schema","form3d_model_sculpt","form3d_model_rebuild","form3d_model_refine"):
                self.tools.append(item)
                continue
            spec = item["inputSchema"]
            props = dict(
                project=dict(type="string", description="工作台里的工程名，不含 .f3d 扩展名"),
                **spec["properties"],
            )
            required = list(spec["required"])
            if item["name"] not in ("form3d_hair_strand_review", "form3d_model_inspect","form3d_model_canvas"):
                required.insert(0, "project")
            self.tools.append(dict(item, inputSchema=dict(spec, properties=props, required=required)))
        self.by_name = {row["name"]: row for row in self.tools}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        if self.current:
            self.current.__exit__(*args)
            self.current = None

    def call(self, name, q):
        validate(q, self.by_name[name]["inputSchema"])
        if name=="form3d_model_schema":
            with Session() as standalone:
                return run_tool(standalone,name,q)
        if name=="form3d_model_canvas":
            from copy import deepcopy
            q=deepcopy(q)
            for entry,keys in [(q,("file","html","out")),(q.get("image",{}),("out",))]+[
                    (v,("reference","before","after")) for v in q["views"].values()]:
                for key in keys:
                    if key in entry:
                        entry[key]=str(self.folder/entry[key])
            if "project" not in q:
                require("file" in q or "design" in q,"需要 project 或重建参数")
                with Session() as standalone:
                    return run_tool(standalone,name,q)
        if name in ("form3d_model_sculpt","form3d_model_rebuild","form3d_model_refine"):
            q=dict(q,shots=[dict(x) for x in q.get("shots",[])])
            for row,keys in [(q,("source","patch","out"))]+[(s,("before","after")) for s in q["shots"]]:
                for k in keys:
                    if k in row:
                        row[k]=str(self.folder/row[k])
            with Session() as standalone:
                return run_tool(standalone,name,q)
        if name=="form3d_model_inspect":
            query = q.get("query", {})
            if q["operation"]=="motion_review" and ("source" in query or "character" in query):
                if "source" in query:
                    query = dict(query, source=str(self.folder/query["source"]))
                with Session() as standalone:
                    return run_tool(standalone, name, dict(operation=q["operation"],query=query))
            require("project" in q, "需要指定工程名 project")
        if name == "form3d_projects":
            return dict(
                folder=str(self.folder),
                projects=sorted(x.stem for x in self.folder.glob("*.f3d") if x.is_file()),
            )
        if name == "form3d_hair_strand_review":
            q = dict(q)
            if "out" in q:
                q["out"] = str(self.folder / q["out"])
            if "project" not in q:
                with Session() as standalone:
                    return run_tool(standalone, name, q)
        if name=="form3d_surface_import" or name in STANDALONE_LOOK:
            with Session() as standalone:
                request=dict(q)
                if "out" in request:
                    request["out"]=str(self.folder/q["out"])
                return run_tool(standalone,name,request)
        if name in STANDALONE_HAIR:
            request = dict(q)
            for target in ("out", "glb", "wire", "cage", "html"):
                if target in request and not Path(request[target]).is_absolute():
                    request[target] = str(self.folder / request[target])
            return run_tool(None, name, request)
        path = project_file(self.folder, q["project"])
        if name in ("form3d_create","form3d_surface_start") or (
                name=="form3d_model_build" and {"sources","capture"} & q["job"].keys()):
            require(not path.exists(), "同名工程已存在", "exists")
            self.folder.mkdir(parents=True, exist_ok=True)
        else:
            require(path.is_file(), "请先创建或打开已有工程", "not_found")
        if self.current is None or self.current.project.path != str(path):
            self.__exit__(None, None, None)
            self.current = Session(str(path))
        request = {k: v for k, v in q.items() if k != "project"}
        if name.startswith("form3d_model_"):
            from copy import deepcopy
            request=deepcopy(request)
            if name == "form3d_model_report":
                for obj, key in report_outputs(request["operation"], request["query"]):
                    obj[key] = str(self.folder / obj[key])
            job=request.get("job",request)
            for entry in (job,job.get("image",{})):
                for field in ("out","preview"):
                    if isinstance(entry.get(field),str):
                        entry[field]=str(self.folder/entry[field])
            for step in job.get("modeling",job.get("steps",[])):
                if step.get("kind")=="fuse" and "project" in step:
                    source=step["project"]
                    step["project"]=str(self.folder/(source if source.endswith(".f3d") else source+".f3d"))
                for config in [step,step.get("reference",{}),*step.get("views",{}).values()]:
                    for field in ("file","image","labels"):
                        if isinstance(config.get(field),str):config[field]=str(self.folder/config[field])
        if name in ("form3d_surface_start","form3d_surface_blend"):
            key = "snapshot" if name=="form3d_surface_start" else "out"
            request[key] = str(self.folder/request[key])
        if name in ("form3d_export", "form3d_preview_hair_axes", "form3d_preview_hair_lock","form3d_preview_hair_panels"):
            for target in ("out", "glb","cage","compare","wire","sheet"):
                if target in request and not Path(request[target]).is_absolute():
                    request[target] = str(self.folder / request[target])
        result = run_tool(self.current, name, request)
        return dict(result, project=q["project"])


def validate(value, schema, path="arguments"):
    expected = schema.get("type")
    types = dict(
        array=(list,), string=(str,), number=(int, float), integer=(int,), boolean=(bool,), object=(dict,)
    )
    if expected:
        require(type(value) in types[expected], f"{path} 需要 {expected}")
    if "enum" in schema:
        require(value in schema["enum"], f"{path} 选项无效")
    if expected == "object":
        props = schema.get("properties", {})
        missing = set(schema.get("required", [])) - value.keys()
        require(not missing, f"{path} 缺少 {sorted(missing)}")
        for key, entry in value.items():
            sub = props.get(key, schema.get("additionalProperties", True))
            require(sub is not False, f"{path} 不支持 {key}")
            if isinstance(sub, dict):
                validate(entry, sub, path + "." + key)
    if expected == "array":
        require(schema.get("minItems",0)<=len(value)<=schema.get("maxItems",len(value)),f"{path} 数量超出范围")
        for entry in value:
            validate(entry, schema["items"], path + "[]")
    if expected in ("integer", "number"):
        require(schema.get("minimum", value) <= value <= schema.get("maximum", value), f"{path} 超出范围")


def page(rows, q, **info):
    index = q.get("offset", 0)
    end = index + q.get("limit", 30)
    return dict(info, total=len(rows), rows=rows[index:end], nextOffset=end if end < len(rows) else None)


def summary(data):
    keys = (
        "rev",
        "base",
        "template",
        "locks",
        "frozen",
        "values",
        "expressions",
        "parts",
        "movement",
        "changes",
        "removed",
        "preview",
    )
    return {k: data[k] for k in keys if k in data}


def run_tool(session, name, q):
    validate(q, BY_NAME[name]["inputSchema"])
    cmd = name[len("form3d_") :]
    if cmd=="model_schema":
        from .workflow import schema
        from .motion_review import SCHEMA
        inspect = {k:[arg for arg in COMMANDS[k].split() if arg not in ("out","preview","enqueue")]
                   for k in MODEL_READS}
        return dict(session.execute(dict(op=cmd)), build=schema(), inspect=inspect,
                    report={k:COMMANDS[k].split() for k in REPORT_OPERATIONS},
                    report_only=["rig_check.appearance.blender_out"], motion_review=SCHEMA)
    if cmd=="model_build":
        job=q["job"]
        require("op" not in job and ("if_rev" in job or {"sources","capture"} & job.keys()),
                "新建请给 sources 或 capture，继续建模请给 if_rev")
        return session.execute(dict(job,op="build"))
    if cmd in ("model_inspect", "model_report"):
        query = q.get("query", {})
        if cmd == "model_inspect":
            require(not query.get("enqueue") and not any(report_outputs(q["operation"], query)),
                    "只读检查不能登记任务或输出文件，请使用 form3d_model_report", "read_only")
        return session.execute(dict(query, op=q["operation"]))
    if cmd.startswith("model_"):
        command={"model_apply":"apply","model_export":"rig_export","model_merge":"merge"}.get(cmd,cmd)
        return session.execute(dict(op=command,**q))
    if cmd=="surface_start":
        require(session.project.db is None and not Path(session.project.path).exists(),"工程已存在","exists")
        request = dict(q)
        snap = request.pop("snapshot")
        request.setdefault("uv",True)
        result = session.execute(dict(op="capture",out=snap,**request))
        state = session.execute(dict(op="create",sources=[dict(kind="snapshot",path=snap)]))
        return dict(state,capture=result)
    if cmd.startswith("surface_") or name in STANDALONE_LOOK:
        return session.execute(dict(op=cmd,**q))
    if cmd == "hair_strand_review":
        return session.execute(dict(op=cmd, **q))
    if cmd == "grow_hair_panels":
        from .designer_growth import preview_panels
        return preview_panels(q)
    if cmd == "grow_hair_bob":
        from .designer_growth import preview
        return preview(q)
    if cmd == "grow_hair_lock":
        from .designer_axis_solid import grow_preview
        return grow_preview(q)
    db = session.project
    if "strand" in q:
        q = dict(q)
        require("strands" not in q.get("recipe",{}), "单束和整套发型不能同时编辑")
        q["recipe"] = dict(q.get("recipe",{}), strands=dict(strand=q.pop("strand")))
    if cmd.startswith("review_"):
        from . import designer_review

        if cmd == "review_submit":
            return designer_review.submit(db, q)
        if cmd == "review_verdict":
            db.expect(q["if_rev"])
            session.execute(dict(op=cmd, rev=q["if_rev"], **{k: v for k, v in q.items() if k != "if_rev"}))
        return designer_review.status(db)
    if cmd == "history":
        rows = []
        offset, limit = q.get("offset", 0), q.get("limit", 30)
        total = db.version_count()
        for rev, base, info in db.iter_versions(limit=limit, offset=offset):
            rows.append(
                dict(
                    rev=rev,
                    parent=base,
                    op=info["op"],
                    label=info.get("label", ""),
                    parts=info.get("parts", []),
                )
            )
        end = offset + len(rows)
        return dict(rev=db.head, total=total, rows=rows, nextOffset=end if end < total else None)
    if cmd == "restore":
        session.execute(dict(op="restore", **q))
        return summary(session.execute(dict(op="designer_state")))
    if cmd == "list_controls":
        state = session.execute(dict(op="designer_state"))
        needle = q.get("query", "").strip().casefold()
        locks = set(state["locks"])
        rows = []
        for c in state["controls"]:
            if "group" in q and c["group"] != q["group"]:
                continue
            haystack = " ".join(
                str(c.get(k, "")) for k in ("id", "group", "section", "label", "owner", "bindings")
            )
            if needle in haystack.casefold():
                rows.append(
                    dict(c, value=state["values"][c["id"]], locked=bool({c["id"], c["group"]} & locks))
                )
        return page(rows, q, rev=state["rev"])
    if cmd == "get_state":
        state = session.execute(
            dict(op="designer_state", rev=q["rev"]) if "rev" in q else dict(op="designer_state")
        )
        sections = q.get("sections", [])
        require(set(sections) <= set(SECTIONS), "请指定有效分组")
        return dict(
            summary(state),
            parts=list(db.scene(state["rev"])),
            active=list(state["recipe"]),
            recipe={k: state["recipe"].get(k, {}) for k in sections},
        )
    if cmd == "catalog":
        key = q["section"]
        data = session.execute(dict(op="designer_catalog", sections=[key]))
        result = data[key]
        presets = (
            result
            if key in ("presets", "looks")
            else result.get("presets", [])
            if isinstance(result, dict)
            else []
        )
        if "id" in q:
            preset = next((p for p in presets if p.get("id", p.get("label")) == q["id"]), None)
            require(preset is not None, "没有此预设")
            result = preset
        elif key == "looks" and not q.get("details"):
            result = [{k: p[k] for k in ("id", "label", "swatches")} for p in presets]
        elif isinstance(result, dict) and presets and not q.get("details"):
            result = dict(
                result, presets=[dict(id=p.get("id", p["label"]), label=p["label"]) for p in presets]
            )
        return dict(rev=data["rev"], section=key, data=result)
    if cmd == "preview":
        q = dict(q, inline=q.get("inline", True))
    data = session.execute(dict(op="designer_" + cmd, **q))
    if cmd in ("export", "measure", "fit_hair_edges", "check_hair",
               "get_hair_axes", "edit_hair_axes", "preview_hair_axes","preview_hair_lock","preview_hair_panels"):
        return data
    return dict(summary(data), **({"image": data["image"]} if "image" in data else {}))


def content(data, error=False):
    img = data.get("image")
    if isinstance(img,dict) and "data" in img:
        data["image"]={k:v for k,v in img.items() if k!="data"}
    else:
        img=None
    items = [dict(type="text", text=encode(data))]
    if img:
        items.append(dict(type="image", data=img["data"], mimeType="image/png"))
    return dict(content=items, structuredContent=data, isError=error)


def rpc(session, message):
    request_id = message.get("id") if isinstance(message, dict) else None

    def error(code, desc):
        return dict(jsonrpc="2.0", id=request_id, error=dict(code=code, message=desc))

    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
    ):
        return error(-32600, "Invalid Request")
    method = message["method"]
    if "id" not in message:
        return None
    params = message.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "Invalid params")
    if method == "initialize":
        wanted = params.get("protocolVersion")
        data = dict(
            protocolVersion=wanted if wanted in PROTOCOLS else PROTOCOLS[0],
            capabilities=dict(tools=dict(listChanged=False)),
            serverInfo=dict(name="form3d-designer", version="2.12.0"),
        )
    elif method == "ping":
        data = {}
    elif method == "tools/list":
        data = dict(tools=getattr(session, "tools", TOOLS))
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in getattr(session, "by_name", BY_NAME):
            return error(-32602, "Unknown tool")
        try:
            arguments = params.get("arguments", {})
            inline = name=="form3d_model_refine" and isinstance(arguments,dict) and arguments.get("inline",False)
            if name=="form3d_model_refine" and isinstance(arguments,dict) and "inline" in arguments:
                require(type(inline) is bool,"inline 需要布尔值")
                arguments = {key:value for key,value in arguments.items() if key!="inline"}
            data = content(
                session.call(name, arguments)
                if isinstance(session, ProjectLibrary)
                else run_tool(session, name, arguments)
            )
            if inline:
                for stage in ("before","after"):
                    for path in data["structuredContent"][stage]:
                        data["content"].append(dict(type="image",mimeType="image/png",
                            data=b64(Path(path).read_bytes())))
        except Problem as exc:
            data = content(dict(code=exc.code, message=str(exc), **exc.details), True)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
            data = content(dict(code="invalid", message=str(exc)), True)
        except Exception as exc:
            data = content(dict(code="runtime", message=str(exc)), True)
    else:
        return error(-32601, "Method not found")
    return dict(jsonrpc="2.0", id=request_id, result=data)


def cli(argv):
    parser = argparse.ArgumentParser(
        prog="form3d designer-mcp", description="Form3D 外部 Agent 标准输入输出接口"
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--db", type=Path, help="绑定一个 .f3d 工程，不存在时用 form3d_create 新建")
    target.add_argument("--library", type=Path, help="按工程名操作本机工作台中的多个角色")
    args = parser.parse_args(argv)
    if args.db and args.db.suffix.lower() != ".f3d":
        parser.error("请指定 .f3d 工程")
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    out = sys.stdout
    manager = ProjectLibrary(args.library) if args.library else Session(str(args.db.resolve()))
    with contextlib.redirect_stdout(sys.stderr), manager as session:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                request = json.loads(line, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
            except ValueError:
                response = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
            else:
                response = rpc(session, request)
            if response is not None:
                print(encode(response), file=out, flush=True)
    return 0
