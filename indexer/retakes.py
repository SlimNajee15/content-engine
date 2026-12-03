"""Step 8: Detect retakes. Earlier takes -> 'superseded', last take -> 'likely_keeper'.
Nothing is deleted or hidden; this only labels.

Evidence used:
  1. Repeated lines: a later moment (same session, close in time) says nearly the same thing.
  2. Retake cues ("again", "one more", "do that again", "come back", "let me redo", ...):
     the moment before the cue is superseded if the moment after the cue looks or sounds like it.
  3. The vision model's retake_note, when present, counts as a cue.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from datetime import datetime, timedelta
from difflib import SequenceMatcher

import numpy as np

CUES = re.compile(r"\b(again|one more|do (that|it) (again|over)|come back|redo|re-do|take two|"
                  r"start over|from the top|let me try that|one more time)\b", re.I)
WINDOW_MOMENTS = 8          # look this many moments ahead for a repeat
WINDOW_MINUTES = 10
TEXT_REPEAT = 0.6           # transcript similarity for a repeated line
TEXT_AFTER_CUE = 0.4
VISUAL_AFTER_CUE = 12.0     # mean grey difference (0-255) of middle frames; lower = more alike
MIN_WORDS = 6


def _norm(t: str | None) -> str:
    return re.sub(r"[^a-z0-9' ]+", " ", (t or "").lower()).strip()


def text_sim(a: str | None, b: str | None) -> float:
    a, b = _norm(a), _norm(b)
    if len(a.split()) < MIN_WORDS or len(b.split()) < MIN_WORDS:
        return 0.0
    return SequenceMatcher(None, a.split(), b.split()).ratio()


_thumbs: dict[str, np.ndarray] = {}


def thumb(path: str) -> np.ndarray | None:
    if path not in _thumbs:
        raw = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", path,
                              "-vf", "scale=32:18,format=gray", "-f", "rawvideo", "-"],
                             capture_output=True).stdout
        _thumbs[path] = (np.frombuffer(raw, np.uint8).astype(np.float32)
                         if len(raw) == 32 * 18 else None)
    return _thumbs[path]


def visual_diff(a, b) -> float:
    import json
    fa, fb = json.loads(a["frame_paths"] or "[]"), json.loads(b["frame_paths"] or "[]")
    if not fa or not fb:
        return 999.0
    ta, tb = thumb(fa[len(fa) // 2]), thumb(fb[len(fb) // 2])
    return 999.0 if ta is None or tb is None else float(np.abs(ta - tb).mean())


def find_retakes(moments: list) -> dict[int, tuple[str, int | None, str]]:
    """moments: one session, ordered by absolute time. Returns id -> (status, by_id, reason)."""
    sup: dict[int, tuple[int, str]] = {}
    for i, a in enumerate(moments):
        for b in moments[i + 1: i + 1 + WINDOW_MOMENTS]:
            if b["abs_start"] - a["abs_start"] > timedelta(minutes=WINDOW_MINUTES):
                break
            s = text_sim(a["transcript"], b["transcript"])
            if s >= TEXT_REPEAT:
                sup[a["id"]] = (b["id"], f"line repeated later (similarity {s:.2f})")
                break
        cue_text = f"{a['transcript'] or ''} {a['retake_note'] or ''}"
        if CUES.search(cue_text) and 0 < i < len(moments) - 1:
            before, after = moments[i - 1], moments[i + 1]
            ts, vd = text_sim(before["transcript"], after["transcript"]), visual_diff(before, after)
            if before["id"] not in sup and (ts >= TEXT_AFTER_CUE or vd <= VISUAL_AFTER_CUE):
                sup[before["id"]] = (after["id"],
                                     f"retake cue \"{CUES.search(cue_text).group(0)}\" "
                                     f"(text {ts:.2f}, visual diff {vd:.1f})")
    out: dict[int, tuple[str, int | None, str]] = {}
    for mid, (by, why) in sup.items():
        out[mid] = ("superseded", by, why)
    for by in {by for by, _ in sup.values()}:
        final = by
        while final in sup:  # follow chains to the last take
            final = sup[final][0]
        out.setdefault(final, ("likely_keeper", None, "last take of a repeated line/shot"))
    return out


def run(con, file_ids: list[int] | None = None) -> None:
    sessions = [r[0] for r in con.execute("SELECT DISTINCT session_id FROM moments")]
    flagged = 0
    for sid in sessions:
        rows = con.execute(
            "SELECT m.*, f.capture_time FROM moments m JOIN files f ON f.id = m.file_id "
            "WHERE m.session_id IS ? ORDER BY f.capture_time, m.start", (sid,)).fetchall()
        if file_ids is not None and not any(r["file_id"] in file_ids for r in rows):
            continue
        moments = [dict(r) | {"abs_start": datetime.fromisoformat(r["capture_time"])
                              + timedelta(seconds=r["start"])} for r in rows]
        result = find_retakes(moments)
        con.execute("UPDATE moments SET retake_status=NULL WHERE session_id IS ?", (sid,))
        for mid, (status, by, why) in result.items():
            note = why if by is None else f"{why}; superseded by moment {by}"
            con.execute("UPDATE moments SET retake_status=?, retake_note=COALESCE(retake_note, ?) "
                        "WHERE id=?", (status, note, mid))
        con.commit()
        flagged += len(result)
    print(f"  retake labels set on {flagged} moments")
