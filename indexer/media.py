"""ffprobe / ffmpeg helpers. Originals are only ever opened for reading."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} not found on PATH")
    return found


def probe(path: Path) -> dict:
    out = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def run_ffmpeg(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", *args],
        capture_output=True, text=True,
    )
