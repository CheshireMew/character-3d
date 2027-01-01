"""Read reconstruction inputs and summarize mesh contacts."""

import json
from collections import Counter
from pathlib import Path

from .validation import require


def asset_path(directory, pattern):
    files = list(Path(directory).glob(pattern))
    require(len(files) == 1, "重建目录需要一份对应的清单和一份 GLB", pattern=pattern)
    return files[0]


def manifest(directory):
    info = json.loads(asset_path(directory, "*-3D.json").read_text("utf8"))
    require(
        info["format"] == "form3d.hair-reconstruction.1" and set(info["cameras"]) == set("FQSHB"),
        "需要五视图发束重建目录",
    )
    return info


def counts(rows):
    matched = [c for c in rows if c["status"] == "matched"]
    pair = Counter(c["status"] for c in rows)
    at = Counter(c["at_mark"] for c in rows)
    return {
        "total": len(rows),
        "pair": {k: pair[k] for k in ("matched", "reversed", "no_overlap", "unresolved")},
        "at_mark": {
            k: at[k]
            for k in (
                "visible",
                "reversed",
                "hidden",
                "ambiguous",
                "no_overlap",
                "unresolved",
            )
        },
        "matched_at_mark": sum(c["at_mark"] == "visible" for c in matched),
        "matched_any_sample": sum(c.get("visible_samples", 0) > 0 for c in matched),
    }
