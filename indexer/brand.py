"""Set up a new brand (any business) from its logo kit.

    .venv\\Scripts\\python -m indexer.brand new <slug> --name "Acme Roofing" --logos "C:\\path\\to\\logo-kit"
        [--accent "#2F5D8A"] [--dark "#14181F"] [--light "#F3F1EC"] [--problem "#C4523C"] [--font "'Inter', Arial, sans-serif"]

Copies the SVG/PNG logo files into brands/<slug>/logo/, reads the colours used in the SVGs and suggests
them, and writes brands/<slug>/brand.json with every colour the graphics need (they never hard-code one).
Anything not given is derived from the accent. A human reviews brand.json, then:
    python -m indexer.plan <video> --brand <slug>
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

from .config import REPO


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02X}" for v in rgb)


def mix(a: str, b: str, k: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return _hex([x + (y - x) * k for x, y in zip(ra, rb)])


def lum(h: str) -> float:
    r, g, b = _rgb(h)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


def svg_colors(folder: Path) -> list[str]:
    c: Counter = Counter()
    for f in folder.rglob("*.svg"):
        for m in re.findall(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b", f.read_text(encoding="utf-8", errors="ignore")):
            c[_hex(_rgb(m))] += 1
    return [h for h, _ in c.most_common(8)]


def new_brand(slug: str, name: str, logos: Path | None, accent: str | None, dark: str | None, light: str | None,
              problem: str | None, font: str | None) -> Path:
    out = REPO / "brands" / slug
    if (out / "brand.json").exists():
        raise SystemExit(f"{out} already exists; edit its brand.json instead")
    (out / "logo").mkdir(parents=True, exist_ok=True)
    found = svg_colors(logos) if logos else []
    if logos:
        for f in list(logos.rglob("*.svg")) + list(logos.rglob("*.png")):
            shutil.copy2(f, out / "logo" / f.name)
    chroma = [h for h in found if 0.12 < lum(h) < 0.85 and max(_rgb(h)) - min(_rgb(h)) > 30]
    accent = accent or (chroma[0] if chroma else "#3F6E8C")
    dark = dark or next((h for h in found if lum(h) < 0.12), mix(accent, "#000000", 0.82))
    light = light or next((h for h in found if lum(h) > 0.9), mix(accent, "#FFFFFF", 0.93))
    brand = {
        "name": name, "slug": slug,
        "direction": "(fill in: three or four words for the look, e.g. quiet, confident, warm)",
        "colors": {
            "dark_bg": dark, "light_bg": light, "on_dark": light, "on_light": dark,
            "accent": accent, "accent_deep": mix(accent, "#000000", 0.25),
            "muted_on_dark": mix(light, dark, 0.18), "muted_on_light": mix(dark, light, 0.42),
            "surface_light": mix(light, "#FFFFFF", 0.6), "problem": problem or "#C4523C",
        },
        "font": font or "'Montserrat', 'Segoe UI', Arial, sans-serif",
        "logo": {},
        "captions": {"emphasis_color": accent},
        "colors_found_in_logos": found,
    }
    files = sorted(p.name for p in (out / "logo").iterdir())
    for key, words in {"mark_on_dark": ("mark", "light", "white", "cream", "reverse"),
                       "mark_on_light": ("mark", "dark", "black"),
                       "wordmark_on_dark": ("word", "light", "white", "cream", "reverse"),
                       "wordmark_on_light": ("word", "dark", "black")}.items():
        best = max(files, key=lambda f: sum(w in f.lower() for w in words), default=None)
        if best:
            brand["logo"][key] = f"logo/{best}"
    (out / "brand.json").write_text(json.dumps(brand, indent=2), encoding="utf-8")
    print(f"  brand: {out / 'brand.json'}\n  colours found in logos: {found or 'none'}\n"
          f"  accent {accent}, dark {dark}, light {light}. Review brand.json (and the logo picks), then render with --brand {slug}")
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("slug")
    n.add_argument("--name", required=True)
    n.add_argument("--logos")
    for k in ("accent", "dark", "light", "problem", "font"):
        n.add_argument(f"--{k}")
    a = ap.parse_args()
    new_brand(a.slug, a.name, Path(a.logos) if a.logos else None, a.accent, a.dark, a.light, a.problem, a.font)


if __name__ == "__main__":
    main()
