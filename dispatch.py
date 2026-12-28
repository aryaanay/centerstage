import argparse
import json
from pathlib import Path
import sys

import engine
import native

ROOT = Path(__file__).resolve().parent / ".local"

def main():
    parser = argparse.ArgumentParser(description="Synthetic local text only")
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ["doctor","demo","list"]:
        subs.add_parser(name)
    run = subs.add_parser("run")
    run.add_argument("--wait", type=int, default=0, help="Seconds to wait for available memory (0-86400)")
    add = subs.add_parser("add")
    add.add_argument("prompt")
    add.add_argument("--project",default="demo")
    for name in ["show","cancel","open","recheck","retry-preflight"]:
        p = subs.add_parser(name)
        p.add_argument("id")
        if name == "open":
            p.add_argument("--tui",action="store_true")
    args = parser.parse_args()
    q = engine.Queue(ROOT)
    match args.command:
        case "doctor":
            native.check()
            print("Pinned files present. Available MiB", native.free_mb())
        case "add":
            print(q.add(args.project,args.prompt))
        case "demo":
            for prompt in [engine.MATH,engine.WRITE]:
                print(q.add("demo",prompt))
        case "run":
            native.fence()
            if not 0 <= args.wait <= 86400:
                parser.error("wait must be between 0 and 86400 seconds")
            q.drain(native.OpenCode(),args.wait)
            for task in q.tasks():
                print(task.id,task.status,task.verification)
            return int(any(t.status in ("failed","needs_attention") for t in q.tasks()))
        case "list":
            for task in q.tasks():
                print(task.id,task.project,task.status,task.verification,task.session)
        case "show":
            task = q.get(args.id)
            history = list(q.db.execute("SELECT stamp,status,detail FROM events WHERE id=? ORDER BY rowid",(task.id,)))
            print(json.dumps(dict(vars(task),events=history),indent=2))
        case "recheck":
            q.recheck(args.id)
        case "retry-preflight":
            q.retry_preflight(args.id)
        case "cancel":
            q.cancel(args.id)
        case "open":
            with q.slot():
                t = q.get(args.id)
                if t.status != "finished":
                    raise ValueError("No confirmed result")
                native.check()
                native.fence()
                root = q.directory(t)
                print(json.dumps(native.reopen(root,t.session,t.answer,t.prompt,t.message)))
                if args.tui:
                    return native.sp.call([native.OC,"--standalone","--session",t.session],
                                          cwd=root,env=native.profile(root))

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")
