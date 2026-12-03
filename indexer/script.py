"""The script step: build a STORY from the creator's own words, then say what the viewer sees on every line.

    .venv\\Scripts\\python -m indexer.script --concept 28 [--slug x] [--seconds 60-150] [--notes "..."] [--days 1,12]
        -> projects/<slug>/script.json + ranges.json (for indexer.draft). No render.
    .venv\\Scripts\\python -m indexer.script --topic "why we recess the slab for a curbless shower"
        -> a SHOOT script (talking points to film) in <Content Engine folder>\\Concepts\\<slug>_shoot.md

Footage-first: the model reads everything said that day (and other days with --days), picks a story format
(breakdown / tutorial / listicle / story / tour), and assembles it from whole sentences in any order, from any
clip: the creator's real voice, rewritten into a better story. Every beat has a role (hook, lock-in, body,
rehook, payoff, close) and a picture: the creator on camera, real b-roll laid over their voice (silent shots
from the day), or a full-screen animation over their voice. A role the footage cannot fill becomes a PICKUP
line (short, in their voice) for them to record; it is never passed off as already said.
Craft rules: knowledge/storytelling.md. The creative director's notes outrank them.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from . import db
from .config import CONCEPTS, REPO, WHO, safe_output
from .privacy import BLOCK, RULE as PRIVACY_RULE, text_hits
from .providers import PROVIDERS, describe_frames, is_cloud
from .select import _session_of, numbered_transcript

ROLES = ["hook", "lock_in", "body", "rehook", "payoff", "close"]
PICTURES = ["me", "broll", "animation"]

BEAT = {
    "type": "object",
    "properties": {
        "role": {"type": "string", "enum": ROLES},
        "from": {"type": "string"}, "to": {"type": "string"},
        "pickup": {"type": "string"},
        "picture": {"type": "string", "enum": PICTURES},
        "broll": {"type": "array", "items": {"type": "string"}},
        "animation": {"type": "string"},
        "why": {"type": "string"},
    },
    "required": ["role", "from", "to", "pickup", "picture", "broll", "animation", "why"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "slug": {"type": "string"},
        "lesson": {"type": "string"},
        "format": {"type": "string", "enum": ["breakdown", "tutorial", "listicle", "story", "tour"]},
        "hooks": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "source": {"type": "string"}},
            "required": ["text", "source"], "additionalProperties": False}},
        "lock_in": {"type": "string", "enum": ["proof", "before_after", "contrast", "named_idea", "objection", "stakes"]},
        "beats": {"type": "array", "items": BEAT},
        "end_card": {"type": "boolean"},
        # toolbox (knowledge/toolbox.md): a COPY of a later span played first; empty from/to = no cold open
        "cold_open": {"type": "object", "properties": {
            "from": {"type": "string"}, "to": {"type": "string"}, "why": {"type": "string"}},
            "required": ["from", "to", "why"], "additionalProperties": False},
        "tools": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "where": {"type": "string"}},
            "required": ["name", "where"], "additionalProperties": False}},
        "audit": {"type": "array", "items": {"type": "object", "properties": {
            "check": {"type": "string"}, "ok": {"type": "boolean"}, "note": {"type": "string"}},
            "required": ["check", "ok", "note"], "additionalProperties": False}},
        "summary": {"type": "string"},
    },
    "required": ["slug", "lesson", "format", "hooks", "lock_in", "beats", "end_card", "cold_open", "tools", "audit",
                 "summary"],
    "additionalProperties": False,
}

RULES = """You are the story writer for a <WHO>'s short videos (Instagram Reels first; 60-180 s is fine when the
lesson needs it). You write the script FROM THEIR OWN WORDS: pick whole sentences they actually said, from any
clip that day, in whatever order tells the best story. You are rewriting the story, not their sentences.

