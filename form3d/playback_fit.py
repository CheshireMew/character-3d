"""Portable scene rules. The binary buffer, skins, expressions and clips pass through unchanged."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np

from .glb_container import replacement_header as proposal_header
from .runtime_paths import settings
from .serialization import b64
from .studio.catalog import glb
from .validation import fields, require

HERE = Path(__file__).resolve().parent
KEY = "form3dLiveFit"
CONTACTS = "form3dContacts"


def depth(v, faces, tree, target, mesh, direction, reach):
    idx = np.unique(np.sort(faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0)
    pts = np.vstack((v, v[idx].mean(axis=1), v[faces].mean(axis=1)))
    ray = np.broadcast_to(-np.asarray(direction), pts.shape).copy()
    tri, ds, _ = tree.intersect_ray_first(target, mesh, pts-ray*reach, ray)
    distances = ds.ravel()[(tri.ravel() >= 0) & (ds.ravel() <= 2*reach)]-reach
    return dict(hits=len(distances), behind=int(np.sum(distances < -.002)),
                min_mm=float(distances.min()) if len(distances) else None)


def probe(file, modules, node, proposal, checks, protect=(), fit_checks=None):
    fit_checks = fit_checks or {}
    if fit_checks:
        from .contact_metrics import gap
    payload = dict(file=str(file), modules=str(modules), checks=checks, protect=protect)
    if proposal:
        header, skip = proposal
        payload["prefix"] = dict(header=b64(header), skip=skip)
    result = subprocess.run([node, str(HERE / "studio/fit-check.mjs")], input=json.dumps(payload).encode(),
                            capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0, "独立播放验证失败", "playback",
            detail=result.stderr.decode("utf8", "replace")[-1500:])
    line, sep, raw = result.stdout.partition(b"\n")
    require(sep, "播放检查未返回几何数据")
    report = json.loads(line)
    if report["arrays"]:
        import igl
        from igl.copyleft.cgal import intersect_other
    arrays, offset = [], 0
    for kind, length in report.pop("arrays"):
        buf = np.frombuffer(raw, dtype="<"+kind, count=length, offset=offset)
        arrays.append(buf.reshape(-1, 3))
        offset += buf.nbytes
    require(offset == len(raw), "播放几何数据长度不一致")
    totals = dict(regions=0, unmeasured=0, pairs_before=0, pairs_after=0, at_limit=0)
    failures = []
    monitored = False
    review = False
    for frame_no, frame in enumerate(report["checks"]):
        trees = {}
        if contact := frame.get("contacts"):
            review |= contact["needsReview"]
            for group in contact["watch"]:
                monitored |= group["guarded"]
                if group["failed"]:
                    failures.append(dict(check=frame_no, issue="contacts", **group))
        for frozen in frame["protected"]:
            if frozen["targeted"] or frozen["peak_mm"] > 1e-6:
                failures.append(dict(check=frame_no, issue="protected", **frozen))
        missing = fit_checks.keys() - {item["id"] for item in frame["objects"]}
        require(not missing, "找不到指定贴合规则", ids=sorted(missing))
        for item in frame["objects"]:
            old, new, faces, mesh = [arrays[item.pop(k)] for k in ("before", "after", "faces", "target_faces")]
            faces, mesh = faces.astype(np.int64), mesh.astype(np.int64)
            item["triangles"] = len(faces)
            keys = item.pop("target_before"), item.pop("target")
            direction, reach = item.pop("direction", None), item.pop("reach", None)
            totals["regions"] += 1
            totals["at_limit"] += item["at_limit"]
            if not len(faces):
                totals["unmeasured"] += 1
            for phase, v, key in (("before", old, keys[0]), ("after", new, keys[1])):
                target = arrays[key]
                if direction is not None:
                    if key not in trees:
                        trees[key] = igl.AABB()
                        trees[key].init(target, mesh)
                    item["depth_"+phase] = depth(v, faces, trees[key], target, mesh, direction, reach)
                count = None
                if len(faces):
                    if phase == "after" and keys[0] == keys[1] and np.array_equal(old, new):
                        count = item["pairs_before"]
                    else:
                        count = len(intersect_other(v, faces, target, mesh, detect_only=True)[0])
                    totals["pairs_"+phase] += count
                item["pairs_"+phase] = count
                if item["id"] in fit_checks:
                    data = gap(v, faces, target, mesh, count, fit_checks[item["id"]],
                               outside=item["method"] == "normal")
                    if direction is not None and item["depth_"+phase]["behind"]:
                        data["issues"].append("behind")
                        data["passed"] = False
                    item["gap_"+phase] = data
                    if phase == "after":
                        if item.get("missed"):
                            data["issues"].append("missed")
                            data["passed"] = False
                        if not data["passed"]:
                            failures.append(dict(check=frame_no, id=item["id"], issues=data["issues"],
                                                 min_mm=data["min_mm"], max_mm=data["max_mm"]))
    report["totals"] = totals
    missed = any(item.get("missed") or item.get("depth_after", {}).get("behind")
                 for frame in report["checks"] for item in frame["objects"])
    report.update(failures=failures, passed=not failures if protect or fit_checks or monitored else None,
                  needsReview=bool(failures or review or missed or totals["unmeasured"]
                                   or totals["pairs_after"] or totals["at_limit"]))
    return report


def embed(source, proposal, out):
    header, skip = proposal
    with source.open("rb") as src:
        src.seek(skip)
        with out.open("xb") as dst:
            dst.write(header)
            shutil.copyfileobj(src, dst, 1024*1024)


def install(q):
    require("blender" not in q, "独立播放使用 Node.js 和 Three.js")
    source = Path(q["source"]).resolve(strict=True)
    doc = glb(source)
    extras = doc["scenes"][doc.get("scene", 0)].setdefault("extras", {})
    out = Path(q["out"]).resolve() if "out" in q else None
    if out:
        require(out.parent.is_dir() and not out.exists(), "需要已有目录中的新文件名", "exists")
        require(source.suffix.lower() == out.suffix.lower(), "保留输入文件格式 .glb 或 .vrm")
        require({"follow", "contacts", "contact_map"} & q.keys(), "另存时需要提供贴合或衣层配置")
    require(not ("contacts" in q and "contact_map" in q), "contacts 与 contact_map 只能指定一项")
    if "contact_map" in q:
        require(isinstance(q["contact_map"], str) and q["contact_map"], "contact_map 需要 JSON 文件路径")
        mapping = json.loads(Path(q["contact_map"]).read_text(encoding="utf-8-sig"))
        require(isinstance(mapping, dict) and "contacts" in mapping, "衣层文件需要 contacts 字段")
        fields(mapping, "contacts ground")
        if "ground" in mapping:
            require(mapping["ground"] is False or isinstance(mapping["ground"], dict), "ground 需要对象或 false")
            extras["form3dGround"] = mapping["ground"]
        extras[CONTACTS] = mapping["contacts"]
    elif "contacts" in q:
        extras[CONTACTS] = q["contacts"]
    contacts = extras.get(CONTACTS, False)
    require(contacts is False or isinstance(contacts, dict), "contacts 需要对象或 false")
    require(not isinstance(contacts, dict) or "contacts" not in contacts,
            "直接传 contacts 对象时不要再包一层 contacts")
    if "follow" in q:
        require(isinstance(q["follow"], list) and q["follow"], "follow 需要非空规则列表")
        extras[KEY] = dict(version=1, follow=q["follow"])
    require(KEY in extras or (contacts is not False and contacts.get("enabled", True) and contacts.get("mode") != "off"),
            "需要 follow、有效衣层配置或文件中已内嵌的规则")
    proposal = proposal_header(source, doc) if {"follow", "contacts", "contact_map"} & q.keys() else None
    checks = q.get("checks", [{}])
    require(isinstance(checks, list) and checks, "checks 需要非空姿势列表")
    for shot in checks:
        fields(shot, "seconds clip expressions pose")
        require("clip" not in shot or isinstance(shot["clip"], str) and shot["clip"], "clip 需要动作名称")
        for k in ("expressions", "pose"):
            require(isinstance(shot.get(k, {}), dict), f"{k} 需要对象")
    cfg = settings()
    node = cfg.get("node") or shutil.which("node")
    modules = Path(q.get("modules") or cfg.get("modules") or ".").resolve()
    require(node and Path(node).is_file() and (modules/"node_modules/three").is_dir(),
            "指定 Node.js 与包含 node_modules/three 的 modules 目录", "dependency")
    protect = q.get("protect", [])
    require(isinstance(protect, list), "protect 应为受保护的网格节点列表")
    protect = [dict(part=r) if isinstance(r, str) else r for r in protect]
    for r in protect:
        fields(r, "part primitive")
        require(isinstance(r.get("part"), str) and r["part"].strip() and
                ("primitive" not in r or type(r["primitive"]) is int and r["primitive"] >= 0),
                "受保护节点名或图元无效")
    fit_checks = q.get("fit_checks", {})
    require(isinstance(fit_checks, dict) and all(isinstance(k, str) and k for k in fit_checks),
            "fit_checks 应按规则 id 指定验收条件")
    if fit_checks:
        from .contact_metrics import limits
        for spec in fit_checks.values():
            require(limits(spec), "请指定贴合间隙或连接点上限")
    report = probe(source, modules, node, proposal, checks, protect, fit_checks)
    if out:
        require(not report["failures"], "贴合检查未通过，未另存", "fit_guard", failures=report["failures"])
        embed(source, proposal, out)
        cold = probe(out, modules, node, None, checks[:1], protect, fit_checks)
        require(cold["checks"][0] == report["checks"][0], "内嵌规则重开结果不一致", "playback", path=str(out))
    if report["passed"] is not None:
        report["state"] = "pass" if report["passed"] else "fail"
    return dict(mode="three-vrm" if report.pop("vrm") else "three", source=str(source),
                path=str(out) if out else None, reopened=bool(out), **report)
