"""Manage the active Designer project, its identity and associated preview resources."""
from pathlib import Path
import secrets

from . import designer_api as api
from .designer_packets import MeshPack
from .designer_routes import dispatch
from .project import Project
from .project_storage import project_file
from .validation import fields, require

HOME = Path(__file__).resolve().parent.parent / "artifacts" / "form3d-designer"


class Workspace:
    def __init__(self, path=None, template="sick", home=HOME):
        self.home, self.initial, self.template = Path(home), path, template
        self.library = None
        self.db = self.mesh = self.current = None
        self.session = secrets.token_hex(10)

    def close(self):
        if self.library:
            self.library.close()
        if self.db:
            self.db.close()

    def load(self, path=None, template=None):
        db = Project(path or ":memory:")
        try:
            current = (
                api.state(db, compact=True)
                if path and Path(path).is_file()
                else api.create(db, template or self.template)
            )
            require(db.scene(current["rev"]), "工程中没有可查看的部件", "unsupported")
            mesh = MeshPack(db, current["base"])
        except Exception:
            db.close()
            raise
        self.close()
        from .designer_looks import Library

        self.library = Library(self.home, current["template"])
        self.db, self.mesh, self.current = db, mesh, current
        self.session = secrets.token_hex(10)

    def sync(self):
        if not self.db:
            self.load(self.initial)
        elif self.db.head != self.current["rev"]:
            current = api.state(self.db, compact=True)
            if self.mesh.base != current["base"]:
                from .designer_looks import Library

                self.library.close()
                self.library = Library(self.home, current["template"])
                self.mesh = MeshPack(self.db, current["base"])
            self.current = current

    def axes_rev(self):
        from .designer_hair_axes import latest_revision
        return latest_revision(self.db.connect()) if self.db else 0

    def info(self):
        path = self.db.path if self.db.path != ":memory:" else ""
        return dict(self.current, session=self.session, axes_rev=self.axes_rev(),
                    path=path, project=Path(path).stem if path else "")

    def model(self):
        return {
            **self.info(),
            "parts": self.mesh.parts,
            "catalog": self.mesh.catalog,
            **self.mesh.packet(self.db.scene(self.current["rev"]), self.db.design(self.current["rev"])),
        }

    def save_as(self, data):
        path = self.named(data["name"])
        self.home.mkdir(parents=True, exist_ok=True)
        require(not path.exists(), "同名工程已存在，请换一个名字", "exists")
        # Commit a pending edit to the copy only. Validate before reserving a file.
        copy = Project(":memory:")
        try:
            self.db.connect().backup(copy.connect(create=True))
            copy.expect(data["if_rev"])
            from .designer_hair_axes import latest_revision
            axes = latest_revision(copy.connect())
            require(axes == data.get("if_axes_rev", axes), "复制时中轴草稿已更新，请重新载入", "stale", axes_rev=axes)
            copy.pending_images.update(self.db.pending_images)
            if data.get("structure"):
                from .modeling import edit
                self.structure_draft(data)
                edit(copy, dict(if_rev=data["if_rev"], **data["structure"], activate=True))
            else:
                api.apply(copy, self.current, data)
            copy.save_copy(path)
            # Unsaved images in undo history aren't part of the SQLite backup.
            pending = dict(copy.pending_images)
        finally:
            copy.close()
        self.load(path)
        self.db.pending_images.update(pending)

    def structure_draft(self, data):
        fields(data["structure"], "steps label")
        fields(data, "session if_rev structure name meta format if_axes_rev")
        require(data["structure"].get("steps"), "缺少结构步骤")

    def named(self, name):
        return project_file(self.home, name)

    def handle(self, path, data=None):
        return dispatch(self, path, data)
