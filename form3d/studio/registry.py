"""Immutable local links between a master, a performance asset and a Form3D revision."""
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
from uuid import uuid4

CODE = Path(__file__).resolve().parent
ROOT = CODE.parents[1]
DATA = Path(os.getenv("FORM3D_STUDIO_HOME", ROOT / "artifacts/form3d-studio")).resolve()
WORK = ROOT / "artifacts/.temp/form3d-studio"


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def settings():
    path = ROOT / "local.json"
    return json.loads(read(path)) if path.exists() else {}


def key(name):
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,72}", name):
        raise ValueError("角色、版本名只支持中文、字母、数字、下划线与短横线")
    return name


def directory(character):
    return DATA / key(character)


def default_character():
    return key(os.environ.get("FORM3D_CHARACTER") or settings().get("studioCharacter") or "nyxie")


def revision(path, rev=None):
    with sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True) as db:
        head = db.execute("SELECT rev FROM commits ORDER BY seq DESC LIMIT 1").fetchone()[0]
        if rev is not None and not db.execute("SELECT 1 FROM versions WHERE id=?", (rev,)).fetchone():
            raise ValueError("找不到 Form3D 工程版本")
        return head


def stamp(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("缺少有效文件 " + str(path))
    info = path.stat()
    return dict(path=str(path), size=info.st_size, mtime=str(info.st_mtime_ns))


def glb(path):
    """Read the container and JSON chunk only. Large buffers stay on disk."""
    with Path(path).open("rb") as fp:
        magic, ver, size, length, typ = struct.unpack("<4sIII4s", fp.read(20))
        if (magic, ver, size, typ) != (b"glTF", 2, os.fstat(fp.fileno()).st_size, b"JSON") or length > size-20:
            raise ValueError("需要完整的 GLB 2.0 文件")
        g = json.loads(fp.read(length))
        if not g.get("meshes") or not g.get("scenes"):
            raise ValueError("播放版缺少网格或场景")
        for item in g.get("buffers", []) + g.get("images", []):
            if "uri" in item and not item["uri"].startswith("data:"):
                raise ValueError("请在 GLB 内嵌贴图和几何数据")
        if g.get("buffers") and "uri" not in g["buffers"][0]:
            n, tag = struct.unpack("<I4s", fp.read(8))
            if tag != b"BIN\0" or n < g["buffers"][0]["byteLength"] or n+fp.tell() > size:
                raise ValueError("GLB 二进制数据不完整")
    return g


def bootstrap():
    return json.loads(read(CODE / "roles/nyxie/profile.json"))["bootstrap"]


def inspect_runtime(g, adapter, home, voice, sheen):
    clips = [clip.get("name") or f"Clip {i+1}" for i, clip in enumerate(g.get("animations", []))]
    result = dict(nativeClips=clips, meshes=len(g["meshes"]), skins=len(g.get("skins", [])))
    assets = {}
    if adapter == "native":
        result["capabilities"] = ["preview", "camera", "frames", "video"] + (["clips"] if clips else [])
        return result, assets
    if adapter != "nyxie":
        raise ValueError("不支持此角色配置")
    from .roles.nyxie.contract import check_actor
    result.update(check_actor(g, home, clips))
    result["capabilities"] = ["preview", "camera", "frames", "video", "clips", "direction",
                              "expressions", "voice", "lipsync", "physics", "contacts", "charts"]
    for name in ("expressions.json", "gestures11.json", "gestures11.bin", "ears.bin", "foldOffsets.bin", "seamSeeds.bin", "seamKernel.bin"):
        assets[name] = stamp(home / name)
    pairs = [p.name[:-10] for p in sorted(voice.glob("*.face.json"))
             if (voice / (p.name[:-10] + ".wav")).is_file()]
    if not pairs:
        raise ValueError("找不到配套的表情与语音文件")
    preferred = bootstrap()["reference"]
    take = preferred if preferred in pairs else pairs[0]
    for suffix in (".face.json", ".wav"):
        assets["reference" + suffix] = stamp(voice / (take + suffix))
    assets["sheen.png"] = stamp(sheen)
    return result, assets


def status_of(item):
    changed = []
    for name, saved in item["files"].items():
        try:
            if stamp(saved["path"]) == saved:
                continue
        except (OSError, ValueError):
            pass
        changed.append(name)
    project = item.get("project")
    head = None
    if project:
        try:
            head = revision(project["path"], project["rev"])
            if head != project["rev"]:
                changed.append("revision")
        except (OSError, sqlite3.Error, ValueError):
            changed.append("project")
    return dict(item, changed=changed, currentHead=head, synchronized=not changed,
                active=active(item["character"]) == item["version"])


def active(character):
    path = directory(character) / "active.json"
    return json.loads(read(path))["version"] if path.exists() else None


def status(character=None, version=None):
    character = default_character() if character is None else character
    version = version or active(character)
    if not version:
        raise ValueError(f"{character} 还没有启用的演播室版本")
    path = directory(character) / "versions" / (key(version) + ".json")
    item = json.loads(read(path))
    if item["character"] != character or item["version"] != version or item["schema"] != 1:
        raise ValueError("版本记录与所选角色不匹配")
    return status_of(item)


def selection(character=None, version=None):
    """An explicit revision is pinned. An implicit one must still be active on export."""
    item = status(character, version)
    item["followActive"] = not version
    if not version:
        item["activeFile"] = str(directory(item["character"]) / "active.json")
    return item


def versions(character=None):
    dirs = [directory(character)] if character else sorted(DATA.glob("*"))
    records = []
    for d in dirs:
        for file in sorted((d / "versions").glob("*.json")):
            item = status(d.name, file.stem)
            records.append({k: item[k] for k in ("character", "label", "version", "adapter", "active",
                                                   "synchronized", "changed", "project")})
    return records


def require_ready(item):
    if item["changed"]:
        raise ValueError("以下文件或版本已变化，请重新发布或切回登记版本 " + ", ".join(item["changed"]))


def activate(character, version):
    character = default_character() if character is None else character
    item = status(character, version)
    require_ready(item)
    folder = directory(character)
    tmp = folder / (uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(dict(version=version)), encoding="utf-8")
    os.replace(tmp, folder / "active.json")
    return dict(item, active=True)


def publish(character, version, master, runtime, adapter="native", label=None, home=None,
            voice=None, sheen=None, project=None, rev=None, use=False, origin="paired"):
    folder = directory(character)
    target = folder / "versions" / (key(version) + ".json")
    if target.exists():
        raise ValueError("此版本已有记录，请用新版本名或切换回已登记的版本")
    files = dict(master=stamp(master), runtime=stamp(runtime))
    home = Path(home or (Path(runtime).parent if adapter == "nyxie" else folder)).resolve()
    voice = Path(voice or home.parent / bootstrap()["reference"]).resolve() if adapter == "nyxie" else None
    details, assets = inspect_runtime(glb(runtime), adapter, home, voice, sheen or (home / bootstrap()["sheen"] if adapter == "nyxie" else None))
    link = None
    if project:
        path = str(Path(project).resolve())
        head = revision(path, rev)
        link = dict(path=path, rev=head if rev is None else rev)
    elif rev is not None:
        raise ValueError("指定修订号时还需提供 Form3D 工程")
    data = dict(schema=1, character=character, label=label or character, version=version, adapter=adapter,
                home=str(home), voice=str(voice) if voice else None, files={**files, **assets},
                project=link, origin=origin, **details)
    state = status_of(data)
    if use:
        require_ready(state)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
    return activate(character, version) if use else state


def adopt_nyxie():
    base = ROOT / "artifacts/midnight-cat"
    profile = bootstrap()
    runtime = base / profile["runtime"]
    return publish("nyxie", profile["version"], base / profile["master"],
                   runtime, adapter="nyxie", label="夜希", home=runtime.parent, use=True)
