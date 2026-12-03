"""AI drafts the planning board: concept + clip ranges in, a filled board out (any provider).

    .venv\\Scripts\\python -m indexer.draft <slug> --ranges ranges.json [--concept "..."] [--example <slug>]
                                                [--provider anthropic|openai|xai|google] [--dry-run]

ranges.json: [{"file": "DJI_..MP4", "in": 20.85, "out": 25.85}, ..., {"card": true}] in story order.
The model gets: the style guide (rules + templates), the creative director's logged decisions, the
brand, one approved example board, and each scene's transcript and footage description. It returns
one row of choices per scene (layout, title, graphic, word-timed beats). Every word trigger and
template is validated against the real transcript; errors go back to the model once to fix.
The result is an ordinary board in the Boards folder: a human edits any cell, then `python -m indexer.plan`.

Privacy: a range from a local_only session is never sent to a cloud model.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import db
from .board import BOARDS, make_board, read_board, sentences
from .config import REPO, safe_output
from .plan import FIXES, find_word, is_trigger, parse_beats
from .privacy import BLOCK, RULE as PRIVACY_RULE, flags, text_hits
from .providers import PROVIDERS, describe_frames, is_cloud

TEMPLATES = ["Pieces", "StackHouse", "Ceiling", "Radial", "EndCard", "Showcase", "PlanOverlay", "WordBurst", "Chain",
             "Compare", "BeforeAfter", "Quote", "Stat", "FloorPlan"]
BOARD_FIELDS = ["layout", "theme", "framing", "full", "beats", "title", "title_emph", "title_at", "title_swap",
                "visual", "visual_params", "trim_pauses", "notes"]

SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "scene": {"type": "integer"},
                "layout": {"type": "string", "enum": ["stacked", "aroll", "twoshot", "cover", "card"]},
                "theme": {"type": "string", "enum": ["dark", "light"]},
                "framing": {"type": "string"},
                "full": {"type": "string"},
                "beats": {"type": "string"},
                "title": {"type": "string"},
                "title_emph": {"type": "string"},
                "title_at": {"type": "string"},
                "title_swap": {"type": "string"},
                "visual": {"type": "string", "enum": TEMPLATES + ["none"]},
                "visual_params": {"type": "string"},
                "trim_pauses": {"type": "string", "enum": ["yes", "no"]},
                "notes": {"type": "string"},
            },
            "required": ["scene", "layout", "theme", "framing", "full", "beats", "title", "title_emph", "title_at",
                         "title_swap", "visual", "visual_params", "trim_pauses", "notes"],
            "additionalProperties": False,
        }},
        "summary": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["scenes", "summary", "questions"],
    "additionalProperties": False,
}

RULES = """You are the editor drafting a planning board for one short vertical video (9:16, Reels/TikTok).
Follow the style guide exactly; it encodes the creative director's taste. The logged decisions are
their past notes: never repeat a mistake they corrected.

For each scene return one row:
- layout: stacked (title + graphic + speaker window), aroll (one person full screen), twoshot (two people
  in frame, big square), cover (their voice plays over a FULL-SCREEN picture: real b-roll, set automatically
  when the script says so, or the graphic full screen with no speaker window when the script asks for a
  full-screen animation), card (no speaker; end card only). beats may also use "cover@<words>" to cut to
  the full-screen picture on a word.
- Each scene may carry a SCRIPT ROLE and PICTURE from the story writer. Follow the picture: "them on
  camera" -> aroll/stacked/twoshot; "animation" -> build that diagram (stacked with beats, or cover for a
  full-screen animation); "b-roll covers their voice" -> leave layout cover, visual none.
- theme: dark or light (roughly 1 light per 3 dark).
- framing: speaker crop for the main layout, e.g. "x=0.5 zoom=1.15" (x: 0 left .. 1 right). Use the
  footage notes to keep faces in frame.
