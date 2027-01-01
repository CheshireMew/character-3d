"""Immutable local links between a master, a performance asset and a Form3D revision."""
import json
import os
from pathlib import Path
from uuid import uuid4

from ..file_info import stamp as stamp
from ..project_storage import file_revision as revision
from ..runtime_paths import ROOT
from ..runtime_paths import settings as settings
from .catalog import CODE as CODE
from .catalog import DATA as DATA
from .catalog import WORK as WORK
from .catalog import (
    active,
    bootstrap,
    default_character,
    directory,
    glb,
    key,
    require_ready,
    status,
    status_of,
)
from .catalog import playback_container as playback_container
from .catalog import read as read
from .catalog import selection as selection
from .catalog import versions as versions


def inspect_runtime(g, adapter, home, voice, sheen):
    clips = [clip.get("name") or f"Clip {i+1}" for i, clip in enumerate(g.get("animations", []))]
    result = dict(nativeClips=clips, meshes=len(g["meshes"]), skins=len(g.get("skins", [])))
    fitted = g["scenes"][g.get("scene", 0)].get("extras", {}).get("form3dLiveFit")
    if fitted:
        result["liveFitRules"] = len(fitted["follow"])
    assets = {}
    if adapter == "native":
        result["capabilities"] = ["preview", "camera", "frames", "video"] + (["clips"] if clips else [])
        extra=g["scenes"][g.get("scene",0)].get("extras",{})
        if extra.get("form3d",{}).get("expressions"):
            result["capabilities"].append("expressions")
        if extra.get("form3dMotion"):
            result["capabilities"].append("physics")
        if g.get("extensions", {}).get("VRMC_vrm", {}).get("specVersion") == "1.0":
            result["capabilities"].extend(["vrm", "expressions"])
        if fitted:
            result["capabilities"].append("live_fit")
        return result, assets
    if adapter != "nyxie":
        raise ValueError("不支持此角色配置")
    from .roles.nyxie.contract import check_actor
    result.update(check_actor(g, home, clips))
    result["capabilities"] = ["preview", "camera", "frames", "video", "clips", "direction",
                              "expressions", "voice", "lipsync", "physics", "contacts", "charts"]
    if fitted:
        result["capabilities"].append("live_fit")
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


def activate(character, version, against=None, protect=None, materials_only=False,
             appearance_only=False, expect_groups=None, take=None):
    character = default_character() if character is None else character
    item = status(character, version)
    require_ready(item)
    guarded = protect or materials_only or appearance_only or expect_groups is not None
    if against or guarded or take is not None:
        from .compare import versions
        if not against or not (guarded or take):
            raise ValueError("保护切换需要 --against 和至少一个合并、网格、材质或分区检查条件")
        if active(character) != against:
            raise ValueError("当前使用的版本已经与指定基准不符，未切换")
        if take is not None:
            from .reconcile import reconcile
            diff = reconcile(against, version, take, character)
            if not diff["passed"]:
                raise ValueError("合并核对未通过，未切换 " + "、".join(diff["blockers"]))
        if guarded:
            diff = versions(against, character, version, protect, materials_only,
                            appearance_only=appearance_only, expect_groups=expect_groups)
            if not diff["passed"]:
                raise ValueError("未切换版本，请用 studio compare 检查 " + "、".join(diff["blockers"]))
    from .publication import exclusive
    folder = directory(character)
    with exclusive(folder / ".activate.lock"):
        # Inspection can be slow. Serialize the final comparison and publication
        # across all writers, including unconditional activation and publish(use).
        tmp = folder / (uuid4().hex + ".tmp")
        try:
            tmp.write_text(json.dumps(dict(version=version)), encoding="utf-8")
            current = status(character, version)
            require_ready(current)
            if ((against and active(character) != against) or
                    any(current.get(k) != item.get(k) for k in ("files", "project", "adapter", "currentHead"))):
                raise ValueError("对比期间版本发生变化，未切换")
            os.replace(tmp, folder / "active.json")
        finally:
            tmp.unlink(missing_ok=True)
    return dict(current, active=True, activeVersion=version)


def publish(character, version, master, runtime, adapter="native", label=None, home=None,
            voice=None, sheen=None, project=None, rev=None, use=False, origin="paired"):
    folder = directory(character)
    target = folder / "versions" / (key(version) + ".json")
    if target.exists():
        raise ValueError("此版本已有记录，请用新版本名或切换回已登记的版本")
    files = dict(master=stamp(master), runtime=stamp(runtime))
    home = Path(home or (Path(runtime).parent if adapter == "nyxie" else folder)).resolve()
    voice = Path(voice or home.parent / bootstrap()["reference"]).resolve() if adapter == "nyxie" else None
    document = glb(runtime)
    details, assets = inspect_runtime(document, adapter, home, voice, sheen or (home / bootstrap()["sheen"] if adapter == "nyxie" else None))
    extras=document["scenes"][document.get("scene",0)].get("extras",{})
    trace=extras.get("form3dRevision",extras.get("form3d"))
    link = None
    if project:
        path = str(Path(project).resolve())
        head = revision(path, rev)
        link = dict(path=path, rev=head if rev is None else rev)
        if isinstance(trace,dict) and "revision" in trace and trace["revision"] is None and origin=="paired":
            raise ValueError("草稿没有工程修订，请保存后再导出")
        if isinstance(trace,dict) and trace.get("revision") is not None and origin=="paired":
            if link["rev"]!=trace["revision"]:
                raise ValueError("播放文件与工程修订不一致")
            from ..project_releases import record_release, releases
            from ..project_storage import ProjectStore
            db = ProjectStore(path)
            try:
                matches=[r for r in releases(db, link["rev"]) if r["current"] and r["file"]==files["runtime"]]
                legacy="recipe" not in trace and "form3d" in extras and document.get("asset",{}).get("generator")=="Form3D"
                if not matches and ("designer" in trace or legacy):
                    # Browser downloads gain a local path only after the user saves them.
                    from ..playcheck import readback
                    from ..review import require_project
                    db.expect(link["rev"])
                    if document.get("animations") or db.design(link["rev"]).get("motions"):
                        require_project(db, link["rev"])
                    verified=readback(db,dict(path=runtime,rev=link["rev"]))
                    if verified.get("state")=="fail" or stamp(runtime)!=files["runtime"]:
                        raise ValueError("下载文件已改变或回读检查失败")
                    db.expect(link["rev"])
                    verified.update(out=str(runtime),parts=len(document["meshes"]))
                    receipt=record_release(db, verified)["release"]
                    if files["master"]["path"]==path:
                        files["master"]=stamp(path)
                    matches=[r for r in releases(db, link["rev"],release_id=receipt)
                             if r["current"] and r["file"]==files["runtime"]]
                if not matches:
                    raise ValueError("工程没有对应播放文件的回读记录，请使用原导出文件")
                if (matches[-1]["state"] == "fail" or
                        (matches[-1].get("appearance") or {}).get("state") == "fail"):
                    raise ValueError("播放文件回读检查失败，无法登记")
                link["release"]=matches[-1]["id"]
                details["verification"]=matches[-1]["state"]
            finally:
                db.close()
    elif rev is not None:
        raise ValueError("指定修订号时还需提供 Form3D 工程")
    if isinstance(trace,dict):
        details["mapping"]=dict(revision=trace.get("revision"),roles=list(trace.get("roles",{})),
                                expressions=list(trace.get("expressions",{})))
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
