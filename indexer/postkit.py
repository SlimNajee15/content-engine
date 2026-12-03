"""Posting kit next to each _POST video: caption, hashtags, cover image (any provider).

    .venv\\Scripts\\python -m indexer.postkit <slug> [--provider anthropic] [--dry-run]

Writes to <Content Engine folder>\\Cuts:
  <slug>_POST_caption.txt  - caption + hashtags, ready to paste into Instagram/TikTok
  <slug>_POST_cover.jpg    - 1080x1920 frame with the title on screen (Reels: "Edit cover" -> "Add from camera roll")
The caption is written in the brand's voice from what is actually said in the video; never invented facts.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

from .config import HASHTAG_HINT, REPO
from .plan import CUTS
from .privacy import RULE as PRIVACY_RULE, text_hits
from .providers import PROVIDERS, describe_frames

SCHEMA = {
    "type": "object",
    "properties": {
        "caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "cover_scene": {"type": "integer"},
        "why_cover": {"type": "string"},
    },
    "required": ["caption", "hashtags", "cover_scene", "why_cover"],
    "additionalProperties": False,
}

RULES = """You write the post that goes with a short vertical video (Instagram Reels / TikTok).
- caption: first line is a hook that makes people open the caption (no clickbait, no emoji spam; at most 2
  emoji in the whole caption). Then 2-4 short lines that add one thing the video does not say outright, and
  end with a simple question or call to action that invites comments. Plain, confident, warm. Use only facts
  that are said in the transcript. Under 600 characters.
- hashtags: 5-8, mixing niche (<HASHTAG_HINT>) and broader, lowercase, with '#'.
- cover_scene: the scene number whose title works best as the cover (readable, curiosity, not mid-sentence).
"""
RULES = RULES.replace("<HASHTAG_HINT>", HASHTAG_HINT)


def postkit(slug: str, provider: str | None = None, dry_run: bool = False) -> None:
    plan = json.loads((REPO / "projects" / slug / "plan.json").read_text(encoding="utf-8"))
    scenes = [{"scene": s["id"], "title": s["title"]["text"], "said": " ".join(w["w"] for w in s["words"])}
              for s in plan["scenes"]]
    voice = (REPO / "taste" / "brand_voice.md").read_text(encoding="utf-8")
    growth = (REPO / "taste" / "growth_strategy.md").read_text(encoding="utf-8")
    system = RULES + "\n" + PRIVACY_RULE + f"\n\nBrand: {plan['brand'].get('name', '')}"
    for label, text in (("Brand voice", voice), ("Growth strategy", growth)):
        if text.count("_To be filled in") < 2:
            system += f"\n\n# {label}\n{text}"
    prompt = "The video, scene by scene (title on screen + what is said):\n" + json.dumps(scenes, ensure_ascii=False, indent=0)
    if dry_run:
        print(system + "\n\n" + prompt)
        return
    out = describe_frames(provider or PROVIDERS["light"]["default"], "light", [], prompt, system, SCHEMA)
    hits = text_hits(out["caption"])
    if hits:
        out = describe_frames(provider or PROVIDERS["light"]["default"], "light", [], prompt, system, SCHEMA,
                              fix=f"Your caption contained private details {hits}. Write it again without them.")
        if text_hits(out["caption"]):
            raise SystemExit(f"caption still contains private details {text_hits(out['caption'])}; not written")
    tags = " ".join(t if t.startswith("#") else "#" + t for t in out["hashtags"])
    cap = CUTS / f"{slug}_POST_caption.txt"
    cap.write_text(out["caption"].strip() + "\n\n" + tags + "\n", encoding="utf-8")
    # cover: a frame from the chosen scene, a moment after its title (and graphic) has landed
    sc = next((s for s in plan["scenes"] if s["id"] == out["cover_scene"]), plan["scenes"][0])
    t = sc["from"] + min(sc.get("title_at", 0.0) + 1.2, max(0.0, sc["dur"] - 0.2))
    beats = [b for b in sc.get("beats") or [] if b["mode"] == "visual"]
    if beats:
        t = sc["from"] + min(max(beats[0]["t"], sc.get("title_at", 0.0)) + 1.2, sc["dur"] - 0.2)
    cover = CUTS / f"{slug}_POST_cover.jpg"
    subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}",
                    "-i", str(CUTS / f"{slug}_POST.mp4"), "-frames:v", "1", "-q:v", "2", str(cover)], check=True)
    print(f"  caption: {cap}\n  cover:   {cover} (scene {sc['id']}: {out['why_cover'][:90]})")
    print("  ---\n  " + out["caption"].replace("\n", "\n  ") + "\n  " + tags)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--provider")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    postkit(a.slug, a.provider, a.dry_run)


if __name__ == "__main__":
    main()
