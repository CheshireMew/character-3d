"""Compatibility entry point for saved scripts using the original preset."""


def nocturne():
    from .designer_strands_presets import preset

    return preset("nocturne")
