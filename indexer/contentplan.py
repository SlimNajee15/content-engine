"""The content plan: a readable proposal for one video, for the creative director to shape BEFORE anything
is cut or rendered. Built from the board (<Content Engine folder>\\Boards\\<slug>.xlsx) and the AI's reasoning.

    .venv\\Scripts\\python -m indexer.contentplan <slug>     -> <Content Engine folder>\\Concepts\\<slug>_plan.md

Rewritten automatically by `indexer.make` and `indexer.revise`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import db
from .board import BOARDS, parse_json, read_board
from .config import CONCEPTS, REPO, safe_output
from .privacy import flags

LOOK = {"stacked": "graphic on top, speaker in a window below", "aroll": "speaker full screen",
        "cover": "your voice over full-screen b-roll / animation",
        "twoshot": "both people full frame", "card": "end card"}
GRAPHIC = {"Pieces": "puzzle pieces", "StackHouse": "steps stacking into a house", "Ceiling": "ceiling diagram",
           "Radial": "ring of considerations", "EndCard": "closing lines + logo", "Showcase": "real b-roll shots",
           "PlanOverlay": "two plans overlaid", "WordBurst": "burst of words", "Chain": "chain reaction of steps",
           "Compare": "side-by-side comparison", "BeforeAfter": "before -> after", "Quote": "quote on screen",
           "Stat": "big number counting up"}


def _graphic(vis: str, params: dict) -> str:
    if not vis or vis == "none":
        return "no graphic"
    what = GRAPHIC.get(vis, vis)
    detail = ""
    if vis == "Showcase":
        detail = ": " + ", ".join(c.get("label", "?") for c in params.get("clips", []))
    elif vis in ("Radial",):
        detail = ": " + ", ".join(params.get("nodes", []))
    elif vis == "Compare":
        detail = f": {params.get('left')} vs {params.get('right')}"
    elif vis == "BeforeAfter":
        detail = f": {params.get('before')} -> {params.get('after')}"
    elif vis == "Stat":
        detail = f": {params.get('prefix', '')}{params.get('value')}{params.get('suffix', '')} {params.get('label', '')}"
    elif vis == "EndCard":
        detail = f": \"{params.get('line1', '')} {params.get('line2', '')}\""
    elif vis == "WordBurst":
        detail = ": " + ", ".join(params.get("words", [])[:6]) + " ..."
    elif vis == "StackHouse":
        detail = ": " + ", ".join(params.get("steps", []))
    return what + detail


def write_content_plan(slug: str) -> Path:
    con = db.connect()
    rows = read_board(BOARDS / f"{slug}.xlsx")
    proj = REPO / "projects" / slug
    sel = json.loads((proj / "selection.json").read_text(encoding="utf-8")) if (proj / "selection.json").exists() else {}
    dr = json.loads((proj / "ai_draft.json").read_text(encoding="utf-8")) if (proj / "ai_draft.json").exists() else {}
    whys = [s.get("why", "") for s in sel.get("scenes", [])]
    scenes: dict[int, list[dict]] = {}
    for r in rows:
        scenes.setdefault(int(r["scene"]), []).append(r)
    concept = None
    if sel.get("concept"):
        concept = con.execute("SELECT id, title, hook FROM concepts WHERE id=?", (sel["concept"],)).fetchone()
    title = concept[1] if concept else slug
    out = [f"# Content plan: {title}\n",
           "**Status: PROPOSAL.** Nothing is cut or rendered yet. React in plain words; I change the plan, "
           "and render only when you say go.\n"]
    if sel.get("lesson"):
        out.append(f"**What the viewer learns:** {sel['lesson']}\n")
    sc = json.loads((proj / "script.json").read_text(encoding="utf-8")) if (proj / "script.json").exists() else {}
    if sc:
        out.append(f"**Story format:** {sc['format']} (lock-in: {sc['lock_in'].replace('_', ' ')})\n")
        out.append("## Hook options (pick one)")
        out += [f"{k}. \"{h['text']}\" " + ("(you said this)" if h.get("said_on_camera") else "(NEW: you'd record it)")
                for k, h in enumerate(sc["hooks"], 1)]
        out.append("\n## The script (your words, in story order)")
        pic = {"me": "you on camera", "broll": "b-roll over your voice", "animation": "animation over your voice"}
        for b in sc["beats"]:
            tag = "**RECORD THIS (new line):**" if b["pickup"] else ""
            extra = f" ({b['animation']})" if b["picture"] == "animation" else ""
            out.append(f"- **{b['role'].replace('_', '-').upper()}** · {pic[b['picture']]}{extra} · ~{b['seconds']:.0f}s  \n"
                       f"  {tag} \"{b['said']}\"")
        picks = [b for b in sc["beats"] if b["pickup"]]
        if picks:
            out.append("\n## Lines to record (phone is fine, ~10 s each)")
            out += [f"- \"{b['pickup']}\" ({b['why']})" for b in picks]
        fails = [a for a in sc.get("audit", []) if not a["ok"]]
        out.append("\n## Script check")
        out += [f"- {'OK' if a['ok'] else 'FIX'}: {a['check']}" + (f" - {a['note']}" if a['note'] and not a['ok'] else "")
                for a in sc.get("audit", [])] or ["- (no audit)"]
        if not fails:
            out.append("- All checks pass.")
        out.append("\n# Scene by scene\n")
    if concept:
        out.append(f"**Hook idea:** {concept[2]}\n")
    if dr.get("draft", {}).get("summary"):
        out.append(f"**What the video does:** {dr['draft']['summary']}\n")
    total, flagged = 0.0, []
    for i, (n, g) in enumerate(sorted(scenes.items())):
        head = g[0]
        kept = [r for r in g if str(r.get("keep", "yes")).lower() != "no"]
        lay = str(head.get("layout") or "")
        vp = parse_json(head.get("visual_params"))
        if lay == "card":
            dur = float(vp.get("dur", 2.5))
            out += [f"## Scene {n} - end card ({dur:.0f}s)\n", f"- Shows: {_graphic(str(head.get('visual')), vp)}\n"]
            total += dur
            continue
        a, b = min(float(r["in"]) for r in kept), max(float(r["out"]) for r in kept)
        dur = sum(float(r["out"]) - float(r["in"]) for r in kept)
        total += dur
        fl = flags(con, str(head["file"]), a, b)
        beats = str(head.get("beats") or "")
        look = LOOK.get(lay, lay)
        if beats:
            look = f"{LOOK.get(str(head.get('full') or 'aroll').split()[0], 'full screen')} until the word, then {LOOK['stacked']} ({beats})"
        out += [f"## Scene {n} ({dur:.0f}s)\n",
                "> " + " ".join(f"\"{r['line']}\"" for r in kept) + "\n",
                f"- **On screen:** {look}",
                f"- **Graphic:** {_graphic(str(head.get('visual') or ''), vp)}",
                f"- **Title:** {head.get('title') or '(none)'}"]
        if i < len(whys) and whys[i]:
            out.append(f"- **Why it's here:** {whys[i]}")
        if head.get("notes"):
            out.append(f"- **Editor note:** {head['notes']}")
        if "phone_call" in fl:
            out.append("- **PHONE CALL:** needs your OK before this can be posted.")
            flagged.append(n)
        out.append(f"- Source: `{head['file']}` {a:.1f}-{b:.1f}s\n")
    out.append(f"**Total length:** about {total:.0f}s.\n")
    if sel.get("summary"):
        out.append(f"**How the story was chosen (and what was left out):** {sel['summary']}\n")
    qs = (dr.get("draft") or {}).get("questions") or []
    if qs or flagged:
        out.append("## Questions for you\n")
        out += [f"{k}. {q}" for k, q in enumerate(qs, 1)]
        if flagged:
            out.append(f"{len(qs) + 1}. Scene(s) {flagged} use a phone call. OK to post?")
        out.append("")
    out += ["## How to answer", "Just say it: \"open on scene 3\", \"cut the part about permits\", \"use the jigsaw idea\".",
            "Story changes re-pick the clips; look changes edit the board. Then a new plan comes back, and we render once you say go."]
    path = safe_output(CONCEPTS / f"{slug}_plan.md")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(write_content_plan(sys.argv[1]))
