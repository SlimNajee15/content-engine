"""Creative-director notes -> board changes -> new cut (any provider).

    .venv\\Scripts\\python -m indexer.revise <slug> "the details came in too early; start the ceiling on beams"
                                            [--who <name>] [--render] [--dry-run]

The model reads the current board (every scene's choices + transcript) and the notes, and returns
cell changes. Changes are validated (fields, scenes, word triggers spoken in that scene), written into
the board (other cells untouched), and listed. The notes go to the feedback table and
taste/decisions_log.md, each tagged with its scope: video (this video only), template (a graphic template's
behaviour) or brand (a rule for every video). Only brand-scope notes come back as PROPOSED rules for the
human to accept into the style guide (never added automatically).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from openpyxl import load_workbook

from . import db
from .config import DEFAULT_BRAND
from .board import BOARDS, NAMES
from .config import REPO
from .draft import BOARD_FIELDS, TEMPLATES, _words, validate
from .privacy import RULE as PRIVACY_RULE
from .providers import PROVIDERS, describe_frames, is_cloud

SCOPES = ["video", "template", "brand"]

SCHEMA = {
    "type": "object",
    "properties": {
        "changes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "scene": {"type": "integer"},
                "field": {"type": "string", "enum": BOARD_FIELDS + ["keep"]},
                "line": {"type": "string"},
                "value": {"type": "string"},
                "why": {"type": "string"},
            },
            "required": ["scene", "field", "line", "value", "why"], "additionalProperties": False}},
        "notes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "note": {"type": "string"},
                "scope": {"type": "string", "enum": SCOPES},
                "rule": {"type": "string"},
            },
            "required": ["note", "scope", "rule"], "additionalProperties": False}},
        "questions": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["changes", "notes", "questions", "summary"],
    "additionalProperties": False,
}

RULES = """You are the editor applying the creative director's notes to a planning board for a short video.
Change only what the notes ask for (plus what is needed to keep the board consistent). For each change,
give the scene number, the board field and its full new value (for visual_params: the whole JSON object as
a string). To drop a spoken line, use field "keep", value "no", and put the start of that line in "line".
Word triggers ("@word") must be words actually spoken in that scene. Follow the style guide.
If a note is ambiguous, make the most likely change and add a short question.
Split the notes into separate points and tag each one's scope in `notes`:
- "video": about this video only (this cut, this line, this scene).
- "template": about how a graphic template behaves (e.g. how FloorPlan labels animate); it would change
  that template wherever it is used.
