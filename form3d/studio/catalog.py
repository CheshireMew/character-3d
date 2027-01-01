"""Read pinned Studio versions, validate file identity and resolve active selections."""

import json
import os
import re
import sqlite3
from pathlib import Path

from ..file_info import changed_files
from ..glb_container import container
from ..project_storage import file_revision as revision
from ..runtime_paths import ROOT
from ..runtime_paths import settings as settings

CODE = Path(__file__).resolve().parent


DATA = Path(os.getenv("FORM3D_STUDIO_HOME", ROOT / "artifacts/form3d-studio")).resolve()


WORK = ROOT / "artifacts/.temp/form3d-studio"


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def key(name):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,72}", name):
        raise ValueError("角色、版本名只支持中文、字母、数字、下划线与短横线")
    return name


def directory(character, *, root=None):
    return (DATA if root is None else Path(root)) / key(character)


def default_character():
    return key(os.environ.get("FORM3D_CHARACTER") or settings().get("studioCharacter") or "nyxie")


def playback_container(path):
    """Validate Studio requirements without loading textures or mesh buffers."""
    doc, offset = container(path, embedded=False)
    if not doc.get("meshes") or not doc.get("scenes"):
        raise ValueError("播放版缺少网格或场景")
    for item in doc.get("buffers", []) + doc.get("images", []):
        if "uri" in item and not item["uri"].startswith("data:"):
            raise ValueError("请在 GLB 内嵌贴图和几何数据")
    return doc, offset


def glb(path):
    return playback_container(path)[0]


def bootstrap():
    return json.loads(read(CODE / "roles/nyxie/profile.json"))["bootstrap"]


def status_of(item, *, root=None):
    changed = changed_files(item["files"])
    project = item.get("project")
    head = None
    if project:
        try:
            head = revision(project["path"], project["rev"])
            if head != project["rev"]:
                changed.append("revision")
        except (OSError, sqlite3.Error, ValueError):
            changed.append("project")
    selected = active(item["character"], root=root)
    result = dict(
        item,
        changed=changed,
        currentHead=head,
        synchronized=not changed,
        activeVersion=selected,
        active=selected == item["version"],
    )
    if item.get("adapter") == "nyxie":
        profile = json.loads(read(CODE / "roles/nyxie/profile.json"))
        # A new look can share the same rig without changing earlier versions.
        styles = profile["defaultStyles"]
        result["defaultStyle"] = styles.get(item["version"], styles.get(item.get("rig"), "standard"))
        result["styleSource"] = (
            "version" if item["version"] in styles else "rig" if item.get("rig") in styles else "fallback"
        )
    from .style_library import live_default
    result["factoryStyle"] = result.get("defaultStyle", "native-original")
    result.update(live_default(DATA if root is None else root, result))
    return result


def active(character, *, root=None):
    path = directory(character, root=root) / "active.json"
    return json.loads(read(path))["version"] if path.exists() else None


def status(character=None, version=None, *, root=None):
    character = default_character() if character is None else character
    version = version or active(character, root=root)
    if not version:
        raise ValueError(f"{character} 还没有启用的演播室版本")
    path = directory(character, root=root) / "versions" / (key(version) + ".json")
    item = json.loads(read(path))
    if item["character"] != character or item["version"] != version or item["schema"] != 1:
        raise ValueError("版本记录与所选角色不匹配")
    return status_of(item, root=root)


def selection(character=None, version=None, *, root=None):
    """An explicit revision is pinned. An implicit one must still be active on export."""
    item = status(character, version, root=root)
    item["followActive"] = not version
    if not version:
        item["activeFile"] = str(directory(item["character"], root=root) / "active.json")
    return item


def versions(character=None):
    dirs = [directory(character)] if character else sorted(DATA.glob("*"))
    records = []
    for d in dirs:
        for file in sorted((d / "versions").glob("*.json")):
            item = status(d.name, file.stem)
            row = {
                k: item[k]
                for k in (
                    "character",
                    "label",
                    "version",
                    "adapter",
                    "active",
                    "synchronized",
                    "changed",
                    "project",
                    "rig",
                    "defaultStyle",
                    "styleSource",
                )
                if k in item
            }
            runtime = item["files"]["runtime"]
            records.append(dict(row, runtime=runtime["path"], registeredFileMtimeNs=runtime["mtime"]))
    return records


def require_ready(item):
    if item["changed"]:
        raise ValueError("以下文件或版本已变化，请重新发布或切回登记版本 " + ", ".join(item["changed"]))
