"""Versioned shared Studio presets. Authored data is separate from local choices."""

from contextlib import contextmanager
from functools import cached_property
import json
from pathlib import Path
import sqlite3

from ..runtime_paths import ROOT
from . import catalog
from .cel_style import validate

ASSETS = ROOT / "assets/studio/styles"
LAYERS = ("seams", "glint", "cloth", "finish", "follow")
MAPPING = {"rules", "palettes", "exclude", "faceMask"}


def read(file):
    return json.loads(Path(file).read_text(encoding="utf-8-sig"))


def checked(base, engine, settings):
    if not isinstance(settings, dict):
        raise ValueError("风格参数须为 JSON 对象")
    if engine == "blender":
        return validate(settings)
    if engine == "native":
        if (
            settings.keys() - {"outlines"}
            or type(settings.get("outlines", True)) is not bool
        ):
            raise ValueError("原生材质只支持 outlines 开关")
        return {"outlines": settings.get("outlines", True)}
    if engine != "nyxie" or settings.keys() - {"whiteBorder", "withoutFit"}:
        raise ValueError("实时风格只支持 whiteBorder 和 withoutFit")
    off = settings.get("withoutFit", [])
    border = settings.get("whiteBorder", False)
    if (
        type(border) is not bool
        or not isinstance(off, list)
        or any(k not in LAYERS for k in off)
        or len(set(off)) != len(off)
        or (off and base != "anime-cel-fit")
    ):
        raise ValueError("白边使用布尔值，只有发束线稿精修可关闭精修分项")
    return {"whiteBorder": border or base == "anime-white", "withoutFit": off}


def load_assets():
    data = read(ASSETS / "library.json")
    presets, adapters = {}, {}
    for row in data["presets"]:
        key, engine = row["id"], row["engine"]
        cfg = read(ASSETS / row["profile"]) if "profile" in row else {}
        presets[key] = dict(
            id=key,
            name=row["name"],
            base=key,
            revision=1,
            builtin=True,
            engine=engine,
            channel="illustration" if engine == "blender" else "realtime",
            settings=checked(key, engine, cfg),
        )
    for row in data["adapters"]:
        cfg = read(ASSETS / row["profile"])
        key = row["base"]
        checked(key, presets[key]["engine"], {**presets[key]["settings"], **cfg})
        adapters[row["character"], row.get("version", "*"), key] = cfg
    return presets, adapters


PRESETS, ADAPTERS = load_assets()
LIVE_STYLES = tuple(key for key, row in PRESETS.items() if row["engine"] == "nyxie")


def _object(data):
    if isinstance(data, str):
        data = json.loads(data)
    if not isinstance(data, dict):
        raise ValueError("请提供 JSON 对象")
    return data


@contextmanager
def _database(root, write):
    # Reads do not create a user library. Each change appends one immutable snapshot.
    path = Path(root) / "style-library.sqlite3"
    if not write and not path.is_file():
        yield None
        return
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    try:
        with db:
            if write:
                db.execute("""CREATE TABLE IF NOT EXISTS styles (
                    kind TEXT, scope TEXT, seq INTEGER, doc TEXT NOT NULL,
                    PRIMARY KEY(kind,scope,seq))""")
                db.execute("BEGIN IMMEDIATE")
            else:
                db.execute("BEGIN")
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='styles'"
                ).fetchone():
                    yield None
                    return
            yield db
    finally:
        db.close()


def _last(db, kind, scope, seq=None):
    if db is None:
        return None
    q = "SELECT seq,doc FROM styles WHERE kind=? AND scope=?"
    if seq is None:
        row = db.execute(q + " ORDER BY seq DESC LIMIT 1", (kind, scope)).fetchone()
    else:
        row = db.execute(q + " AND seq=?", (kind, scope, seq)).fetchone()
    return (row[0], json.loads(row[1])) if row else None


def _append(db, kind, scope, doc, expected):
    n = (_last(db, kind, scope) or (0,))[0]
    if expected is not None and n != expected:
        raise ValueError(f"记录已变化，当前版本为 {n}，请刷新后再保存")
    db.execute(
        "INSERT INTO styles VALUES(?,?,?,?)",
        (kind, scope, n + 1, json.dumps(doc, ensure_ascii=False, allow_nan=False)),
    )
    return n + 1


def _key(character, version, name):
    return "/".join((catalog.key(character), version, name))


def _binding(db, character, version, channel):
    return _last(db, "default", _key(character, version, channel)) or (0, None)