- "brand": a rule for every video from now on (pacing, tone, when graphics appear, ...).
When unsure, choose the narrower scope. For "template" and "brand", `rule` is one plain sentence a future
editor (or developer, for templates) can follow; for "video", `rule` is "".
"""


def _scenes(ws) -> dict[int, list[int]]:
    idx = {n: i for i, n in enumerate(NAMES)}
    rows: dict[int, list[int]] = {}
    for r in range(2, ws.max_row + 1):
        sc = ws.cell(r, idx["scene"] + 1).value
        if sc not in (None, ""):
            rows.setdefault(int(sc), []).append(r)
    return rows


def revise(slug: str, notes: str, who: str = "creative director", provider: str | None = None, dry_run: bool = False) -> list[dict]:
    con = db.connect()
    path = BOARDS / f"{slug}.xlsx"
    wb = load_workbook(path)
    ws = wb["board"]
    header = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(header)}
    scenes = _scenes(ws)
    name = provider or PROVIDERS["light"]["default"]
    board_view, scene_words = [], []
    for sc, rows in sorted(scenes.items()):
        first = {h: ws.cell(rows[0], col[h]).value for h in header if h in col}
        f = first.get("file")
        if f and is_cloud(name):
            priv = con.execute("SELECT s.privacy FROM files fl LEFT JOIN sessions s ON s.id=fl.session_id "
                               "WHERE fl.filename=?", (f,)).fetchone()
            if not priv or priv[0] != "cloud_ok":
                raise SystemExit(f"refusing: {f} is local_only; a cloud model may not see it")
        lines = [ws.cell(r, col["line"]).value for r in rows]
        if f:
            a = min(float(ws.cell(r, col["in"]).value) for r in rows)
            b = max(float(ws.cell(r, col["out"]).value) for r in rows)
            scene_words.append(_words(con, f, a, b))
        else:
            scene_words.append([])
        board_view.append({"scene": sc, "lines": lines, **{k: first.get(k) for k in BOARD_FIELDS if first.get(k)}})
    guide = (REPO / "docs" / "style" / "stacked-explainer.md").read_text(encoding="utf-8")
    log = (REPO / "taste" / "decisions_log.md").read_text(encoding="utf-8")
    system = RULES + "\n" + PRIVACY_RULE + "\n\n# Style guide\n" + guide + "\n\n# Logged decisions\n" + log
    prompt = (f"Board for '{slug}':\n{json.dumps(board_view, ensure_ascii=False, indent=0)}\n\n"
              f"Templates available: {', '.join(TEMPLATES)}\n\nNotes from {who} (creative director):\n{notes}")
    if dry_run:
        print(prompt)
        return []
    out = describe_frames(name, "light", [], prompt, system, SCHEMA)

    def merged(changes):
        rows = []
        for sc, _ in sorted(scenes.items()):
            row = {k: str(v) if v is not None else "" for k, v in
                   next((b for b in board_view if b["scene"] == sc)).items() if k in BOARD_FIELDS}
            row = {k: row.get(k, "") for k in BOARD_FIELDS}
            row["visual"] = row["visual"] or "none"
            for c in changes:
                if c["scene"] == sc and c["field"] in BOARD_FIELDS:
                    row[c["field"]] = c["value"]
            rows.append(row)
        return rows

    def check(changes):
        errs = [f"scene {c['scene']} does not exist" for c in changes if c["scene"] not in scenes]
        return errs + validate(merged([c for c in changes if c["scene"] in scenes]), scene_words)

    errs = check(out["changes"])
    if errs:
        print("  first try had problems, asking the model to fix:\n    " + "\n    ".join(errs))
        out = describe_frames(name, "light", [], prompt, system, SCHEMA,
                              fix="Your previous answer:\n" + json.dumps(out) +
                              "\n\nFix exactly these problems and answer again in full:\n- " + "\n- ".join(errs))
        errs = check(out["changes"])
        if errs:
            raise SystemExit("changes still invalid, board NOT modified: " + "; ".join(errs))
    for c in out["changes"]:
        rows = scenes[c["scene"]]
        if c["field"] == "keep":
            hit = [r for r in rows if str(ws.cell(r, col["line"]).value or "").lower().startswith(c["line"].lower()[:25])]
            for r in hit or []:
                ws.cell(r, col["keep"]).value = c["value"]
            if not hit:
                print(f"    could not find line '{c['line'][:40]}' in scene {c['scene']}; skipped")
            continue
        ws.cell(rows[0], col[c["field"]]).value = c["value"] or None
    wb.save(path)
    today = date.today().isoformat()
    con.execute("INSERT INTO feedback(who_name, who_role, target, decision, reason, date) VALUES(?,?,?,?,?,?)",
                (who, "creative director", slug, notes[:2000], out["summary"][:1000], today))
    con.commit()
    with open(REPO / "taste" / "decisions_log.md", "a", encoding="utf-8") as fh:
        fh.write(f"\n## {today} - {slug} ({who})\n- Notes: {notes.strip()}\n- Applied: {out['summary']}\n")
        for n in out["notes"]:
            if n["scope"] == "brand":
                fh.write(f"- PROPOSED RULE (not yet in the style guide): {n['rule'] or n['note']}\n")
            elif n["scope"] == "template":
                fh.write(f"- [template] {n['note']}" + (f" -> {n['rule']}" if n["rule"] else "") + "\n")
            else:
                fh.write(f"- [video] {n['note']}\n")
    print(f"  {out['summary']}")
    for c in out["changes"]:
        print(f"    scene {c['scene']} {c['field']}: {c['value'][:90]}   ({c['why'][:80]})")
    for n in out["notes"]:
        if n["scope"] == "brand":
            print(f"  proposed rule (brand): {n['rule'] or n['note']}")
        else:
            print(f"  [{n['scope']}] {n['note']}" + (f" -> {n['rule']}" if n["rule"] else ""))
    for q in out["questions"]:
        print(f"  question: {q}")
    try:
        from .contentplan import write_content_plan
        print(f"  content plan updated: {write_content_plan(slug)}")
    except Exception as e:  # boards made by hand may have no AI reasoning; the plan is optional there
        print(f"  (content plan not updated: {e})")
    return out["changes"]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("notes", help="the notes, in plain words (or @file.txt)")
    ap.add_argument("--who", default="creative director")
    ap.add_argument("--provider")
    ap.add_argument("--render", action="store_true", help="re-render and check after applying")
    ap.add_argument("--brand", default=DEFAULT_BRAND)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    notes = open(a.notes[1:], encoding="utf-8").read() if a.notes.startswith("@") else a.notes
    revise(a.slug, notes, a.who, a.provider, a.dry_run)
    if a.render and not a.dry_run:
        from .plan import build_plan, render
        from .qc import check
        build_plan(a.slug, a.brand)
        check(render(a.slug), REPO / "projects" / a.slug / "plan.json")


if __name__ == "__main__":
    main()
