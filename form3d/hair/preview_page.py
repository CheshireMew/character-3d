"""Inline shared controls and styling into each standalone hair page."""

import json
import re
from pathlib import Path

import numpy as np

from ..serialization import b64

_HERE = Path(__file__).resolve().parent
_INCLUDE = re.compile(r"/\* include: ([a-z_]+\.(?:js|css)) \*/")


def encoded(array, dtype):
    return b64(np.asarray(array, dtype=dtype).tobytes())


def page(template, data):
    html = (_HERE.parent / template).read_text(encoding="utf8")
    html = _INCLUDE.sub(lambda m: (_HERE / m[1]).read_text(encoding="utf8").rstrip(), html)
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return html.replace("/*DATA*/", payload).encode("utf8")
