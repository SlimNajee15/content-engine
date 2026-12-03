"""Concept -> PROPOSAL (content plan) -> creative director shapes it -> render. Never renders unasked.

    .venv\\Scripts\\python -m indexer.make --concept 2 [--seconds 45-80] [--notes "open on the shower story"]
        -> AI picks the clips (whole sentences), drafts the board, and writes a readable content plan to
           <Content Engine folder>\\Concepts\\<slug>_plan.md. Nothing is cut or rendered.
    .venv\\Scripts\\python -m indexer.make --concept 2 --slug <slug> --notes "..."   # story notes: re-pick clips
    .venv\\Scripts\\python -m indexer.revise <slug> "make the title shorter"        # look notes: edit the board
    .venv\\Scripts\\python -m indexer.make --render <slug>                           # only after the go-ahead
        -> render, level audio, _POST file + preview, quality/taste/privacy checks, posting kit.
"""
from __future__ import annotations

import argparse
import sys

from . import db
from .config import DEFAULT_BRAND, REPO


def propose(concept_id: int, slug: str | None = None, seconds: str = "60-150", provider: str | None = None,
            notes: str = "", days: list[int] | None = None) -> str:
    from .contentplan import write_content_plan
    from .draft import draft
    from .script import script
    con = db.connect()
    c = con.execute("SELECT title, hook FROM concepts WHERE id=?", (concept_id,)).fetchone()
    print(f"[1/3] writing the script from your own words for concept {concept_id}: {c[0]}")
    slug, ranges = script(concept_id, slug, seconds, provider, notes, days)
    print("[2/3] drafting the board")
    import json as _json
    sel = _json.loads((REPO / "projects" / slug / "selection.json").read_text(encoding="utf-8"))
    draft(slug, ranges, f"{c[0]}. Hook idea: {c[1]}\nThe one thing the viewer must learn: {sel.get('lesson', '')} "
          "(make the graphics EXPLAIN this: show how it works)" + (f"\nCreative director's notes: {notes}" if notes else ""),
          provider=provider)
    con.execute("UPDATE concepts SET status='in development' WHERE id=? AND status='proposed'", (concept_id,))
    con.commit()
    print("[3/3] writing the content plan")
    path = write_content_plan(slug)
    print(f"  PROPOSAL ready (nothing rendered): {path}")
    return slug


def render_approved(slug: str, brand: str = DEFAULT_BRAND, provider: str | None = None) -> None:
    from .plan import build_plan, render
    from .postkit import postkit
    from .qc import check
    build_plan(slug, brand)
    check(render(slug), REPO / "projects" / slug / "plan.json")
    postkit(slug, provider=provider)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--concept", type=int, help="write a proposal (content plan) for this concept")
    g.add_argument("--render", metavar="SLUG", help="render a proposal the creative director approved")
    g.add_argument("--stills", metavar="SLUG", help="3 stills on the real footage (hook, diagram, payoff) to approve the look")
    ap.add_argument("--slug")
    ap.add_argument("--seconds", default="60-150")
    ap.add_argument("--notes", default="", help="creative-director notes on the story")
    ap.add_argument("--days", default="", help="extra shoot days the script may pull your lines from, e.g. 1,12")
    ap.add_argument("--brand", default=DEFAULT_BRAND)
    ap.add_argument("--provider")
    a = ap.parse_args()
    if a.render:
        render_approved(a.render, a.brand, a.provider)
    elif a.stills:
        from .plan import stills
        stills(a.stills, a.brand)
    else:
        propose(a.concept, a.slug, a.seconds, a.provider, a.notes, [int(x) for x in a.days.split(",") if x.strip()])


if __name__ == "__main__":
    main()
