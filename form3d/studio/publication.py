"""Serialize short local commits. Staging and destinations share a volume."""
from contextlib import contextmanager
import json
import os
import shutil
from pathlib import Path
import uuid


@contextmanager
def exclusive(path):
    # The OS releases the lock when a process exits. Never unlink a lock
    # another writer might already have opened.
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("另一个进程正在提交，请刷新后重试") from exc
        yield


def file_version(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return "-"
    return f"{info.st_size}:{info.st_mtime_ns}"


def save_direction(path, inputs, expected, plan):
    """Serialize the browser and CLI writers, with a version for legacy files too."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with exclusive(path.with_suffix(".lock")):
        def check():
            stamp = file_version(path)
            revision = json.loads(path.read_text(encoding="utf-8-sig")).get("_revision", "") if stamp != "-" else ""
            sources = [file_version(Path(file)) for file in inputs]
            if "-" in sources or expected != [*sources, stamp, revision]:
                raise ValueError("这段表演或编排已更新，请重新载入后再保存")
        check()
        revision = uuid.uuid4().hex
        staged = path.with_suffix(".pending")
        with staged.open("w", encoding="utf-8") as stream:
            json.dump(dict(plan, _revision=revision), stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        check()
        os.replace(staged, path)
        return [*expected[:len(inputs)], file_version(path), revision]


if __name__ == "__main__":
    import sys
    try:
        print(json.dumps(save_direction(**json.load(sys.stdin))))
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))


class PerformanceFiles:
    """The face document is the commit marker consumed by Studio's take list."""
    def __init__(self, folder, source, name):
        self.targets = [folder / (name + ext) for ext in (".srt", ".wav", ".face.json")]
        self.source = source / self.targets[-1].name
        self.lock = folder / ".compose.lock"
        self.stage = folder / (".compose-" + name)
        self.owner = self.stage / ".form3d-transaction"

    def _recover(self):
        if not self.stage.is_dir() or not any(self.stage.iterdir()):
            return
        if not self.owner.is_file() or self.owner.read_text(encoding="utf8") != self.targets[-1].name:
            raise ValueError("临时目录归属不明，请换用新名称")
        # Reclaim only links to our own incomplete transaction. Never unlink
        # a colliding file or a file replaced externally after interruption.
        marker = self.stage / self.targets[-1].name
        done = marker.is_file() and self.targets[-1].is_file() and marker.samefile(self.targets[-1])
        if not done:
            for dest in self.targets[:-1]:
                staged = self.stage / dest.name
                if staged.is_file() and dest.is_file() and staged.samefile(dest):
                    dest.unlink()
        for dest in self.targets:
            (self.stage / dest.name).unlink(missing_ok=True)
        self.owner.unlink()
        self.stage.rmdir()

    def _check(self):
        self._recover()
        if any(p.exists() for p in (*self.targets, self.source)):
            raise ValueError("已有同名字幕、录音或表演，请用新名称")

    def check_available(self):
        with exclusive(self.lock):
            self._check()

    def publish(self, wav, subtitles, performance):
        with exclusive(self.lock):
            self._check()
            # An empty stage can remain if the writer exited immediately
            # before creating or immediately after removing its marker.
            self.stage.mkdir(exist_ok=True)
            with self.owner.open("x", encoding="utf8") as marker:
                marker.write(self.targets[-1].name)
            try:
                sub, sound, face = [self.stage / p.name for p in self.targets]
                sub.write_text(subtitles, encoding="utf-8-sig")
                shutil.copyfile(wav, sound)
                face.write_text(json.dumps(performance, ensure_ascii=False, indent=1,
                                           allow_nan=False), encoding="utf-8")
                for dest in self.targets:
                    # Hard links fail on collision instead of overwriting a file
                    # created between validation and commit.
                    os.link(self.stage / dest.name, dest)
            finally:
                self._recover()
