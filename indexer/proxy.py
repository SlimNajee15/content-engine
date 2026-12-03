"""Step 3: 540p H.264 proxy (NVENC) plus a 16 kHz mono WAV for transcription."""
from __future__ import annotations

from pathlib import Path

from .config import SETTINGS, cache_dir, safe_output
from .media import run_ffmpeg


MODES = ["gpu", "nvenc", "cpu"]  # tried in order until one works


def make_proxy(src: Path, dst: Path, mode: str) -> tuple[bool, str]:
    """gpu: CUDA decode + scale + NVENC. nvenc: CPU decode, NVENC encode. cpu: libx264."""
    cfg = SETTINGS["proxy"]
    tmp = dst.with_suffix(".part.mp4")
    h = cfg["height"]
    args = ["-y"]
    if mode == "gpu":
        args += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    args += ["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?"]
    if mode == "gpu":
        args += ["-vf", f"scale_cuda=-2:{h}:format=yuv420p"]
    else:
        args += ["-vf", f"scale=-2:{h},format=yuv420p"]
    if mode == "cpu":
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26"]
    else:
        args += ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-b:v", cfg["bitrate"]]
    args += ["-c:a", "aac", "-b:a", cfg["audio_bitrate"], "-movflags", "+faststart", str(tmp)]
    res = run_ffmpeg(args)
    if res.returncode != 0:
        tmp.unlink(missing_ok=True)
        return False, res.stderr.strip()[-500:]
    tmp.replace(dst)
    return True, ""


def make_audio(src: Path, dst: Path) -> tuple[bool, str]:
    tmp = dst.with_suffix(".part.wav")
    res = run_ffmpeg(["-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                      "-c:a", "pcm_s16le", str(tmp)])
    if res.returncode != 0:
        tmp.unlink(missing_ok=True)
        return False, res.stderr.strip()[-500:]
    tmp.replace(dst)
    return True, ""


def run(con, file_ids: list[int] | None = None, force: bool = False) -> None:
    q = "SELECT * FROM files"
    if not force:
        q += " WHERE proxy_path IS NULL"
    rows = [r for r in con.execute(q) if file_ids is None or r["id"] in file_ids]
    pdir, adir = cache_dir("proxies"), cache_dir("audio")
    for r in rows:
        src = Path(r["path"])
        dst = safe_output(pdir / f"{r['id']:05d}_{src.stem}.mp4")
        for mode in MODES:
            ok, err = make_proxy(src, dst, mode)
            if ok:
                break
            print(f"  proxy mode '{mode}' failed on {src.name}: {err[:200]}")
        if not ok:
            print(f"  proxy FAILED {src.name}: {err}")
            con.execute("UPDATE files SET status='proxy_failed' WHERE id=?", (r["id"],))
            continue
        audio = None
        if r["has_audio"]:
            wav = safe_output(adir / f"{r['id']:05d}_{src.stem}.wav")
            aok, aerr = make_audio(dst, wav)
            audio = str(wav) if aok else None
            if not aok:
                print(f"  audio extract failed {src.name}: {aerr}")
        con.execute("UPDATE files SET proxy_path=?, audio_path=?, status='proxied' WHERE id=?",
                    (str(dst), audio, r["id"]))
        con.commit()
        print(f"  proxy {src.name} -> {dst.name} ({dst.stat().st_size / 1e6:.1f} MB)")
