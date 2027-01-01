"""python -m form3d --db scene.f3d --file job.json"""
import argparse
import json
from pathlib import Path
import sys

from .serialization import encode


def run(session, line):
    from .session import BATCH_STOPS
    try:
        job = json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        if isinstance(job, list):
            if not job:
                raise ValueError("请求列表为空")
            steps = []
            for request in job:
                steps.append(session.call(request))
                if not steps[-1]["ok"] or steps[-1].get("state") in BATCH_STOPS:
                    break
            result = dict(ok=steps[-1]["ok"], steps=steps, remaining=len(job)-len(steps))
            if isinstance(steps[-1].get("state"), str):
                result["state"] = steps[-1]["state"]
        else:
            result = session.call(job)
        print(encode(result), flush=True)
        return result["ok"] and result.get("state")!="fail" and not result.get("remaining",0)
    except (ValueError, TypeError, OSError) as exc:
        print(encode(dict(ok=False, error=dict(code="json", message=str(exc)))), flush=True)
        return False


def main():
    if sys.argv[1:2] == ["bob-viewer"]:
        from .bob_viewer import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["lock-viewer"]:
        from .lock_viewer import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["designer-mcp"]:
        from .designer_mcp import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["designer"]:
        from .designer_web import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["studio"]:
        from .studio import cli
        return cli(sys.argv[2:])
    from .session import Session
    if sys.argv[1:2] == ["hair"]:
        from .hair.api import document_request
        database, request = document_request(sys.argv[2:])
        sys.stdout.reconfigure(encoding="utf-8")
        with Session(database) as session:
            return 0 if run(session, encode(request)) else 1
    parser = argparse.ArgumentParser(prog="form3d", epilog="传入含 sources 的角色资料即可自动建模和复查。已有工程传 {} 继续。字段见 schema。")
    parser.add_argument("--db", default=":memory:", help="本地 .f3d 文件，省略时仅在内存里运行")
    one = parser.add_mutually_exclusive_group()
    one.add_argument("--file", type=Path, help="UTF-8 请求或请求数组，路径相对于工作目录")
    one.add_argument("--serve", action="store_true", help="常驻，每行一个 JSON 请求")
    one.add_argument("--json", help="内联 JSON 请求，也可从标准输入读取")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8-sig")
    with Session(args.db) as session:
        if args.serve:
            for line in sys.stdin:
                if line.strip():
                    run(session, line)
            return 0
        try:
            line = args.file.read_text(encoding="utf-8-sig") if args.file else args.json or (
                "{}" if args.db!=":memory:" and sys.stdin.isatty() else sys.stdin.read())
            if not line.strip() and args.db!=":memory:" and not args.file and args.json is None:
                line="{}"
        except (OSError, UnicodeError) as exc:
            print(encode(dict(ok=False, error=dict(code="input", message=str(exc)))))
            return 2
        return 0 if run(session, line) else 1


if __name__ == "__main__":
    sys.exit(main())
