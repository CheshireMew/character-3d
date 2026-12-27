"""python -m form3d --db scene.f3d --file job.json"""
import argparse
import json
from pathlib import Path
import sys

from .project import encode


def run(session, line):
    try:
        job = json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        if isinstance(job, list):
            if not job:
                raise ValueError("请求列表为空")
            steps = []
            for request in job:
                steps.append(session.call(request))
                if not steps[-1]["ok"]:
                    break
            result = dict(ok=steps[-1]["ok"], steps=steps)
        else:
            result = session.call(job)
        print(encode(result), flush=True)
        return result["ok"]
    except (ValueError, TypeError, OSError) as exc:
        print(encode(dict(ok=False, error=dict(code="json", message=str(exc)))), flush=True)
        return False


def main():
    if sys.argv[1:2] == ["studio"]:
        from .studio import cli
        return cli(sys.argv[2:])
    from .session import Session
    parser = argparse.ArgumentParser(prog="form3d")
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
            line = args.file.read_text(encoding="utf-8-sig") if args.file else args.json or sys.stdin.read()
        except OSError as exc:
            print(encode(dict(ok=False, error=dict(code="input", message=str(exc)))))
            return 2
        return 0 if run(session, line) else 1


if __name__ == "__main__":
    sys.exit(main())
