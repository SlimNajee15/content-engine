"""Step 5: Segment each file into moments (3-30 s by default).

Boundary candidates:
  * speech starts / stops, and pauses longer than `pause_seconds`
  * hard cuts and large framing/motion changes (ffmpeg scene score on the proxy)
Then the candidates are walked greedily so every moment is between min and max
length; over-long stretches are split at the biggest word gap (never mid-word).
"""
from __future__ import annotations

import re
from datetime import datetime

from .config import SETTINGS
from .media import run_ffmpeg

def scene_changes(proxy: str, threshold: float) -> list[tuple[float, float]]:
    """Return (time, score) for frames whose scene score exceeds threshold."""
    res = run_ffmpeg(["-i", proxy, "-an",
                      "-vf", f"scale=192:-2,select='gt(scene,{threshold})',metadata=print:file=-",
                      "-f", "null", "-"])
    # metadata=print writes to stdout when file=- ; parse frame/pts lines + score lines
    out = res.stdout
    times = [float(t) for t in re.findall(r"pts_time:([\d.]+)", out)]
    scores = [float(s) for s in re.findall(r"lavfi\.scene_score=([\d.]+)", out)]
    return list(zip(times, scores))


def framing_changes(proxy: str, cfg: dict) -> list[tuple[float, float]]:
    """Large motion/framing changes: grayscale frames 1 s apart (64x36 @ 2 fps).
    Handheld footage moves constantly, so a peak only counts if it stands above
    this file's own normal level (percentile) and an absolute floor."""
    import shutil
    import subprocess

    import numpy as np
    fps, w, h = 2, 64, 36
    raw = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-nostdin", "-i", proxy, "-an",
                          "-vf", f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    if len(raw) < w * h * (fps + 3):
        return []
    f = np.frombuffer(raw, np.uint8)[: len(raw) // (w * h) * w * h].reshape(-1, h, w).astype(np.float32)
    d = np.abs(f[fps:] - f[:-fps]).mean(axis=(1, 2))
    thr = max(cfg["framing_floor"], float(np.percentile(d, cfg["framing_percentile"])))
    out = []
    for i in range(1, len(d) - 1):
        if d[i] >= thr and d[i] >= d[i - 1] and d[i] >= d[i + 1]:
            out.append(((i + fps / 2) / fps, float(d[i])))  # centre of the 1 s window
    return out


def speech_runs(words: list, pause: float) -> list[tuple[float, float]]:
    """Merge words into continuous speech runs split by pauses > `pause`."""
    runs = []
    for w in words:
        if runs and w["start"] - runs[-1][1] <= pause:
            runs[-1][1] = max(runs[-1][1], w["end"])
        else:
            runs.append([w["start"], w["end"]])
    return [tuple(r) for r in runs]


def join_words(words) -> str:
    """Join Whisper word tokens; contractions/punctuation attach without a space."""
    out = ""
    for w in words:
        out += w if (not out or w[:1] in "'’,.?!%") else " " + w
    return out


def inside_word(t: float, words: list) -> dict | None:
    for w in words:
        if w["start"] < t < w["end"]:
            return w
    return None


def best_split(lo: float, hi: float, words: list, fallback: float) -> float:
    """Middle of the largest gap between words in [lo, hi]; else fallback (snapped off words)."""
    ws = [w for w in words if lo <= w["start"] and w["end"] <= hi]
    best, best_gap = None, 0.25  # require at least a quarter-second gap
    for a, b in zip(ws, ws[1:]):
        gap = b["start"] - a["end"]
        if gap > best_gap:
            best, best_gap = (a["end"] + b["start"]) / 2, gap
    if best is not None:
        return best
    w = inside_word(fallback, words)
    return w["end"] if w and w["end"] <= hi else fallback


STRONG = {"speech_start", "speech_end", "hard_cut"}


def plan_moments(duration: float, words: list, cuts: list[tuple[float, float]],
                 framing: list[tuple[float, float]], cfg: dict) -> list[tuple[float, float, str]]:
    """cuts: (time, scene score) from ffmpeg; framing: (time, 1 s difference)."""
    mn, mx, pause = cfg["min_seconds"], cfg["max_seconds"], cfg["pause_seconds"]
    hard = cfg["hard_cut_score"]
    runs = speech_runs(words, pause)

    def in_speech(t: float) -> bool:
        return any(s < t < e for s, e in runs)

    # (time, label, strength)
    cand: list[tuple[float, str, float]] = []
    for s, e in runs:
        cand += [(s, "speech_start", 1.0), (e, "speech_end", 1.0)]
    for t, score in cuts:
        w = inside_word(t, words)
        t = w["end"] if w else t  # never cut through a word
        cand.append((t, "hard_cut" if score >= hard else "framing_change", score))
    for t, diff in framing:
        if not in_speech(t):  # framing changes only split silent stretches
            cand.append((t, "framing_change", diff))
    cand = sorted(c for c in cand if 0 < c[0] < duration)

    moments, start, start_why = [], 0.0, "file_start"
    while start < duration:
        window = [c for c in cand if start + mn <= c[0] <= start + mx]
        strong = [c for c in window if c[1] in STRONG]
        if duration - start <= mx and not strong:
            end, why = duration, "file_end"
        elif strong:
            end, why = strong[0][0], strong[0][1]           # earliest strong boundary
        elif window:
            c = max(window, key=lambda c: c[2])             # strongest framing change
            end, why = c[0], c[1]
        else:
            end = best_split(start + mn, start + mx, words, start + mx)
            why = "max_length"
        if 0 < duration - end < mn:  # tail too short
            if duration - start <= mx:
                end, why = duration, "file_end"           # absorb it
            else:                                         # pull end back so the tail is >= min
                end = best_split(start + mn, duration - mn, words, duration - mn)
                why = "max_length"
        moments.append((round(start, 2), round(end, 2), start_why))
        start, start_why = end, why
    return moments


def run(con, file_ids: list[int] | None = None, force: bool = False) -> None:
    cfg = SETTINGS["segment"]
    q = "SELECT * FROM files WHERE transcribed_at IS NOT NULL"
    if not force:
        q += " AND segmented_at IS NULL"
    rows = [r for r in con.execute(q) if file_ids is None or r["id"] in file_ids]
    for r in rows:
        words = [dict(w) for w in con.execute(
            "SELECT start, end, word FROM words WHERE file_id=? ORDER BY start", (r["id"],))]
        cuts = scene_changes(r["proxy_path"], cfg["scene_threshold"])
        framing = framing_changes(r["proxy_path"], cfg)
        plan = plan_moments(r["duration"], words, cuts, framing, cfg)
        con.execute("DELETE FROM moments WHERE file_id=?", (r["id"],))
        for s, e, why in plan:
            text = join_words(w["word"] for w in words if s <= (w["start"] + w["end"]) / 2 < e)
            con.execute(
                "INSERT INTO moments (file_id, session_id, start, end, boundary, transcript) "
                "VALUES (?,?,?,?,?,?)", (r["id"], r["session_id"], s, e, why, text))
        con.execute("UPDATE files SET segmented_at=?, status='segmented' WHERE id=?",
                    (datetime.now().isoformat(timespec="seconds"), r["id"]))
        con.commit()
        lens = [e - s for s, e, _ in plan]
        print(f"  {r['filename']}: {len(plan)} moments "
              f"({min(lens):.1f}-{max(lens):.1f}s), {len(cuts)} cuts, {len(framing)} framing peaks")