- full + beats (stacked scenes): the scene opens full screen on the people and cuts to the graphic ON THE
  WORD. full = "aroll x=.." for one person, "twoshot x=0.45" when two people share the frame.
  beats = "visual@<exact words>" and optionally "; full@<words>" to cut back when the speaker moves on.
  Leave a graphic up while it keeps changing with what is said.
- title (6-7 words, plain, no emoji), title_emph (words of the title to underline), title_at ("" = arrives
  with the first graphic; otherwise "@word" for aroll/twoshot scenes, on the word the title is about).
- title_swap: "" or "@word|Second title|emph words" when the idea changes mid-scene.
- visual: one template, never the same template twice in a video (EndCard only for the card scene).
- visual_params: a JSON object as a string. Every time in it is a word trigger "@word" (or "@phrase",
  "@word#2" for the second time it is said, "@word+0.3" offset) taken EXACTLY from that scene's
  transcript. Showcase = real proof: {"clips": [{"broll": "b3", "at": "@tile", "label": "Tile", "x": 0.5,
  "zoom": 1.0}, ...]}, using ONLY ids from the b-roll candidates list, each landing on the word that names
  what it shows (x/zoom to frame the detail). If no candidates fit, pick another template.
- trim_pauses: "yes" only for stacked scenes with long dead pauses.
- notes: one line on why, for the human reviewer.
Word triggers must be words actually spoken in that scene; they land ~0.15 s before the word.
"""


def _words(con, fn: str, a: float, b: float) -> list[dict]:
    fid = con.execute("SELECT id FROM files WHERE filename=?", (fn,)).fetchone()[0]
    out = []
    for s, e, w in con.execute("SELECT start, end, word FROM words WHERE file_id=? AND start>=? AND start<? "
                               "ORDER BY start", (fid, a - 0.05, b)):
        raw = w.strip()
        core = raw.strip(".,?!").lower()
        out.append({"t0": round(s - a, 2), "t1": round(e - a, 2),
                    "w": raw.replace(raw.strip(".,?!"), FIXES[core]) if core in FIXES else raw})
    return out


def _privacy_ok(con, ranges: list[dict], provider: str) -> None:
    if not is_cloud(provider):
        return
    for r in ranges:
        if r.get("card"):
            continue
        row = con.execute("SELECT s.privacy, s.label FROM files f LEFT JOIN sessions s ON s.id=f.session_id "
                          "WHERE f.filename=?", (r["file"],)).fetchone()
        if not row or (row[0] or "local_only") != "cloud_ok":
            raise SystemExit(f"refusing: {r['file']} is in a local_only session; a cloud model may not see it")


def _footage_notes(con, fn: str, a: float, b: float) -> str:
    rows = con.execute("SELECT m.description, m.subjects FROM moments m JOIN files f ON f.id=m.file_id "
                       "WHERE f.filename=? AND m.end>? AND m.start<? AND m.description IS NOT NULL ORDER BY m.start",
                       (fn, a, b)).fetchall()
    return " ".join(sorted({r[0] for r in rows}))[:600] or "(no description)"


def example_board(slug: str | None, exclude: str) -> str:
    cands = [p for p in BOARDS.glob("*.xlsx") if p.stem != exclude and not p.stem.startswith("~")]
    path = BOARDS / f"{slug}.xlsx" if slug else (max(cands, key=lambda p: p.stat().st_mtime) if cands else None)
    if not path or not path.exists():
        return ""
    seen, rows = set(), []
    for r in read_board(path):
        if r["scene"] in seen:
            continue
        seen.add(r["scene"])
        rows.append({k: r.get(k, "") for k in ["scene", "line"] + BOARD_FIELDS if r.get(k, "") != ""})
    return f"Approved example board ({path.stem}), first row of each scene:\n" + json.dumps(rows, ensure_ascii=False, indent=0)


def broll_candidates(con, ranges: list[dict], limit: int = 70) -> list[dict]:
    """Described detail / b-roll / walkthrough moments from the same session(s), keepers first."""
    files = [r["file"] for r in ranges if not r.get("card")]
    if not files:
        return []
    sids = {r[0] for r in con.execute(f"SELECT session_id FROM files WHERE filename IN ({','.join('?' * len(files))})", files)}
    rows = con.execute(
        f"SELECT f.filename, m.start, m.end, m.description, m.tier, s.privacy, m.sensitive FROM moments m "
        f"JOIN files f ON f.id=m.file_id LEFT JOIN sessions s ON s.id=m.session_id "
        f"WHERE m.session_id IN ({','.join('?' * len(sids))}) AND m.type IN ('detail','b_roll','walkthrough') "
        f"AND m.tier IN ('keeper','usable') AND m.end - m.start >= 1.5 AND m.description IS NOT NULL "
        f"ORDER BY m.tier='keeper' DESC, m.special_moment DESC, m.id", list(sids)).fetchall()
    out = []
    for fn, a, b, desc, tier, privacy, sens in rows:
        if set(json.loads(sens or "[]")) & (BLOCK | {"phone_call"}):
            continue  # never show private b-roll
        if any(fn == r.get("file") and a < r["out"] and r["in"] < b for r in ranges):
            continue  # already in the talking scenes
        out.append({"id": f"b{len(out) + 1}", "file": fn, "in": round(a + 0.3, 2), "dur": round(min(b - a - 0.4, 4.0), 2),
                    "desc": desc, "tier": tier, "privacy": privacy})
        if len(out) >= limit:
            break
    return out


def build_prompt(con, slug: str, ranges: list[dict], concept: str, example: str | None,
                 broll: list[dict] | None = None) -> tuple[str, str, list]:
    guide = (REPO / "docs" / "style" / "stacked-explainer.md").read_text(encoding="utf-8")
    log = (REPO / "taste" / "decisions_log.md").read_text(encoding="utf-8")
    voice = (REPO / "taste" / "brand_voice.md").read_text(encoding="utf-8")
    tools = (REPO / "knowledge" / "toolbox.md").read_text(encoding="utf-8")
    system = (RULES + "\n" + PRIVACY_RULE + "\n\n# Style guide\n" + guide + "\n\n" + tools
              + "\n\n# Creative director's logged decisions\n" + log)
    if voice.count("_To be filled in") < 2:
        system += "\n\n# Brand voice\n" + voice
    parts, scene_words = [f"Video: {slug}\nConcept: {concept or '(not given; infer from the transcript)'}\n"], []
    for n, r in enumerate(ranges, 1):
        if r.get("card"):
            parts.append(f"## Scene {n}: END CARD (no speech). Use layout card, visual EndCard, "
                         'visual_params like {"dur": 2.8, "line1": "...", "line2": "...", "size": 84}.')
            scene_words.append([])
            continue
        ws = _words(con, r["file"], r["in"], r["out"])
        scene_words.append(ws)
        lines = "\n".join(f"  [{s - r['in']:5.1f}s] {t}" for s, _e, t in sentences(con, r["file"], r["in"], r["out"]))
        lines = " ".join(w["w"] for w in ws) if not lines else lines
        same = n > 1 and not ranges[n - 2].get("card") and ranges[n - 2].get("file") == r["file"]
        pic = {"me": "them on camera", "broll": "b-roll covers their voice (" + ", ".join(c["desc"][:60] for c in r.get("cover", [])) + ")",
               "animation": f"animation: {r.get('animation', '')}"}.get(r.get("picture", ""), "")
        script = f"\nScript role: {r['role']}. Picture: {pic}. Why: {r.get('why', '')}" if r.get("role") else ""
        if r.get("cold_open"):
            script += ("\nCOLD OPEN (toolbox): this line replays later in context. Layout aroll (or twoshot), no "
                       "graphic, big captions; the engine adds the flash into the next scene by itself.")
        parts.append(f"## Scene {n}: {r['out'] - r['in']:.1f}s, clip {r['file']}{' (same take as previous scene)' if same else ''}{script}\n"
                     f"Footage: {_footage_notes(con, r['file'], r['in'], r['out'])}\nTranscript:\n{lines}")
    if broll:
        parts.append("B-roll candidates (for Showcase only; real footage from this shoot):\n" +
                     "\n".join(f"  {c['id']} ({c['dur']}s, {c['tier']}): {c['desc']}" for c in broll))
    ex = example_board(example, slug)
    if ex:
        parts.append("\n" + ex)
    parts.append("\nReturn one row per scene, in order. In `summary`, say in two sentences what the video does. "
                 "In `questions`, ask the creative director up to 3 short questions where their call would most "
                 "change the video (story, hook, what to show).")
    return system, "\n\n".join(parts), scene_words


def validate(rows: list[dict], scene_words: list[list[dict]], broll: list[dict] | None = None) -> list[str]:
    errs = []
    if len(rows) != len(scene_words):
        errs.append(f"expected {len(scene_words)} scenes, got {len(rows)}")
    used = {}
    for i, row in enumerate(rows[:len(scene_words)]):
        n, ws = i + 1, scene_words[i]
        try:
            vp = json.loads(row["visual_params"] or "{}")
        except json.JSONDecodeError as e:
            errs.append(f"scene {n}: visual_params is not valid JSON ({e})")
            continue
        if row["visual"] not in ("none", "EndCard") and not vp.get("continues"):
            if row["visual"] in used:
                errs.append(f"scene {n}: {row['visual']} already used in scene {used[row['visual']]}")
            used[row["visual"]] = n
        hits = text_hits(" ".join(str(row.get(k, "")) for k in ("title", "title_swap", "visual_params")))
        if hits:
            errs.append(f"scene {n}: remove private details from on-screen text: {hits}")
        if row["visual"] == "Showcase":
            ids = {c["id"] for c in broll or []}
            clips = vp.get("clips") or []
            if not ids:
                errs.append(f"scene {n}: no b-roll candidates were given; choose another template")
            elif not clips or any(c.get("broll") not in ids for c in clips):
                errs.append(f"scene {n}: Showcase clips must each use a b-roll id from the list")
        if not ws:
            continue

        def chk(v, where):
            if is_trigger(v):
                try:
                    find_word(ws, v)
                except ValueError:
                    errs.append(f"scene {n}: {where} trigger {v!r} is not spoken in this scene")
        for k, v in vp.items():
            if isinstance(v, list):
                for x in v:
                    if isinstance(x, dict):
                        chk(x.get("at"), f"{k}[].at")
                    else:
                        chk(x, k)
            else:
                chk(v, k)
        try:
            bts = parse_beats(row["beats"], ws)
            for x, y in zip(bts, bts[1:]):
                if y["t"] - x["t"] < 1.2:
                    errs.append(f"scene {n}: beats switch twice within {y['t'] - x['t']:.1f}s (min 1.2 s); merge or move them")
        except ValueError as e:
            errs.append(f"scene {n}: beats: {e}".split("  (scene says")[0])
        chk(row["title_at"], "title_at")
        if row["title_swap"]:
            chk(row["title_swap"].split("|")[0], "title_swap")
        if row["layout"] == "stacked" and row["beats"] and not row["full"]:
            errs.append(f"scene {n}: stacked scene with beats needs `full`")
    return errs


def draft(slug: str, ranges: list[dict], concept: str = "", example: str | None = None,
          provider: str | None = None, dry_run: bool = False, use_broll: bool = True) -> Path | None:
    con = db.connect()
    name = provider or PROVIDERS["board"]["default"]
    _privacy_ok(con, ranges, name)
    broll = broll_candidates(con, ranges) if use_broll else []
    if is_cloud(name):
        broll = [c for c in broll if c["privacy"] == "cloud_ok"]
    system, prompt, scene_words = build_prompt(con, slug, ranges, concept, example, broll)
    if dry_run:
        print(system[:1500] + "\n...\n" + prompt)
        print(f"\n(prompt ~{(len(system) + len(prompt)) // 4} tokens; provider {name}; nothing sent)")
        return None
    out = describe_frames(name, "board", [], prompt, system, SCHEMA)
    errs = validate(out["scenes"], scene_words, broll)
    if errs:
        print("  first draft had problems, asking the model to fix:\n    " + "\n    ".join(errs))
        fix = "Your previous draft:\n" +json.dumps(out, ensure_ascii=False) + \
            "\n\nFix exactly these problems and return the full board again:\n- " + "\n- ".join(errs)
        out = describe_frames(name, "board", [], prompt, system, SCHEMA, fix=fix)
        errs = validate(out["scenes"], scene_words, broll)
    by_id = {c["id"]: c for c in broll}
    for row in out["scenes"]:  # b-roll ids -> real clip ranges
        if row["visual"] == "Showcase":
            try:
                vp = json.loads(row["visual_params"])
            except json.JSONDecodeError:
                continue
            for c in vp.get("clips", []):
                b = by_id.get(c.get("broll"))
                if b:
                    c.update({"file": b["file"], "in": b["in"], "dur": c.get("dur", b["dur"])})
            row["visual_params"] = json.dumps(vp, ensure_ascii=False)
    fill = {}
    for i, row in enumerate(out["scenes"][:len(ranges)], 1):
        fill[i] = {k: row[k] for k in BOARD_FIELDS if row.get(k) not in ("", None)}
        if fill[i].get("trim_pauses") == "no":
            del fill[i]["trim_pauses"]
    if errs:
        for e in errs:
            n = int(e.split(":")[0].split()[-1]) if e.startswith("scene") else None
            if n in fill:
                fill[n]["notes"] = ("CHECK: " + e + " | " + fill[n].get("notes", ""))[:300]
        print("  still open (marked CHECK in the board's notes):\n    " + "\n    ".join(errs))
    for i, r in enumerate(ranges, 1):  # the script decides the role, and where b-roll covers their voice
        if r.get("role"):
            fill.setdefault(i, {})["role"] = r["role"]
        if r.get("cold_open"):
            fill.setdefault(i, {})["cold_open"] = "yes"
        if r.get("cover"):
            fill[i].update({"layout": "cover", "visual": "none", "visual_params": "{}", "beats": "", "full": "",
                            "cover": "; ".join(f"{c['file']}|{c['in']}|{c['dur']}|0.5" for c in r["cover"])})
    for i, r in enumerate(ranges, 1):  # privacy: phone calls need the creative director's OK
        if not r.get("card") and "phone_call" in flags(con, r["file"], r["in"], r["out"]):
            fill.setdefault(i, {})["notes"] = ("PHONE CALL - needs the creative director's OK before posting. " +
                                               fill.get(i, {}).get("notes", ""))[:300]
    path = make_board(slug, ranges, fill)
    rec = safe_output(REPO / "projects" / slug / "ai_draft.json")
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps({"provider": name, "model": PROVIDERS["board"]["models"].get(name),
                               "concept": concept, "ranges": ranges, "draft": out, "open_problems": errs},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  {out['summary']}\n  board: {path}\n  draft record: {rec}")
    return path


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--ranges", required=True, help="JSON file: [{file, in, out} | {card: true}] in story order")
    ap.add_argument("--concept", default="")
    ap.add_argument("--example", default=None, help="slug of an approved board to show as an example")
    ap.add_argument("--provider", default=None)
    ap.add_argument("--dry-run", action="store_true", help="print the prompt; send nothing")
    ap.add_argument("--no-broll", action="store_true", help="do not offer b-roll (no Showcase)")
    a = ap.parse_args()
    ranges = json.loads(Path(a.ranges).read_text(encoding="utf-8"))
    draft(a.slug, [r for r in ranges], a.concept, a.example, a.provider, a.dry_run, not a.no_broll)


if __name__ == "__main__":
    main()
