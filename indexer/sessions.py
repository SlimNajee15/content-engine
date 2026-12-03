"""Step 2: Group files into shoot sessions (gap < N minutes = same session).

Existing session rows (and any human-edited label, project, privacy, notes)
are kept; new files join the session they fall into, or start a new one.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from .config import SETTINGS


def _end(row) -> datetime:
    return datetime.fromisoformat(row["capture_time"]) + timedelta(seconds=row["duration"] or 0)


def run(con) -> None:
    gap = timedelta(minutes=SETTINGS["sessions"]["gap_minutes"])
    privacy = SETTINGS["sessions"]["default_privacy"]
    rows = con.execute(
        "SELECT id, capture_time, duration, session_id FROM files "
        "WHERE capture_time IS NOT NULL ORDER BY capture_time").fetchall()

    clusters, current, last_end = [], [], None
    for r in rows:
        start = datetime.fromisoformat(r["capture_time"])
        if current and start - last_end >= gap:
            clusters.append(current)
            current = []
        current.append(r)
        last_end = max(last_end, _end(r)) if last_end and current[:-1] else _end(r)
    if current:
        clusters.append(current)

    used = set()
    for c in clusters:
        existing = Counter(r["session_id"] for r in c if r["session_id"])
        sid = next((s for s, _ in existing.most_common() if s not in used), None)
        start = c[0]["capture_time"]
        end = max(_end(r) for r in c).isoformat(timespec="seconds")
        if sid is None:
            sid = con.execute(
                "INSERT INTO sessions (start_time, end_time, privacy) VALUES (?,?,?)",
                (start, end, privacy)).lastrowid
            print(f"  new session {sid}: {start} -> {end}  ({len(c)} files, {privacy})")
        else:
            con.execute("UPDATE sessions SET start_time=?, end_time=? WHERE id=?", (start, end, sid))
            print(f"  session {sid}: {start} -> {end}  ({len(c)} files)")
        used.add(sid)
        con.executemany("UPDATE files SET session_id=? WHERE id=?", [(sid, r["id"]) for r in c])
    con.commit()
