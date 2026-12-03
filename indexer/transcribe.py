"""Step 4: faster-whisper large-v3-turbo, int8, on GPU, with word timestamps."""
from __future__ import annotations

import os
import site
from datetime import datetime
from pathlib import Path

from .config import SETTINGS


def _add_cuda_dlls() -> None:
    """Make the pip-installed NVIDIA libraries (cuBLAS, cuDNN) visible on Windows."""
    for sp in site.getsitepackages():
        nv = Path(sp) / "nvidia"
        if not nv.is_dir():
            continue
        for bin_dir in nv.glob("*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ["PATH"]


def _stub_av_if_blocked() -> None:
    """Windows Smart App Control blocks PyAV's unsigned DLLs on this machine.
    faster-whisper only uses PyAV to decode audio files; we hand it decoded
    samples instead (see load_wav), so a placeholder module is enough."""
    try:
        import av  # noqa: F401
    except ImportError:
        import sys
        import types
        sys.modules["av"] = types.ModuleType("av")


def load_wav(path: str):
    """Read the 16 kHz mono 16-bit WAV made by the proxy step as float32 samples."""
    import wave

    import numpy as np
    with wave.open(path, "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"expected 16 kHz mono 16-bit WAV: {path}")
        pcm = w.readframes(w.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


_model = None


def get_model():
    global _model
    if _model is None:
        _add_cuda_dlls()
        _stub_av_if_blocked()
        from faster_whisper import WhisperModel
        cfg = SETTINGS["transcribe"]
        _model = WhisperModel(cfg["model"], device=cfg["device"], compute_type=cfg["compute_type"])
    return _model


def run(con, file_ids: list[int] | None = None, force: bool = False) -> None:
    q = "SELECT * FROM files WHERE proxy_path IS NOT NULL"
    if not force:
        q += " AND transcribed_at IS NULL"
    rows = [r for r in con.execute(q) if file_ids is None or r["id"] in file_ids]
    if not rows:
        return
    model = get_model()
    lang = SETTINGS["transcribe"].get("language")
    for r in rows:
        con.execute("DELETE FROM words WHERE file_id=?", (r["id"],))
        con.execute("DELETE FROM transcript_segments WHERE file_id=?", (r["id"],))
        n_words = 0
        if r["audio_path"]:
            segments, info = model.transcribe(
                load_wav(r["audio_path"]), language=lang, word_timestamps=True,
                vad_filter=True, condition_on_previous_text=False)
            for seg in segments:
                sid = con.execute(
                    "INSERT INTO transcript_segments (file_id, start, end, text) VALUES (?,?,?,?)",
                    (r["id"], seg.start, seg.end, seg.text.strip())).lastrowid
                con.executemany(
                    "INSERT INTO words (file_id, segment_id, start, end, word, probability) "
                    "VALUES (?,?,?,?,?,?)",
                    [(r["id"], sid, w.start, w.end, w.word.strip(), w.probability)
                     for w in (seg.words or [])])
                n_words += len(seg.words or [])
        con.execute("UPDATE files SET transcribed_at=?, status='transcribed' WHERE id=?",
                    (datetime.now().isoformat(timespec="seconds"), r["id"]))
        con.commit()
        print(f"  transcribed {r['filename']}: {n_words} words")