def live_default(root, item):
    """Called by catalog without re-entering catalog.status()."""
    with _database(root, False) as db:
        _, saved = _binding(db, item["character"], item["version"], "realtime")
    if not saved:
        return {}
    if saved["engine"] != item["adapter"]:
        raise ValueError("实时预设与播放版类型不同，请恢复默认")
    return dict(
        defaultStyle=saved["base"],
        styleSource="library",
        defaultEffects=saved["settings"],
        stylePreset={k: saved[k] for k in ("id", "name", "revision")},
    )


class Library:
    def __init__(self, character=None, version=None, *, root=None):
        self.root = catalog.DATA if root is None else Path(root)
        if version and not character:
            raise ValueError("指定版本时需要角色")
        self.character = catalog.key(character) if character else None
        self.version = (
            catalog.key(version)
            if version
            else (catalog.active(character, root=self.root) if character else None)
            or "*"
        )

    @cached_property
    def item(self):
        if self.version == "*":
            return None
        record = (
            catalog.directory(self.character, root=self.root)
            / "versions"
            / (self.version + ".json")
        )
        if record.is_file():
            return catalog.status(self.character, self.version, root=self.root)
        return None

    @cached_property
    def fit(self):
        from .turn import appearance

        return (
            self.item
            and self.item["adapter"] == "nyxie"
            and appearance(self.item).get("canRefine")
        )

    def _scope(self, name):
        if not self.character:
            raise ValueError("需要指定 --character")
        return _key(self.character, self.version, name)

    def _reason(self, row):
        if row["engine"] == "blender":
            return ""
        if not self.item:
            return "实时预设需要已登记的演播室角色版本"
        if row["engine"] != self.item["adapter"]:
            return (
                "仅适用于夜希播放版"
                if row["engine"] == "nyxie"
                else "仅适用于原生播放版"
            )
        if row["base"] == "anime-cel-fit" and not self.fit:
            return "需要夜希 Fit02 或 Fit03 的发束精修绑定"
        return ""

    def _read(self, db, key, seq=None):
        key = catalog.key(key)
        if seq is not None and (type(seq) is not int or seq < 1):
            raise ValueError("版本号应为正整数")
        if key in PRESETS:
            if seq in (None, 1):
                return PRESETS[key]
        else:
            data = _last(db, "preset", key, seq)
            if data:
                return dict(data[1], revision=data[0])
        raise ValueError("找不到风格或所选修订 " + key)

    def _resolve(self, db, row, options=None, adapted=True):
        if options is not None:
            options = _object(options)
        base, engine = row["base"], row["engine"]
        cfg, mapping = row["settings"], {}
        if adapted and self.character:
            for ver in dict.fromkeys(("*", self.version)):
                mapping.update(ADAPTERS.get((self.character, ver, base), {}))
                saved = _last(db, "adapter", _key(self.character, ver, base))
                if saved:
                    mapping.update(saved[1])
        params = checked(
            base,
            engine,
            {**cfg, **mapping, **row.get("overrides", {}), **(options or {})},
        )
        reason = self._reason(row) if self.character else ""
        return dict(
            row, settings=params, adapter=mapping, compatible=not reason, reason=reason
        )

    def show(self, id, revision=None, options=None, *, adapted=True):
        with _database(self.root, False) as db:
            return self._resolve(db, self._read(db, id, revision), options, adapted)

    def _current(self, db, channel):
        if channel not in ("realtime", "illustration"):
            raise ValueError("选择 realtime 或 illustration")
        if channel == "realtime" and not self.item:
            raise ValueError("没有登记这个播放版")
        generation, saved = _binding(db, self.character, self.version, channel)
        if saved:
            row = self._read(db, saved["id"], saved["revision"])
            # A default pins both the revision and its overrides. Adapting another
            # version later cannot silently change a saved shot.
            current = self._resolve(db, row, saved["settings"], adapted=False)
            return dict(
                current, generation=generation, custom=True, adapter=saved["adapter"]
            )
        key = "anime-cel-common"
        if channel == "realtime":
            key = self.item.get(
                "factoryStyle", self.item.get("defaultStyle", "native-original")
            )
        return dict(
            self._resolve(db, self._read(db, key), adapted=False),
            generation=generation,
            custom=False,
        )

    def current(self, channel):
        self._scope(channel)
        with _database(self.root, False) as db:
            return self._current(db, channel)

    def listing(self):
        with _database(self.root, False) as db:
            keys = list(PRESETS)
            if db is not None:
                keys += [
                    r[0]
                    for r in db.execute(
                        "SELECT DISTINCT scope FROM styles WHERE kind='preset' ORDER BY scope"
                    )
                ]
            rows = [self._resolve(db, self._read(db, k)) for k in keys]
            defaults = {}
            if self.character:
                defaults["illustration"] = self._current(db, "illustration")
                if self.item:
                    defaults["realtime"] = self._current(db, "realtime")
            return dict(
                character=self.character,
                version=self.version if self.version != "*" else None,
                presets=rows,
                defaults=defaults,
            )

    def save(self, id, name, source, options=None, revision=None, expected=0):
        key = catalog.key(id)
        if key in PRESETS:
            raise ValueError("内置风格只读，请另取名称")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
            raise ValueError("请输入 1 到 64 字的预设名")
        if type(expected) is not int or expected < 0:
            raise ValueError("更新预设应指定当前修订号 --expected")
        patch = _object(options) if options is not None else {}
        if patch.keys() & MAPPING:
            raise ValueError("材质匹配与配色请用 adapt 单独保存到角色")
        with _database(self.root, True) as db:
            # Never clone a resolved look: it includes the source actor's material rules.
            seed = self._read(db, source, revision)
            if expected and self._read(db, key)["base"] != seed["base"]:
                raise ValueError("修改基础风格请另存为新预设")
            overrides = {**seed.get("overrides", {}), **patch}
            cfg = checked(
                seed["base"], seed["engine"], {**seed["settings"], **overrides}
            )
            row = dict(
                seed,
                id=key,
                name=name.strip(),
                settings=cfg,
                builtin=False,
                overrides=overrides,
            )
            row.pop("revision")
            seq = _append(db, "preset", key, row, expected)
            return self._resolve(db, dict(row, revision=seq))

    def adapt(self, id, options, expected=None):
        with _database(self.root, True) as db:
            row = self._read(db, id)
            scope = self._scope(row["base"])
            cfg = _object(options)
            seq = _append(db, "adapter", scope, cfg, expected)
            resolved = self._resolve(db, PRESETS[row["base"]])
            if not resolved["compatible"]:
                raise ValueError(resolved["reason"])
            return dict(resolved, generation=seq)

    def apply(self, id, revision=None, options=None, expected=None):
        self._scope("default")
        with _database(self.root, True) as db:
            row = self._resolve(db, self._read(db, id, revision), options)
            if not row["compatible"]:
                raise ValueError(row["reason"])
            scope = self._scope(row["channel"])
            seq = _append(db, "default", scope, row, expected)
            return dict(row, generation=seq, custom=True)

    def reset(self, channel, expected=None):
        if channel not in ("realtime", "illustration"):
            raise ValueError("选择 realtime 或 illustration")
        with _database(self.root, True) as db:
            _append(db, "default", self._scope(channel), None, expected)
            return self._current(db, channel)

    def history(self, id):
        with _database(self.root, False) as db:
            row = self._read(db, id)
            return dict(
                revisions=[
                    self._resolve(db, self._read(db, id, r))
                    for r in range(row["revision"], 0, -1)
                ]
            )


