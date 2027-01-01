"""Validate the input versions for Studio comparisons."""

from ..validation import require
from . import catalog as reg


def readable(item):
    # Advancing the project head cannot alter the archived GLB's bytes.
    # This exception is local to inspection and never permits playback.
    if item["changed"] != ["revision"] or item.get("followActive"):
        reg.require_ready(item)


def check_inputs(items):
    for item in items:
        current = reg.status(item["character"], item["version"])
        readable(current)
        require(
            current["files"] == item["files"]
            and current.get("project") == item.get("project")
            and current["currentHead"] == item["currentHead"],
            "对比期间登记信息发生变化，请重新核对",
        )
        require(not item.get("followActive") or current["active"], "对比期间活动版本已切换")
