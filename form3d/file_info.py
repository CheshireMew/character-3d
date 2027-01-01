"""File identity used by projects, reference inputs and playback."""

from pathlib import Path


def stamp(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("缺少有效文件 " + str(path))
    info = path.stat()
    return dict(path=str(path), size=info.st_size, mtime=str(info.st_mtime_ns))


def stale(design):
    return changed_files(design.get("_files", {}))


def changed_files(files):
    changed = []
    for tag, old in files.items():
        try:
            if stamp(old["path"]) == old:
                continue
        except (OSError, ValueError):
            pass
        changed.append(tag)
    return changed
