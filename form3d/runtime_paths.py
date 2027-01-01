"""Locations shared by command-line, Studio and standalone conversion tools."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def settings():
    path = ROOT / "local.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
