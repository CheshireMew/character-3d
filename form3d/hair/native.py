"""HairDeck cards in a Form3D scene. The vendor owns all ring and face construction."""


import numpy as np


from ..validation import fields, require, vec

from .native_cards import RELEASE, SOURCE, LOCK, STAGES, SPACES, backend as backend, read_cards, sequence as sequence, world as world, mesh_card, scalp_spec, surface_margin, make, geometry_result


def schema():
    return {
        "release": RELEASE,
        "mesher": "hairdeck.cards.mesh.card_mesh_vf",
        "input": "One of path (cards JSON), cards (array), locks (authored, requires scalp).",
        "cards": "shape square|triangle, seq Nx8 in metres, optional colors Bx3 sRGB",
        "space": list(SPACES),
        "default_space": SPACES[0],
        "center_mm": "translation after rotation",
        "locks": LOCK.split(),
        "stages": list(STAGES),
        "scalp": "center_mm radii_mm",
        "tip_mm": "optional [width, thickness] for the last authored station, before native meshing",
        "protect_through": "0..1 of arc length held from combed to curled",
        "guides": "Read saved geometry only. mode center|edges|both. Optional out is SVG.",
        "check": "rev or path. glb is an optional static indexed GLB for comparison.",
    }


def parts(row):
    fields(row, "kind " + SOURCE)
    require(isinstance(row["id"], str) and row["id"], "发片组需要名称")
    require(
        len({"path", "cards", "locks"} & row.keys()) == 1,
        "path、cards 和 locks 只能选一个",
    )
    if "locks" in row:
        fields(
            row,
            "kind id locks scalp samples material gravity spacing_mm stage color locked",
        )
        from .native_groom import groom

        yield from groom(row)
        return
    fields(row, "kind id path cards space center_mm color scalp locked")
    items = read_cards(row["path"]) if "path" in row else row["cards"]
    require(isinstance(items, list) and items, "cards 需要非空数组")
    center = vec(row.get("center_mm", [0, 0, 0]))
    if "scalp" in row:
        scalp_spec(row["scalp"])
    for i, item in enumerate(items):
        yield make(
            f"{row['id']}.{i:03d}",
            item,
            row.get("space", SPACES[0]),
            center,
            row.get("color"),
            locked=row.get("locked", True),
            deck=row["id"],
            group="import",
            stage="source",
            index=i,
            constraints={"solved": False},
            scalp=row.get("scalp"),
        )


def audit(scene):
    details, failed, review = {}, [], []
    for name, part in scene.items():
        meta = part.origin or {}
        if meta.get("kind") != "hairdeck":
            continue
        v, f, _ = mesh_card(meta["_card"], meta["space"], vec(meta["center_mm"]))
        result = geometry_result(v, f, part.v, part.f)
        if meta.get("scalp"):
            margin = surface_margin(part.v, part.f, meta["scalp"])
            result["scalp_margin_mm"] = margin
            result["passed"] &= margin >= -1e-6
        if "edge_fit" in meta:
            from .native_groom import projections

            recipe = meta["_recipe"]
            seen = projections(recipe, part.v, np.linspace(0, 1, len(part.v) // 4))
            result["projected_edges"] = seen
            missing = any(r.get("matches") == 0 for r in seen.values())
            if "max_error_px" in recipe:
                limit = recipe["max_error_px"]
                result["passed"] &= not missing and all(
                    r.get("max_px", 0) <= limit for r in seen.values()
                )
            if missing or meta["edge_fit"].get("review"):
                review.append(name)
        if not result["passed"]:
            failed.append(name)
        details[name] = result
    require(details, "当前修订没有 HairDeck 原生发片")
    return {
        "count": len(details),
        "parts": details,
        "failed": failed,
        "review": review,
        "state": "fail" if failed else "review" if review else "measured",
    }


def check(db, q):
    if "path" in q:
        fields(q, "op path space center_mm glb")
        src = dict(
            kind="hairdeck",
            id="card",
            **{k: q[k] for k in ("path", "space", "center_mm") if k in q},
        )
        items = list(parts(src))
        require("glb" in q, "比较外部发片需要配套 glb。检查工程时请用 rev")
        from .native_glb import compare

        return compare(items, q["glb"])
    fields(q, "op rev glb")
    rev = q.get("rev", db.head)
    scene = db.scene(rev)
    result = audit(scene)
    if "glb" in q:
        from .native_glb import compare

        external = compare(
            [scene[name] for name in result["parts"]], q["glb"], by_name=True
        )
        result["glb"] = external
        if external["state"] == "fail" or (
            external["state"] == "review" and not result["failed"]
        ):
            result["state"] = external["state"]
    return dict(rev=rev, **result)
