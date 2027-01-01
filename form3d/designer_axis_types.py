"""Primitive fields and identifiers shared by hair-axis editing and geometry."""

import re

from .validation import fields, require

GROUPS = ("front", "temple", "side", "back", "crown")
NAMES = dict(zip(GROUPS, ("刘海", "鬓发", "侧发", "后发", "顶发")))
FORMAT = "form3d-hair-axes/1"
EMPTY = {"format": FORMAT, "axes": []}


def number(x):
    return type(x) in (int, float) and -1e6 < x < 1e6


def vector(x, n):
    return isinstance(x, list) and len(x) == n and all(map(number, x))


def identifier(x):
    return isinstance(x, str) and re.fullmatch(r"[\w.-]{1,64}", x)


def rows_by_id(rows):
    require(isinstance(rows, list) and len(rows) <= 512, "每个草稿最多 512 条轴线")
    found = {}
    for row in rows:
        fields(
            row,
            "id label group parent at node points front back side mirror showFrom section flow",
        )
        key = row.get("id")
        require(identifier(key) and key not in found, f"中轴编号无效或重复 {key}")
        found[key] = row
    return found
