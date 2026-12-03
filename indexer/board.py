"""Planning board: the human-facing plan for one video, as a spreadsheet in the Boards folder.

One row per spoken sentence. Humans (any creative director, any AI) fill in, per scene:
layout, theme, title, visual and notes. `indexer.plan` turns the filled board into a render plan.

    make_board(slug, ranges)         -> <Content Engine folder>\\Boards\\<slug>.xlsx
    read_board(path)                 -> list of row dicts
"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import db
from .config import BOARDS, safe_output


COLUMNS = [
    # (name, width, help)
    ("scene", 7, "Scene number. Rows with the same number play as one continuous scene (same file, back to back)."),
    ("keep", 6, "yes / no. 'no' drops the line from the edit."),
    ("file", 30, "Source clip (filled in automatically)."),
    ("in", 8, "Start seconds in the source (automatic; cuts are snapped to the quietest point nearby)."),
    ("out", 8, "End seconds in the source (automatic)."),
    ("line", 70, "What is said (automatic)."),
    ("role", 10, "Story role from the script: hook | lock_in | body | rehook | payoff | close."),
    ("cold_open", 9, "yes = this scene is a cold open (knowledge/toolbox.md): a later line played first. It may "
                     "repeat words; a flash + rewind sound lead into the next scene, which starts the story."),
    ("layout", 10, "stacked (title + visual + speaker window) | aroll (speaker full screen) | "
                   "twoshot (two people, big square) | cover (their voice over full-screen b-roll from the "
                   "`cover` column, or over the graphic full screen) | card (no speaker)."),
    ("theme", 8, "dark | light"),
    ("framing", 14, "Speaker framing, e.g. x=0.38 zoom=1.2 (x: 0 left .. 1 right)."),
    ("title", 34, "Top title, 6-7 words."),
    ("title_emph", 20, "Words of the title to underline / colour."),
    ("title_swap", 34, "Optional: second title and when, e.g. 6.6|Custom builds start at step -10|step -10"),
    ("visual", 14, "Template: Pieces | StackHouse | Ceiling | Radial | EndCard | none"),
    ("visual_params", 50, "Template settings as JSON (see docs/style/stacked-explainer.md). Any time can be a "
                          "word: \"at\": \"@beams\" lands just before that word is said."),
    ("beats", 34, "Jump between the person full screen and the graphic ON THE WORD, e.g. "
                  "visual@beams; full@so that; visual@six inches. Scene opens full screen until the first visual beat."),
    ("full", 16, "Full-screen look for beats: aroll (one person, 9:16) or twoshot (two people), plus framing, "
                 "e.g. twoshot x=0.45"),
    ("title_at", 12, "When the title appears: a word (@3D) or seconds. Default: with the first graphic."),
    ("trim_pauses", 10, "yes = remove the pauses between this scene's sentences (hide it under a graphic)."),
    ("broll_intro", 26, "Optional cover shot at scene start: file|in|seconds|x  (voice starts under it)."),
    ("cover", 40, "B-roll that covers their voice (layout cover, or beats cover@word): "
                  "file|in|seconds|x; file|in|seconds|x  (played in order, repeated if the stretch is longer)."),
    ("notes", 40, "Anything else for the editor."),
]
NAMES = [c[0] for c in COLUMNS]


def sentences(con, filename: str, a: float, b: float, gap: float = 0.6,
              max_len: float | None = None) -> list[tuple[float, float, str]]:
    """Spoken sentences in [a, b): split at punctuation or pauses > gap. With max_len, a run-on longer than
    that (fast talkers, no punctuation) is also split at the next small pause (> 0.25 s)."""
    fid = con.execute("SELECT id FROM files WHERE filename=?", (filename,)).fetchone()[0]
    # a word belongs to the range if it STARTS inside it (never drop the last word of a thought)
    words = con.execute("SELECT start, end, word FROM words WHERE file_id=? AND start>=? AND start<? ORDER BY start",
                        (fid, a - 0.05, b)).fetchall()
    out, cur = [], []
    for s, e, w in words:
        if cur and (s - cur[-1][1] > gap or (max_len and cur[-1][1] - cur[0][0] > max_len and s - cur[-1][1] > 0.25)):
            out.append(cur)
            cur = []
        cur.append((s, e, w.strip()))
        if w.strip()[-1:] in ".?!":
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [(c[0][0], c[-1][1], " ".join(x[2] for x in c)) for c in out]


def make_board(slug: str, ranges: list[dict], fill: dict[int, dict] | None = None) -> Path:
    """ranges: [{"file":..., "in":..., "out":...}, ...] in story order; each range becomes a scene.
    fill: optional {scene_no: {column: value}} written on the scene's first row (a draft plan)."""
    con = db.connect()
    wb = Workbook()
    ws = wb.active
    ws.title = "board"
    ws.append(NAMES)
    for i, (name, width, _help) in enumerate(COLUMNS, 1):
        c = ws.cell(1, i)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDDDDD")
        ws.column_dimensions[get_column_letter(i)].width = width
    for n, r in enumerate(ranges, 1):
        if r.get("card"):  # a scene with no speaker (e.g. end card)
            row = {"scene": n, "keep": "yes", "layout": "card", "theme": "light", "line": "(no speech)"}
            row.update((fill or {}).get(n, {}))
            ws.append([row.get(c, "") for c in NAMES])
            continue
        lines = sentences(con, r["file"], r["in"], r["out"])
        for k, (s, e, text) in enumerate(lines):
            row = {"scene": n, "keep": "yes", "file": r["file"], "in": round(s, 2), "out": round(e, 2), "line": text}
            if k == 0:
                row.update({"layout": "stacked", "theme": "dark"})
                row.update((fill or {}).get(n, {}))
            ws.append([row.get(c, "") for c in NAMES])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    help_ws = wb.create_sheet("how to fill")
    help_ws.append(["column", "what to put"])
    for name, _w, text in COLUMNS:
        help_ws.append([name, text])
    help_ws.column_dimensions["A"].width = 16
    help_ws.column_dimensions["B"].width = 110
    path = safe_output(BOARDS / f"{slug}.xlsx")
    wb.save(path)
    return path


def read_board(path: Path) -> list[dict]:
    ws = load_workbook(path, read_only=True)["board"]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() for h in next(rows)]
    out = []
    for r in rows:
        d = {h: ("" if v is None else v) for h, v in zip(header, r)}
        if d.get("file") or str(d.get("layout", "")).strip() == "card":
            out.append(d)
    return out


def parse_json(text) -> dict:
    if not text:
        return {}
    return text if isinstance(text, dict) else json.loads(text)
