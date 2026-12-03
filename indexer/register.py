"""Step 1: Register. Fingerprint each file and read its metadata."""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime
from pathlib import Path

from .config import RAW, SETTINGS
from .media import probe

DJI_NAME = re.compile(r"DJI_(\d{14})")


def fingerprint(path: Path, chunk_mb: int) -> str:
    """Size plus SHA-256 of the first and last N MB. Read only."""
    size = path.stat().st_size
    n = chunk_mb * 1024 * 1024
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(n))
        if size > n:
            f.seek(max(size - n, n))
            h.update(f.read(n))
    return f"{size}-{h.hexdigest()[:32]}"


def capture_time(path: Path, meta: dict) -> tuple[str, str]:
    """DJI file names carry local capture time; prefer that over metadata."""
    m = DJI_NAME.search(path.name)
    if m:
        return datetime.strptime(m.group(1), "%Y%m%d%H%M%S").isoformat(), "filename"
    tag = (meta.get("format", {}).get("tags", {}) or {}).get("creation_time")
    if tag:
        return tag.replace("Z", "").split(".")[0], "metadata"
    return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"), "mtime"


def parse_meta(meta: dict) -> dict:
    streams = meta.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    fps = None
    if v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        num, den = v["avg_frame_rate"].split("/")
        fps = round(float(num) / float(den), 3) if float(den) else None
    return {
        "duration": float(meta.get("format", {}).get("duration") or 0) or None,
        "width": v.get("width"),
        "height": v.get("height"),
        "fps": fps,
        "video_codec": v.get("codec_name"),
        "has_audio": int(any(s.get("codec_type") == "audio" for s in streams)),
    }


def list_raw() -> list[Path]:
    exts = {e.lower() for e in SETTINGS["register"]["extensions"]}
    files = [Path(r) / f for r, _, fs in os.walk(RAW) for f in fs
             if Path(f).suffix.lower() in exts]
    return sorted(files, key=lambda p: p.name)


def run(con, limit: int | None = None, files: list[Path] | None = None) -> list[int]:
    chunk = SETTINGS["register"]["fingerprint_chunk_mb"]
    known_paths = {r["path"] for r in con.execute("SELECT path FROM files")}
    candidates = files or [p for p in list_raw() if str(p) not in known_paths]
    new_ids = []
    for path in candidates:
        if limit is not None and len(new_ids) >= limit:
            break
        if path.stat().st_size == 0:
            print(f"  WARNING skip empty or cloud-only file (will retry next run): {path.name}")
            continue
        fp = fingerprint(path, chunk)
        if con.execute("SELECT 1 FROM files WHERE fingerprint=?", (fp,)).fetchone():
            print(f"  skip (already indexed): {path.name}")
            continue
        try:
            meta = probe(path)
        except Exception as e:  # unreadable or partial file: leave it, retry next run
            print(f"  WARNING could not read {path.name}: {e}")
            continue
        t, src = capture_time(path, meta)
        info = parse_meta(meta)
        if not info["duration"] or not info["width"]:
            print(f"  WARNING skip {path.name}: no readable video/duration "
                  f"({path.stat().st_size} bytes; likely an interrupted recording)")
            continue
        cur = con.execute(
            """INSERT INTO files (fingerprint, path, filename, size_bytes, capture_time,
                   capture_source, duration, width, height, fps, video_codec, has_audio)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (fp, str(path), path.name, path.stat().st_size, t, src, info["duration"],
             info["width"], info["height"], info["fps"], info["video_codec"], info["has_audio"]),
        )
        con.commit()
        new_ids.append(cur.lastrowid)
        print(f"  registered {path.name}  {t}  {info['duration']:.1f}s  "
              f"{info['width']}x{info['height']}@{info['fps']}  audio={info['has_audio']}")
    con.commit()
    return new_ids
