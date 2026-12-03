"""Synthesize our own sound-effects kit (no licences, no downloads).

    .venv\\Scripts\\python -m indexer.sfx     -> assets/sfx/*.wav (48 kHz mono)

Kit: whoosh, swoosh_short, click, pop, thud, rise, shimmer, tick, rewind (cold open -> story).
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from .config import REPO

SR = 48000
rng = np.random.default_rng(7)


def _t(sec: float) -> np.ndarray:
    return np.arange(int(SR * sec)) / SR


def _lowpass(x: np.ndarray, alpha: np.ndarray | float) -> np.ndarray:
    """One-pole low-pass; alpha may vary per sample (0..1, higher = brighter)."""
    a = np.broadcast_to(alpha, x.shape)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += a[i] * (x[i] - acc)
        y[i] = acc
    return y


def _env(n: int, attack: float, release: float) -> np.ndarray:
    t = np.linspace(0, 1, n)
    up = np.clip(t / max(attack, 1e-6), 0, 1)
    down = np.clip((1 - t) / max(release, 1e-6), 0, 1)
    return np.minimum(up, down) ** 1.5


def _norm(x: np.ndarray, peak: float = 0.8) -> np.ndarray:
    m = np.max(np.abs(x)) or 1.0
    return x / m * peak


def whoosh(sec=0.55):
    n = int(SR * sec)
    noise = rng.standard_normal(n)
    sweep = np.interp(np.linspace(0, 1, n), [0, 0.55, 1], [0.02, 0.25, 0.03])  # brightness rises then falls
    x = _lowpass(noise, sweep) - _lowpass(noise, sweep * 0.08)
    return _norm(x * _env(n, 0.55, 0.45), 0.7)


def swoosh_short():
    return whoosh(0.28)


def click():
    t = _t(0.035)
    x = np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 180) + 0.3 * rng.standard_normal(len(t)) * np.exp(-t * 400)
    return _norm(x, 0.6)


def tick():
    t = _t(0.02)
    return _norm(np.sin(2 * np.pi * 3800 * t) * np.exp(-t * 300), 0.45)


def pop():
    t = _t(0.09)
    f = np.interp(t, [0, t[-1]], [900, 260])
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 45)
    return _norm(x, 0.6)


def thud():
    t = _t(0.32)
    body = np.sin(2 * np.pi * np.cumsum(np.interp(t, [0, t[-1]], [110, 55])) / SR) * np.exp(-t * 14)
    hit = _lowpass(rng.standard_normal(len(t)), 0.08) * np.exp(-t * 60)
    return _norm(body + 0.8 * hit, 0.85)


def rise(sec=0.9):
    t = _t(sec)
    f = np.interp(t, [0, t[-1]], [180, 950])
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.4
    air = _lowpass(rng.standard_normal(len(t)), np.interp(t, [0, t[-1]], [0.02, 0.3]))
    return _norm((tone + air) * _env(len(t), 0.85, 0.15), 0.55)


def shimmer(sec=1.4):
    t = _t(sec)
    x = sum(np.sin(2 * np.pi * f * t + p) for f, p in [(1320, 0), (1760, 1.1), (2640, 2.3), (3520, 0.4)])
    x *= (0.6 + 0.4 * np.sin(2 * np.pi * 9 * t)) * np.exp(-t * 2.6) * np.clip(t / 0.02, 0, 1)
    return _norm(x, 0.35)


def rewind(sec=0.5):
    """Cold open -> story: a reversed whoosh (swells into the cut) with a falling tape-style warble."""
    x = whoosh(sec)[::-1].copy()
    t = _t(sec)
    f = np.interp(t, [0, t[-1]], [1400, 300]) * (1 + 0.15 * np.sin(2 * np.pi * 22 * t))
    warble = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.clip(t / sec, 0, 1) ** 2 * 0.25
    return _norm(x + warble[:len(x)], 0.65)


# new sounds go at the END: the generator is seeded, so earlier sounds stay byte-identical
KIT = {"whoosh": whoosh, "swoosh_short": swoosh_short, "click": click, "tick": tick, "pop": pop,
       "thud": thud, "rise": rise, "shimmer": shimmer, "rewind": rewind}


def write(path: Path, x: np.ndarray) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main() -> None:
    out = REPO / "assets" / "sfx"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in KIT.items():
        x = fn()
        write(out / f"{name}.wav", x)
        print(f"  {name}.wav  {len(x) / SR:.2f}s")


if __name__ == "__main__":
    main()
