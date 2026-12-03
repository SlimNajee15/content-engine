"""Step 7: Describe each moment from its frames + transcript snippet.

Privacy: a session marked local_only NEVER goes to a cloud provider. It uses the
local provider, or stays undescribed until one exists.
"""
from __future__ import annotations

import json

from .config import NICHE, REPO, cache_dir, safe_output
from .providers import (PROVIDERS, ProviderUnavailable, batch_describe, describe_frames, is_cloud,
                        provider_for, resume_batches)

SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["establishing", "walkthrough", "detail", "conversation",
                                            "direction", "b_roll", "accidental"]},
        "description": {"type": "string"},
        "subjects": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "camera": {"type": "string", "enum": ["static", "pan", "walk", "handheld_shaky"]},
        "tier": {"type": "string", "enum": ["keeper", "usable", "skip"]},
        "special_moment": {"type": "boolean"},
        "retake_note": {"type": "string"},
        "sensitive": {"type": "array", "items": {"type": "string", "enum": [
            "address", "phone_number", "family", "phone_call", "other_private"]}},
    },
    "required": ["type", "description", "subjects", "tags", "camera", "tier",
                 "special_moment", "retake_note", "sensitive"],
    "additionalProperties": False,
}

RULES = f"""You index raw footage for a content creator (niche: {NICHE}).
Each request is one moment of a longer clip: three frames (start, middle, end) and what was said.

Describe ONLY what is visible in the frames or audible in the transcript. Never invent names,
places, materials, or events. If unsure, say less.

Fields:
- type: establishing (shows where we are), walkthrough (moving through a space), detail (close on a
  material, joint, finish, tool), conversation (people talking to each other), direction (someone
  instructing the camera or crew, e.g. "do that again"), b_roll (clean visual with no key dialogue),
  accidental (pocket shot, floor, lens covered, camera fumbled).
- description: one plain sentence.
- subjects: people, objects, places visible (generic words unless a name is spoken).
- tags: short search words (materials, rooms, actions, topics discussed).
- camera: static, pan, walk, or handheld_shaky.
- tier: keeper (strong, usable as-is), usable (fine with trimming), skip (accidental or unusable).
- special_moment: true only for genuine human reactions or project milestones, regardless of
  technical quality.
- retake_note: if this looks like a repeated take (same line or shot again), say so briefly; else "".
- sensitive: list every one that applies, else []:
  address = a street name, house number or full address is said or readable (signs, mail, screens);
  phone_number = a phone number is said or readable; family = the creator's family members or kids
  appear or are talked about personally; phone_call = a phone/FaceTime call is heard;
  other_private = anything else clearly private (medical, money of a named private person, passwords).
  Never write the address, number or family names into description, subjects or tags.
"""


def system_prompt() -> str:
    taste = (REPO / "taste" / "creative_director.md").read_text(encoding="utf-8")
    if "_To be filled in" in taste and taste.count("_To be filled in") >= 4:
        return RULES  # taste file still empty; don't send placeholders
    return RULES + "\n\nThe creative director's taste (use it for tier judgments):\n\n" + taste


def user_prompt(m) -> str:
    said = (m["transcript"] or "").strip() or "(no speech)"
    return (f"Moment {m['start']:.1f}s to {m['end']:.1f}s of {m['filename']}.\n"
            f"Transcript of this moment: {said}")


def _save(con, moment_id: int, out: dict, name: str) -> None:
    con.execute(
        "UPDATE moments SET type=?, description=?, subjects=?, tags=?, camera=?, tier=?, "
        "special_moment=?, retake_note=?, described_by=?, sensitive=? WHERE id=?",
        (out["type"], out["description"], json.dumps(out["subjects"]), json.dumps(out["tags"]),
         out["camera"], out["tier"], int(out["special_moment"]), out["retake_note"] or None,
         name, json.dumps(sorted(set(out.get("sensitive", [])))), moment_id))
    con.commit()


def run(con, file_ids: list[int] | None = None, force: bool = False, dry_run: bool = False,
        limit: int | None = None, batch: bool | None = None) -> None:
    """batch: None = automatic (Anthropic Batch API, half price, when at least vision.batch_min
    moments are waiting); True / False forces it on / off."""
    counts = {"described": 0, "private_skipped": 0, "unavailable": 0, "failed": 0, "previewed": 0}

    def collected(cid, out):
        if not cid.startswith("m"):
            return  # not a describe request (e.g. a model test batch)
        if isinstance(out, Exception):
            counts["failed"] += 1
            print(f"  describe failed for moment {cid[1:]}: {out}")
        else:
            _save(con, int(cid[1:]), out, "anthropic")
            counts["described"] += 1

    if not dry_run:
        resume_batches(collected)  # answers from an earlier, interrupted batch run
    q = ("SELECT m.*, f.filename, s.privacy FROM moments m JOIN files f ON f.id = m.file_id "
         "LEFT JOIN sessions s ON s.id = m.session_id WHERE m.frame_paths IS NOT NULL")
    if not force:
        q += " AND m.description IS NULL"
    rows = [r for r in con.execute(q + " ORDER BY m.id") if file_ids is None or r["file_id"] in file_ids]
    if limit:
        rows = rows[:limit]
    system = system_prompt()
    queued: dict[str, tuple[list[str], str]] = {}
    batch_min = PROVIDERS["vision"].get("batch_min", 0)
    for m in rows:
        private = (m["privacy"] or "local_only") != "cloud_ok"
        name = provider_for("vision", private)
        if private and is_cloud(name):  # belt and braces: never leak a private session
            raise RuntimeError(f"config error: local provider for vision is a cloud model ({name})")
        images = json.loads(m["frame_paths"])
        prompt = user_prompt(m)
        if dry_run:
            prev = safe_output(cache_dir("describe_preview") / f"moment_{m['id']:06d}.json")
            prev.write_text(json.dumps({"provider": name, "private": private, "images": images,
                                        "system": system, "prompt": prompt}, indent=2),
                            encoding="utf-8")
            counts["previewed"] += 1
            continue
        if name == "anthropic" and batch is not False and (batch or (batch_min and len(rows) >= batch_min)):
            queued[f"m{m['id']}"] = (images, prompt)
            continue
        try:
            out = describe_frames(name, "vision", images, prompt, system, SCHEMA)
        except ProviderUnavailable as e:
            counts["private_skipped" if private else "unavailable"] += 1
            if counts["private_skipped" if private else "unavailable"] == 1:
                print(f"  {'private session' if private else 'not described'}: {e}")
            continue
        except Exception as e:
            counts["failed"] += 1
            print(f"  describe failed for moment {m['id']}: {e}")
            continue
        _save(con, m["id"], out, name)
        counts["described"] += 1
    if queued:
        batch_describe("vision", queued, system, SCHEMA, collected)
    print("  " + ", ".join(f"{k}={v}" for k, v in counts.items() if v))
