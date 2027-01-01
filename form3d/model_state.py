"""Revision metadata shared by modelling, project history and Designer."""
from .validation import require

SECTIONS = ("guards", "choices", "traces", "links", "recipes", "motion")


def state_at(db, rev):
    info = db.version(rev)[1]
    if "modeling_from" in info:
        rev = info["modeling_from"]
        info = db.version(rev)[1]
    state = {section: info.get("modeling", {}).get(section, {}) for section in SECTIONS}
    for section in ("guards", "choices"):
        for row in state[section].values():
            if row["rev"] == "result":
                row["rev"] = rev
    return state


def merge_state(db, base, ours, theirs, info):
    if "modeling" not in ours and "modeling" not in theirs:
        return
    combined = state_at(db, base)
    for section, rows in combined.items():
        one, two = [item.get("modeling", combined)[section] for item in (ours, theirs)]
        for key in one.keys() | two.keys() | rows.keys():
            left, right, old = one.get(key), two.get(key), rows.get(key)
            require(left == right or left == old or right == old, "两个提案修改了同一条建模记录",
                    "conflict", section=section, id=key)
            selected = right if left == old else left
            if selected is None:
                rows.pop(key, None)
            else:
                rows[key] = selected
    info["modeling"] = combined


def restore_state(db, expected, rev, info):
    prior, target = state_at(db, expected), state_at(db, rev)
    if any(prior.values()) or any(target.values()):
        for section in ("guards", "choices"):
            target[section].update(prior[section])
        info["modeling"] = target
