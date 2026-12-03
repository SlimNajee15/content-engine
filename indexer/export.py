"""Step 9: Export moments.xlsx and sessions.xlsx to the exports folder.

sessions.xlsx is also an INPUT: humans edit label / project / privacy / notes / confirmed
there. Before writing, those edits are read back into the database so they are never lost.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import labels
from .config import EXPORTS, safe_output

EDITABLE = ["label", "project", "privacy", "notes", "confirmed"]
PRIVACY = {"cloud_ok", "local_only"}


def import_session_edits(con) -> int:
    path = EXPORTS / "sessions.xlsx"
    if not path.exists():
        return 0
    ws = load_workbook(path, read_only=True).active
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip().lower() if h else "" for h in next(rows)]
    changed = 0
    for row in rows:
        rec = dict(zip(header, row))
        if not rec.get("session"):
            continue
        sid = int(rec["session"])
        cur = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not cur:
            continue
        for col in EDITABLE:
            if col not in rec:
                continue
            val = rec[col]
            val = None if val in ("", None) else val
            if col == "privacy":
                val = str(val).strip().lower() if val else "local_only"
                if val not in PRIVACY:
                    print(f"  WARNING session {sid}: privacy '{val}' not understood, kept local_only")
                    val = "local_only"
            if col == "confirmed":
                val = 1 if str(val).strip().lower() in ("1", "yes", "y", "true", "x") else 0
            if val != cur[col]:
                con.execute(f"UPDATE sessions SET {col}=? WHERE id=?", (val, sid))
                changed += 1
    con.commit()
    return changed


def _write(wb: Workbook, name: str) -> Path:
    path = safe_output(EXPORTS / name)
    try:
        wb.save(path)
    except PermissionError:  # usually: the file is open in Excel
        alt = path.with_name(f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}")
        wb.save(alt)
        print(f"  {name} is open/locked; wrote {alt.name} instead")
        return alt
    return path


def _sheet(wb: Workbook, title: str, header: list[str], rows: list[list], widths: dict) -> None:
    ws = wb.active
    ws.title = title
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDDDDD")
    for r in rows:
        ws.append(r)
    for i, h in enumerate(header, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(h, 12)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def run(con) -> None:
    n = import_session_edits(con)
    if n:
        print(f"  imported {n} human edits from sessions.xlsx")
    labels.propose(con)

    srows = []
    for s in con.execute(
            "SELECT s.*, COUNT(f.id) n, COALESCE(SUM(f.duration),0) secs FROM sessions s "
            "LEFT JOIN files f ON f.session_id = s.id GROUP BY s.id ORDER BY s.start_time"):
        srows.append([s["id"], s["label"], s["proposed_label"], s["project"], s["privacy"],
                      s["start_time"], s["end_time"], s["n"], round(s["secs"] / 60, 1),
                      s["notes"], "yes" if s["confirmed"] else ""])
    wb = Workbook()
    _sheet(wb, "sessions",
           ["session", "label", "proposed_label", "project", "privacy", "start", "end",
            "files", "minutes", "notes", "confirmed"], srows,
           {"label": 30, "proposed_label": 30, "project": 20, "start": 20, "end": 20, "notes": 40})
    sp = _write(wb, "sessions.xlsx")

    mrows = []
    for m in con.execute(
            "SELECT m.*, f.filename, f.path, f.capture_time, f.proxy_path, s.label slabel "
            "FROM moments m JOIN files f ON f.id = m.file_id "
            "LEFT JOIN sessions s ON s.id = m.session_id ORDER BY f.capture_time, m.start"):
        at = datetime.fromisoformat(m["capture_time"]) + timedelta(seconds=m["start"])
        frames = json.loads(m["frame_paths"] or "[]")
        mrows.append([
            m["id"], m["session_id"], m["slabel"], at.isoformat(sep=" ", timespec="seconds"),
            m["filename"], round(m["start"], 2), round(m["end"], 2), round(m["end"] - m["start"], 1),
            m["transcript"], m["type"], m["description"],
            ", ".join(json.loads(m["subjects"] or "[]")), ", ".join(json.loads(m["tags"] or "[]")),
            m["camera"], m["tier"], "yes" if m["special_moment"] else "",
            m["retake_status"], m["retake_note"], m["boundary"],
            frames[len(frames) // 2] if frames else None, m["path"]])
    wb = Workbook()
    _sheet(wb, "moments",
           ["moment", "session", "session_label", "when", "file", "start_s", "end_s", "length_s",
            "transcript", "type", "description", "subjects", "tags", "camera", "tier", "special",
            "retake", "retake_note", "boundary", "middle_frame", "original"], mrows,
           {"session_label": 24, "when": 20, "file": 32, "transcript": 70, "description": 50,
            "subjects": 25, "tags": 30, "retake_note": 35, "middle_frame": 40, "original": 40})
    mp = _write(wb, "moments.xlsx")
    print(f"  exported {len(srows)} sessions -> {sp}\n  exported {len(mrows)} moments -> {mp}")
