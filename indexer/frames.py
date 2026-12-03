"""Step 6: Grab frames per moment (start, middle, end) at 512 px wide from the proxy."""
from __future__ import annotations

import json

from .config import SETTINGS, cache_dir, safe_output
from .media import run_ffmpeg


def frame_times(start: float, end: float, n: int) -> list[float]:
    # stay slightly inside the moment so "start"/"end" frames belong to it
    pad = min(0.3, (end - start) / 10)
    a, b = start + pad, end - pad
    return [a] if n == 1 else [a + (b - a) * i / (n - 1) for i in range(n)]


def run(con, file_ids: list[int] | None = None, force: bool = False) -> None:
    cfg = SETTINGS["frames"]
    q = ("SELECT m.id, m.start, m.end, m.file_id, f.proxy_path FROM moments m "
         "JOIN files f ON f.id = m.file_id")
    if not force:
        q += " WHERE m.frame_paths IS NULL"
    rows = [r for r in con.execute(q) if file_ids is None or r["file_id"] in file_ids]
    done = 0
    for r in rows:
        out_dir = cache_dir("frames", f"{r['file_id']:05d}")
        paths = []
        for k, t in enumerate(frame_times(r["start"], r["end"], cfg["per_moment"])):
            p = safe_output(out_dir / f"m{r['id']:06d}_{k}.jpg")
            res = run_ffmpeg(["-y", "-ss", f"{t:.3f}", "-i", r["proxy_path"], "-frames:v", "1",
                              "-vf", f"scale={cfg['width']}:-2", "-q:v", "3", str(p)])
            if res.returncode == 0 and p.exists():
                paths.append(str(p))
            else:
                print(f"  frame failed moment {r['id']} @ {t:.2f}s: {res.stderr[-200:]}")
        con.execute("UPDATE moments SET frame_paths=? WHERE id=?", (json.dumps(paths), r["id"]))
        done += 1
        if done % 50 == 0:
            con.commit()
    con.commit()
    print(f"  frames for {done} moments")