def arguments(p):
    p.add_argument(
        "action", choices=["list", "show", "save", "adapt", "apply", "reset", "history"]
    )
    p.add_argument("--character")
    p.add_argument("--version")
    p.add_argument("--id", help="风格 ID")
    p.add_argument(
        "--channel", choices=["realtime", "illustration"], help="读取或重置角色默认值"
    )
    p.add_argument("--name")
    p.add_argument("--from", dest="source", help="另存时的来源风格 ID")
    p.add_argument("--revision", type=int)
    p.add_argument("--expected", type=int, help="写入前的修订号，避免覆盖并发修改")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--options", help="参数 JSON 对象")
    group.add_argument("--profile", help="参数 JSON 文件")


def api(action, character=None, version=None, profile=None, **fields):
    lib = Library(character, version)
    params = {k: v for k, v in fields.items() if v is not None}
    if profile is not None:
        if "options" in params:
            raise ValueError("请在 options 与 profile 中任选一项")
        params["options"] = profile if isinstance(profile, dict) else read(profile)
    if "options" in params:
        params["options"] = _object(params["options"])
    if action == "list":
        return lib.listing(**params)
    if action == "show" and "channel" in params:
        return lib.current(**params)
    if action not in ("show", "save", "adapt", "apply", "reset", "history"):
        raise ValueError("未知风格操作")
    return getattr(lib, action)(**params)
