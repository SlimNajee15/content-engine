"""CLI: python -m indexer run|status"""
from __future__ import annotations

import argparse
import sys

from . import (db, describe, export, frames, proxy, register, retakes, segment, sessions,
               transcribe)

STEPS = ["register", "sessions", "proxy", "transcribe", "segment", "frames", "describe",
         "retakes", "export"]


def cmd_run(args) -> None:
    con = db.connect()
    steps = args.steps.split(",") if args.steps else STEPS
    ids = None
    if "register" in steps:
        print("[register]")
        new = register.run(con, limit=args.limit)
        # --limit / --new-only restrict later steps to just the files registered now
        if args.limit is not None or args.new_only:
            ids = new
    if args.ids:
        ids = [int(i) for i in args.ids.split(",")]
    if "sessions" in steps:
        print("[sessions]")
        sessions.run(con)
    if "proxy" in steps:
        print("[proxy]")
        proxy.run(con, ids, force=args.force)
    if "transcribe" in steps:
        print("[transcribe]")
        transcribe.run(con, ids, force=args.force)
    if "segment" in steps:
        print("[segment]")
        segment.run(con, ids, force=args.force)
    if "frames" in steps:
        print("[frames]")
        frames.run(con, ids, force=args.force)
    if "describe" in steps:
        print("[describe]")
        describe.run(con, ids, force=args.force, dry_run=args.dry_run,
                     batch=False if args.no_batch else None)
    if "retakes" in steps:
        print("[retakes]")
        retakes.run(con, ids)
    if "export" in steps:
        print("[export]")
        export.run(con)


def cmd_status(args) -> None:
    con = db.connect()
    q = lambda s: con.execute(s).fetchone()[0]
    print(f"files:        {q('SELECT COUNT(*) FROM files')}")
    print(f"sessions:     {q('SELECT COUNT(*) FROM sessions')}")
    print(f"proxied:      {q('SELECT COUNT(*) FROM files WHERE proxy_path IS NOT NULL')}")
    print(f"transcribed:  {q('SELECT COUNT(*) FROM files WHERE transcribed_at IS NOT NULL')}")
    print(f"moments:      {q('SELECT COUNT(*) FROM moments')}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="indexer")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--new-only", action="store_true", help="only process files new this run")
    r.add_argument("--limit", type=int, help="register at most N new files")
    r.add_argument("--steps", help=f"comma list from {','.join(STEPS)}")
    r.add_argument("--ids", help="comma list of file ids for later steps")
    r.add_argument("--force", action="store_true", help="reprocess even if done")
    r.add_argument("--no-batch", action="store_true",
                   help="describe: one call at a time (full price, no waiting) instead of the half-price batch")
    r.add_argument("--dry-run", action="store_true",
                   help="describe: write what would be sent to <cache>\\describe_preview, send nothing")
    r.set_defaults(func=cmd_run)
    s = sub.add_parser("status")
    s.set_defaults(func=cmd_status)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