- Start from the lesson: the one thing a viewer can repeat to a friend (the how/why). Choose a format.
- Beats, in story order. Each beat is a span of consecutive sentences from ONE clip ("from": "s12",
  "to": "s14", "pickup": "") OR a pickup line ("from": "", "to": "", "pickup": "<1-2 short sentences>").
- Roles: exactly one hook (first beat), a lock-in in the first ~8 s, 1-3 body blocks (one idea each),
  a rehook before a second body block if the video runs past ~30 s, a payoff that delivers the hook's
  promise, an optional close. The craft guide below explains each role.
- Pickups ONLY where the footage truly cannot do the job (usually the why, or the payoff). At most 3. Write
  them the way THEY talk (short, plain, their phrases from the transcript), never as a narrator. A pickup is
  something they will record on their phone; never pretend it was said.
- Complete thoughts: never start on a sentence that depends on one you left out; never end a beat on a
  sentence the next one finishes. Cut repetition, false starts, filler, small talk.
- picture (what the viewer SEES while that beat's voice plays):
  "me" = them on camera (the hook should usually be them); "broll" = real silent shots laid over their voice,
  listed by id from the b-roll list (only ids from the list; they must actually show what they are saying);
  "animation" = a full-screen or stacked diagram that EXPLAINS the mechanism (describe it in `animation`).
  Their voice can come from one clip while the picture comes from another. Prefer real b-roll as proof,
  animation to explain how something works, them on camera for opinions and the human moments.
- hooks: three options; `source` is the sentence id if they said it, or "pickup".
- audit: run the script audit from the craft guide (lesson, hook clarity, runway, lock-in, promise->payoff,
  claim->evidence, rhythm, filler, privacy). ok=false with a short note where it fails. Numbers, costs and
  technical claims must be things they said; never invent facts.
- tools: the toolbox tools (names from the Toolbox section below) this video should use and where, e.g.
  {"name": "Cold open", "where": "s41-s43, the line about not breaking up over one bad day"}. Only tools whose
  "when" fits; one or two is plenty; [] if none fit. Never use a `parked` tool.
- cold_open: if the strongest line (a lesson or a laugh, a finished thought, 5-12 s) sits later in the story,
  set from/to to that span of ONE clip. It is a COPY played before the hook: the same sentences must ALSO be
  inside a later beat, in context. The hook beat then starts the story. Otherwise from/to = "" (most videos).
- summary: the story in two sentences, what you left out, and what the pickups are for.
- slug: short kebab-case name.
"""

SHOOT_RULES = """You write SHOOT scripts for a <WHO> who films themselves. Talking points, not a
teleprompter read: they speak naturally. Give: the hook line to say first (3 options), the lock-in (what to
show or say in the first 8 s), 2-3 body points each with WHAT TO SHOW while saying it (specific shots to
grab, close-ups, a walk), the payoff line, and a b-roll shot list for the camera operator (silent shots).
Plain words, their voice (short sentences, their own everyday language). No invented numbers: mark any number they must
confirm as [confirm]. Follow the craft guide and privacy rules below.
tools: the toolbox tools (names from the Toolbox section) this video should use and where; [] if none fit;
never a `parked` tool. cold_open: if one point's line would make a stronger opening than the hook (a lesson or
a laugh), write that line here; the edit will play it first, flash, then start the story. Else "".
"""
RULES = RULES.replace("<WHO>", WHO)
SHOOT_RULES = SHOOT_RULES.replace("<WHO>", WHO)

SHOOT_SCHEMA = {
    "type": "object",
    "properties": {
        "slug": {"type": "string"}, "lesson": {"type": "string"},
        "format": {"type": "string", "enum": ["breakdown", "tutorial", "listicle", "story", "tour"]},
        "hooks": {"type": "array", "items": {"type": "string"}},
        "lock_in": {"type": "string"},
        "points": {"type": "array", "items": {"type": "object", "properties": {
            "say": {"type": "string"}, "show": {"type": "string"}}, "required": ["say", "show"], "additionalProperties": False}},
        "payoff": {"type": "string"}, "close": {"type": "string"},
        "broll_shots": {"type": "array", "items": {"type": "string"}},
        "seconds": {"type": "integer"},
        "cold_open": {"type": "string"},
        "tools": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "where": {"type": "string"}},
            "required": ["name", "where"], "additionalProperties": False}},
    },
    "required": ["slug", "lesson", "format", "hooks", "lock_in", "points", "payoff", "close", "broll_shots", "seconds",
                 "cold_open", "tools"],
    "additionalProperties": False,
}


def _craft() -> str:
    parts = []
    for p in (REPO / "knowledge" / "storytelling.md", REPO / "knowledge" / "toolbox.md",
              REPO / "taste" / "decisions_log.md"):
        if p.exists():
            parts.append(p.read_text(encoding="utf-8"))
    voice = (REPO / "taste" / "brand_voice.md").read_text(encoding="utf-8")
    if voice.count("_To be filled in") < 2:
        parts.append(voice)
    return "\n\n".join(parts)


def broll_list(con, sids: list[int], limit: int = 80) -> dict[str, dict]:
    """Silent / visual shots from these days: b-roll, details, establishing shots, walkthroughs.
    Private moments (address, phone number, family, phone calls) are never offered."""
    rows = con.execute(
        f"SELECT m.id, f.filename, m.start, m.end, m.type, m.description, m.sensitive FROM moments m "
        f"JOIN files f ON f.id=m.file_id WHERE m.session_id IN ({','.join('?' * len(sids))}) "
        f"AND m.type IN ('b_roll','detail','establishing','walkthrough') AND m.tier IN ('keeper','usable') "
        f"AND m.end - m.start >= 1.5 AND m.description IS NOT NULL "
        f"ORDER BY m.tier='keeper' DESC, m.special_moment DESC, m.id", sids).fetchall()
    out = {}
    for mid, fn, a, b, typ, desc, sens in rows:
        if set(json.loads(sens or "[]")) & (BLOCK | {"phone_call"}):
            continue
        out[f"m{mid}"] = {"file": fn, "in": round(a + 0.3, 2), "dur": round(min(b - a - 0.4, 6.0), 2), "type": typ, "desc": desc}
        if len(out) >= limit:
            break
    return out


def _dur(beat: dict, table: dict) -> float:
    if beat["pickup"]:
        return len(beat["pickup"].split()) / 2.7  # about how fast people talk
    return table[beat["to"]][2] - table[beat["from"]][1]


COLD_MIN, COLD_MAX = 4.0, 14.0  # seconds (toolbox: Cold open)


def _cold_dur(out: dict, table: dict) -> float:
    co = out.get("cold_open") or {}
    if not co.get("from") or co["from"] not in table or co.get("to") not in table:
        return 0.0
    return table[co["to"]][2] - table[co["from"]][1]


def _check_cold_open(co: dict, beats: list[dict], table: dict, order: dict) -> list[str]:
    """A cold open is a copy of a later span: one clip, 4-14 s, and also inside a later beat (in context)."""
    a, z = co.get("from", ""), co.get("to", "")
    if not a and not z:
        return []
    if a not in table or z not in table:
        return [f"cold_open: unknown sentence id {a if a not in table else z} (use empty from/to for none)"]
    if table[a][0] != table[z][0] or order[a] > order[z]:
        return ["cold_open: from/to must be one span of ONE clip, in order"]
    secs = table[z][2] - table[a][1]
    if not COLD_MIN <= secs <= COLD_MAX:
        return [f"cold_open is {secs:.0f}s; keep it {COLD_MIN:.0f}-{COLD_MAX:.0f}s (one finished thought)"]
    for n, b in enumerate(beats, 1):
        if b["pickup"] or b["from"] not in order or b["to"] not in order or table[b["from"]][0] != table[a][0]:
            continue
        if n > 1 and order[b["from"]] <= order[a] and order[z] <= order[b["to"]]:
            return []
    return ["cold_open must ALSO be inside a later beat (not the first), so the line replays in context"]


def validate(out: dict, table: dict, broll: dict, lo: float, hi: float) -> list[str]:
    errs, spans = [], []
    order = {sid: i for i, sid in enumerate(table)}
    roles = [b["role"] for b in out["beats"]]
    if not out["beats"] or roles[0] != "hook":
        errs.append("the first beat must be the hook")
    if "payoff" not in roles:
        errs.append("there is no payoff beat")
    if sum(1 for b in out["beats"] if b["pickup"]) > 3:
        errs.append("more than 3 pickup lines; use more of what they already said")
    for n, b in enumerate(out["beats"], 1):
        if b["pickup"]:
            if b["from"] or b["to"]:
                errs.append(f"beat {n}: a pickup beat has empty from/to")
            if text_hits(b["pickup"]):
                errs.append(f"beat {n}: pickup has private details")
        else:
            a, z = b["from"], b["to"]
            if a not in table or z not in table:
                errs.append(f"beat {n}: unknown sentence id {a if a not in table else z}")
                continue
            if table[a][0] != table[z][0]:
                errs.append(f"beat {n}: {a} and {z} are in different clips; split into two beats")
                continue
            if order[a] > order[z]:
                errs.append(f"beat {n}: {a} comes after {z}")
                continue
            fn, s, e = table[a][0], table[a][1], table[z][2]
            for m, (f2, s2, e2) in enumerate(spans, 1):
                if f2 == fn and s < e2 and s2 < e:
                    errs.append(f"beat {n} repeats words already used in another beat")
            spans.append((fn, s, e))
        if b["picture"] == "broll":
            bad = [x for x in b["broll"] if x not in broll]
            if bad or not b["broll"]:
                errs.append(f"beat {n}: picture broll needs ids from the b-roll list (bad: {bad or 'none given'})")
        if b["picture"] == "animation" and not b["animation"].strip():
            errs.append(f"beat {n}: describe the animation")
    for h in out["hooks"]:
        if h["source"] != "pickup" and h["source"] not in table:
            errs.append(f"hook source {h['source']} is not a sentence id (use 'pickup' if new)")
    errs += _check_cold_open(out.get("cold_open") or {}, out["beats"], table, order)
    if not errs:
        total = sum(_dur(b, table) for b in out["beats"]) + _cold_dur(out, table)
        if not lo <= total <= hi:
            errs.append(f"total length is about {total:.0f}s; target is {lo:.0f}-{hi:.0f}s")
    return errs


def to_ranges(out: dict, table: dict, broll: dict) -> list[dict]:
    """Footage beats become scenes for indexer.draft (with their role and picture). Pickups are listed in
    script.json until recorded; after recording, re-run so they are cut in like any other line."""
    ranges = []
    co = out.get("cold_open") or {}
    if co.get("from") and co["from"] in table and co.get("to") in table:
        ranges.append({"file": table[co["from"]][0], "in": round(table[co["from"]][1], 2),
                       "out": round(table[co["to"]][2], 2), "why": co["why"], "role": "hook",
                       "picture": "me", "cold_open": True})
    for b in out["beats"]:
        if b["pickup"]:
            continue
        fn, a = table[b["from"]][0], table[b["from"]][1]
        r = {"file": fn, "in": round(a, 2), "out": round(table[b["to"]][2], 2), "why": b["why"],
             "role": b["role"], "picture": b["picture"]}
        if b["picture"] == "broll":
            r["cover"] = [{"id": x, **broll[x]} for x in b["broll"]]
        if b["picture"] == "animation":
            r["animation"] = b["animation"]
        ranges.append(r)
    if out["end_card"]:
        ranges.append({"card": True})
    return ranges


def script(concept_id: int, slug: str | None = None, seconds: str = "60-150", provider: str | None = None,
           notes: str = "", days: list[int] | None = None, dry_run: bool = False) -> tuple[str, list[dict]] | None:
    con = db.connect()
    concept = con.execute("SELECT * FROM concepts WHERE id=?", (concept_id,)).fetchone()
    if not concept:
        raise SystemExit(f"no concept {concept_id}")
    sids = [_session_of(con, concept)] + [d for d in (days or []) if d != _session_of(con, concept)]
    name = provider or PROVIDERS["board"]["default"]
    text, table = "", {}
    for sid in sids:
        privacy, label, start = con.execute("SELECT privacy, label, start_time FROM sessions WHERE id=?", (sid,)).fetchone()
        if is_cloud(name) and (privacy or "local_only") != "cloud_ok":
            raise SystemExit(f"refusing: session {sid} is local_only; a cloud model may not see it")
        t, tab = numbered_transcript(con, sid)
        if table:  # renumber so ids stay unique across days
            ren = {k: f"s{len(table) + i + 1}" for i, k in enumerate(tab)}
            t = re.sub(r"^s(\d+) ", lambda m: ren[f"s{m.group(1)}"] + " ", t, flags=re.M)
            tab = {ren[k]: v for k, v in tab.items()}
        table.update(tab)
        text += f"\n\n# Day {sid} ({start[:10]}{', ' + label if label else ''})\n{t}"
    broll = broll_list(con, sids)
    lo, hi = (float(x) for x in seconds.split("-"))
    system = RULES + "\n" + PRIVACY_RULE + "\n\n# Craft guide and the creative director's decisions\n" + _craft()
    prompt = (f"Concept: {concept['title']}\nHook idea: {concept['hook']}\nAngle: {concept['voiceover']}\n"
              f"Target length: {lo:.0f}-{hi:.0f} seconds.\n"
              + (f"\nCREATIVE DIRECTOR'S NOTES (follow these first):\n{notes}\n" if notes else "")
              + "\nB-roll (silent / visual shots you can lay over their voice; id, type, seconds, what it shows):\n"
              + "\n".join(f"{k} {v['type']} {v['dur']}s: {v['desc']}" for k, v in broll.items())
              + f"\n\nEverything they said:{text}")
    if dry_run:
        print(prompt[:3000] + "\n...")
        print(f"\n(~{(len(system) + len(prompt)) // 4} tokens, {len(table)} sentences, {len(broll)} b-roll; nothing sent)")
        return None
    out = describe_frames(name, "board", [], prompt, system, SCHEMA)
    errs = validate(out, table, broll, lo, hi)
    if errs:
        print("  fixing:\n    " + "\n    ".join(errs))
        out = describe_frames(name, "board", [], prompt, system, SCHEMA,
                              fix="Your previous answer:\n" + json.dumps(out) +
                              "\n\nFix exactly these problems and answer again in full:\n- " + "\n- ".join(errs))
        errs = validate(out, table, broll, lo, hi)
        if errs:
            raise SystemExit("script still invalid: " + "; ".join(errs))
    slug = slug or re.sub(r"[^a-z0-9-]+", "-", out["slug"].lower()).strip("-")
    ranges = to_ranges(out, table, broll)
    proj = REPO / "projects" / slug
    proj.mkdir(parents=True, exist_ok=True)
    for b in out["beats"]:
        b["said"] = b["pickup"] or " ".join(table[k][3] for k in list(table)[list(table).index(b["from"]):list(table).index(b["to"]) + 1])
        b["seconds"] = round(_dur(b, table), 1)
    for h in out["hooks"]:
        h["said_on_camera"] = h["source"] != "pickup"
    safe_output(proj / "ranges.json").write_text(json.dumps(ranges, indent=1, ensure_ascii=False), encoding="utf-8")
    safe_output(proj / "script.json").write_text(json.dumps({"concept": concept_id, "notes": notes, "days": sids, **out},
                                                             indent=1, ensure_ascii=False), encoding="utf-8")
    # selection.json keeps the content plan and older tools working
    (proj / "selection.json").write_text(json.dumps({
        "concept": concept_id, "notes": notes, "lesson": out["lesson"], "summary": out["summary"],
        "scenes": [{"from": b["from"], "to": b["to"], "why": f"{b['role'].replace('_', '-')}: {b['why']}", "said": b["said"]}
                   for b in out["beats"] if not b["pickup"]]}, indent=1, ensure_ascii=False), encoding="utf-8")
    total = sum(b["seconds"] for b in out["beats"]) + _cold_dur(out, table)
    print(f"  LESSON: {out['lesson']}\n  FORMAT: {out['format']}, lock-in: {out['lock_in']}, ~{total:.0f}s -> {proj}")
    for t in out.get("tools", []):
        print(f"  TOOL: {t['name']} - {t['where']}")
    co = out.get("cold_open") or {}
    if co.get("from"):
        print(f"    {'COLD OPEN':8} {co['from']}-{co['to']} [me] (replays later in context) {co['why'][:60]}")
    for b in out["beats"]:
        src = "PICKUP" if b["pickup"] else f"{b['from']}-{b['to']}"
        print(f"    {b['role']:8} {src:9} [{b['picture']}] {b['said'][:80]}")
    return slug, ranges


def shoot(topic: str, provider: str | None = None) -> str:
    name = provider or PROVIDERS["board"]["default"]
    system = SHOOT_RULES + "\n" + PRIVACY_RULE + "\n\n# Craft guide and the creative director's decisions\n" + _craft()
    out = describe_frames(name, "board", [], f"Topic for a video they will film: {topic}", system, SHOOT_SCHEMA)
    slug = re.sub(r"[^a-z0-9-]+", "-", out["slug"].lower()).strip("-")
    md = [f"# Shoot script: {topic}\n", f"**The viewer learns:** {out['lesson']}  ",
          f"**Format:** {out['format']}, about {out['seconds']}s\n", "## Say first (pick one)"]
    md += [f"- \"{h}\"" for h in out["hooks"]]
    md += ["", f"## Lock-in (first 8 seconds)\n{out['lock_in']}\n", "## Points"]
    for i, p in enumerate(out["points"], 1):
        md += [f"{i}. **Say:** {p['say']}", f"   **Show:** {p['show']}"]
    md += ["", f"## Payoff\n\"{out['payoff']}\"\n", f"## Close\n{out['close'] or '(none)'}\n", "## B-roll to grab (silent)"]
    md += [f"- {s}" for s in out["broll_shots"]]
    if out.get("cold_open"):
        md += ["", "## Cold open (edit note)", f"This line plays FIRST, then a flash, then the story from the top: "
               f"\"{out['cold_open']}\"  Say it once, in full and clean, as part of its point."]
    if out.get("tools"):
        md += ["", "## Tools for the edit"] + [f"- **{t['name']}:** {t['where']}" for t in out["tools"]]
    md += ["", "Talk it, don't read it. [confirm] = a number only you know."]
    path = safe_output(CONCEPTS / f"{slug}_shoot.md")
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"  shoot script -> {path}")
    return str(path)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--concept", type=int)
    g.add_argument("--topic")
    ap.add_argument("--slug")
    ap.add_argument("--seconds", default="60-150")
    ap.add_argument("--notes", default="")
    ap.add_argument("--days", default="", help="extra shoot days to pull lines from, e.g. 1,12")
    ap.add_argument("--provider")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.topic:
        shoot(a.topic, a.provider)
    else:
        script(a.concept, a.slug, a.seconds, a.provider, a.notes,
               [int(x) for x in a.days.split(",") if x.strip()], a.dry_run)


if __name__ == "__main__":
    main()
