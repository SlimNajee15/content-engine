"""Load settings and enforce the 'originals are sacred' rule."""
from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent


def load_yaml(name: str) -> dict:
    with open(REPO / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


SETTINGS = load_yaml("settings.yaml")
PATHS = SETTINGS["paths"]
RAW = Path(PATHS["raw"])
CACHE = Path(PATHS["cache"])
DB_PATH = REPO / PATHS["db"]
EXPORTS = Path(PATHS["exports"])
BOARDS = Path(PATHS.get("boards", EXPORTS.parent / "Boards"))
CUTS = Path(PATHS.get("cuts", EXPORTS.parent / "Cuts"))
NODE_DIR = Path(PATHS.get("node", CACHE / "tools" / "node"))
DEFAULT_BRAND = PATHS.get("brand", "demo-blue")
CONCEPTS = Path(PATHS.get("concepts", EXPORTS.parent / "Concepts"))

# Who the videos are for. Filled in once per creator in config/settings.yaml -> creator.
CREATOR = SETTINGS.get("creator") or {}
CREATOR_NAME = CREATOR.get("name") or "the creator"
NICHE = CREATOR.get("niche") or "short-form video creator"
AUDIENCE = CREATOR.get("audience") or "people interested in this niche"
HASHTAG_HINT = CREATOR.get("hashtag_hint") or "the creator's niche"
WHO = CREATOR.get("who") or "creator"   # the person on camera, e.g. "builder", "chef", "coach"


def safe_output(path: Path) -> Path:
    """Refuse any write target inside the raw footage folder."""
    p = Path(path).resolve()
    raw = RAW.resolve()
    if p == raw or raw in p.parents:
        raise RuntimeError(f"Refusing to write inside the raw folder: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir(*parts: str) -> Path:
    d = CACHE.joinpath(*parts)
    d.mkdir(parents=True, exist_ok=True)
    return d
