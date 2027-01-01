"""Read, save and preview looks in the Designer workspace."""

from pathlib import Path
from .validation import require, fields
from .serialization import encode
from . import designer_api as api
from .designer_presets import looks as looks, nocturne_paint as nocturne_paint
import json
import re


class Library:
    def __init__(self, home, template):
        self.folder = Path(home) / "looks" / template
        self.cache = {}
        self.renderer = None

    def close(self):
        if self.renderer is not None:
            self.renderer.close()
            self.renderer = None

    def path(self, name):
        require(
            isinstance(name, str)
            and re.fullmatch(r"[\w\- ]{1,48}", name)
            and name == name.strip()
            and not Path(name + ".json").is_reserved(),
            "请使用 1 到 48 个中文、字母、数字、短横线或下划线",
        )
        return self.folder / (name + ".json")

    def handle(self, workspace, route, q):
        from .designer_assets import convert
        current = workspace.current
        if route == "/api/looks":
            return dict(saved=sorted((p.stem for p in self.folder.glob("*.json")), key=str.casefold))
        if route == "/api/look_save":
            fields(
                q,
                "session if_rev name recipe values lock unlock relock unlock_strand_groups freeze release refreeze",
            )
            path = self.path(q["name"])
            require(not path.exists(), "同名造型已存在，请另取名字", "exists")
            state, _, _ = api.evaluate_full(workspace.db, current, q)
            state["recipe"] = convert(workspace.db, state["recipe"], compact=False)
            self.folder.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf8") as f:
                f.write(encode({k: state[k] for k in ("format", "template", "values", "recipe")}))
            return dict(saved=q["name"])
        fields(q, "session if_rev name builtin")
        if q.get("builtin"):
            item = next((r for r in workspace.mesh.catalog.get("looks", []) if r["id"] == q["name"]), None)
            require(item, "找不到内置造型")
        else:
            data = json.loads(self.path(q["name"]).read_text(encoding="utf8"))
            require(
                data["template"] == current["template"] and data["format"] == current["format"],
                "造型模板不匹配",
            )
            item = data
        if route == "/api/look":
            return dict(item, recipe=convert(workspace.db, item.get("recipe", {}), compact=True))
        require(route == "/api/look_image", "找不到造型操作")
        key = (q.get("builtin"), q["name"])
        if key not in self.cache:
            if self.renderer is None:
                from .view import Renderer

                self.renderer = Renderer()
            mesh = workspace.mesh
            values = {c["id"]: c["default"] for c in current["controls"]}
            values.update(item["values"])
            scene, design = api.layers.rebuild(mesh.baseline, mesh.design, values, item["recipe"])
            result = api.review(
                self.renderer, scene, design, dict(inline=True, views=["three"], size=256, focus="head")
            )
            if len(self.cache) >= 100:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = result["data"]
        return dict(png=self.cache[key])
