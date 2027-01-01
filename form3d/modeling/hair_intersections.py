"""Exact intersection evidence for strand constraints."""


def exact(row):
    return row["at_mark"] == "visible" and row["status"] == "matched"
