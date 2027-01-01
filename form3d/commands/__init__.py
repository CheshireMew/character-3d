"""Static operation registry shared by the CLI, MCP and Python clients."""

from . import authoring, delivery, hair, review, scene, studio
from .registry import Command

BATCH_STOPS = ("fail", "pending", "review")


def _describe(session, q):
    from .schema import describe

    return describe(COMMANDS, BATCH_STOPS)


def _register(*groups):
    registered = {"schema": Command("", _describe)}
    for group in groups:
        duplicate = registered.keys() & group.COMMANDS.keys()
        if duplicate:
            raise ValueError(f"Duplicate Form3D commands: {sorted(duplicate)}")
        registered.update(group.COMMANDS)
    return registered


OPERATIONS = _register(authoring, hair, studio, review, delivery, scene)
COMMANDS = {name: command.fields for name, command in OPERATIONS.items()}
