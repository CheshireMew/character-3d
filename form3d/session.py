"""Single command boundary for Python, one-shot jobs and persistent clients."""

from .commands import BATCH_STOPS as BATCH_STOPS, COMMANDS as COMMANDS, OPERATIONS
from .validation import Problem, fields, require
from .project import Project
from .view import Renderer


class Session:
    def __init__(self, path=":memory:"):
        self.project = Project(path)
        self.renderer = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.renderer is not None:
            self.renderer.close()
        self.project.close()

    def get_renderer(self):
        if self.renderer is None:
            self.renderer = Renderer()
        return self.renderer

    def execute(self, request):
        require(isinstance(request, dict), "请求需为对象")
        op = request.get("op", "build")
        require(op in OPERATIONS, "未知命令，使用 schema 查询")
        command = OPERATIONS[op]
        fields(request, "op " + command.fields)
        if command.scoped and ("editable" in request or "protect" in request):
            with self.project.limit_changes(request):
                return command.run(self, request)
        return command.run(self, request)

    def call(self, request):
        try:
            return dict(ok=True, **self.execute(request))
        except Problem as exc:
            error = dict(code=exc.code, message=str(exc), **exc.details)
        except KeyError as exc:
            error = dict(code="missing", message=f"缺少字段或部件 {exc}")
        except FileExistsError as exc:
            error = dict(code="exists", message=f"输出已存在 {exc.filename}" if exc.filename else str(exc))
        except FileNotFoundError as exc:
            error = dict(code="not_found", message=str(exc))
        except (ValueError, TypeError, IndexError, AttributeError, OverflowError) as exc:
            error = dict(code="invalid", message=str(exc))
        except Exception as exc:
            error = dict(code="runtime", message=f"{type(exc).__name__}: {exc}")
        return dict(ok=False, error=error)
