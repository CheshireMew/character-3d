"""The operation and its public arguments are registered together."""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Command:
    fields: str
    run: Callable

    @property
    def scoped(self):
        # Other operations use "protect" for local masks or comparison rules.
        return {"editable", "protect"}.issubset(self.fields.split())


def group(fields, run):
    return {name: Command(args, run) for name, args in fields.items()}
