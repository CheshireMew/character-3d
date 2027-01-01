"""Local studio bridge. The running Studio pins the model and output directory."""

import json
import os
import sys
import uuid

from . import catalog
from .style_library import Library, _object

FIELDS = {
    "list": set(),
    "save": {"id", "name", "source", "revision", "expected", "options"},
    "apply": {"id", "revision", "expected", "options"},
    "reset": {"channel", "expected"},
    "history": {"id"},
    "preview": {"id", "revision", "options"},
}


def run(target, query):
    action = query.pop("action", None)
    if action not in FIELDS or query.keys() - FIELDS[action]:
        raise ValueError("无效的风格库请求")
    lib = Library(target["character"], target["version"])
    if not lib.item or lib.item["files"]["runtime"] != target["files"]["runtime"]:
        raise ValueError("角色登记已变化，请重新启动演播室")
    catalog.require_ready(lib.item)
    if "options" in query:
        query["options"] = _object(query["options"])
    if action == "preview":
        from .illustrate import illustrate

        options = query.get("options", {})
        if options.keys() - {
            "angle",
            "elevation",
            "line",
            "seams",
            "hairLines",
            "featureLines",
            "finish",
            "glint",
            "shade",
            "exposure",
            "ink",
            "paper",
            "shadow",
        }:
            raise ValueError("预览参数无效")
        out = catalog.WORK / lib.character / lib.version / "styles"
        out.mkdir(exist_ok=True, parents=True)
        file = out / (uuid.uuid4().hex + ".png")
        illustrate(
            character=lib.character,
            version=lib.version,
            preset=query["id"],
            revision=query.get("revision"),
            options=dict(options, samples=10),
            size=[528, 704],
            out=file,
        )
        return {"image": str(file)}
    if action == "history":
        return lib.history(**query)
    result = None if action == "list" else getattr(lib, action)(**query)
    data = lib.listing()
    return dict(data, result=result)


if __name__ == "__main__":
    try:
        value = run(json.loads(os.environ["FORM3D_SELECTION"]), json.load(sys.stdin))
        print(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
