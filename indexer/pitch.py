"""AI pitches video ideas from one shoot day (any provider). Proposals only: nothing is cut or rendered.

    .venv\\Scripts\\python -m indexer.pitch --session 1 [--n 3] [--dry-run]
    .venv\\Scripts\\python -m indexer.pitch --all-new [--min-words 1000]   # every day that has no pitches yet

The model sees what was filmed (moment descriptions) and everything said (numbered transcript; private
sentences already removed, phone calls marked), the creative director's logged decisions, and the
concepts that already exist (so it does not repeat them). It returns concepts that cite real moments.
Saved to the `concepts` table (status 'proposed') and <Content Engine folder>\\Concepts\\<date>_day<N>.md.
A human picks one; `python -m indexer.make --concept <id>` then writes a content plan to develop together.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import db
from .config import AUDIENCE, CONCEPTS, REPO, WHO, safe_output
from .privacy import BLOCK, RULE as PRIVACY_RULE, text_hits
from .providers import PROVIDERS, describe_frames, is_cloud
from .select import numbered_transcript

CONCEPTS_DIR = CONCEPTS

SCHEMA = {
    "type": "object",
    "properties": {
        "session_label": {"type": "string"},
        "concepts": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "lesson": {"type": "string"},
                "teaching_lines": {"type": "array", "items": {"type": "string"}},
                "value": {"type": "integer"},
                "seconds": {"type": "integer"},
                "hook": {"type": "string"},
                "pillar": {"type": "string"},
                "angle": {"type": "string"},
                "format": {"type": "string", "enum": ["talking explainer", "b-roll montage", "story", "tour"]},
                "moment_ids": {"type": "array", "items": {"type": "integer"}},
                "strength": {"type": "integer"},
                "why": {"type": "string"},
                "risks": {"type": "string"},
                "tools": {"type": "array", "items": {"type": "object", "properties": {
                    "name": {"type": "string"}, "where": {"type": "string"}},
                    "required": ["name", "where"], "additionalProperties": False}},
            },
            "required": ["title", "lesson", "teaching_lines", "value", "seconds", "hook", "pillar", "angle", "format",
                         "moment_ids", "strength", "why", "risks", "tools"],
            "additionalProperties": False}},
    },
    "required": ["session_label", "concepts"],
    "additionalProperties": False,
}

RULES = """You are the content strategist for a <WHO>'s short-form channel (Reels/TikTok).
From ONE shoot day, pitch the best short videos it can make. Only pitch what the footage can really
carry: every concept must cite the moment ids that hold its key lines and shots.
- hook: the first line on screen or said, specific and human (no clickbait).
- angle: the one idea the video argues, in two or three sentences. Think in complete spoken thoughts.
- format: talking explainer (someone explains on camera; best fit for this engine), story, tour, or
  b-roll montage (needs a voiceover the creator would record).
- strength 1-5: how well the footage itself supports it (5 = the strong lines are already said on camera).
- why: why this would stop a scroll and why it fits this creator. risks: what may be missing or weak.
- Do not repeat an existing concept.

THE VALUE TEST (most important; the creator rejected a video because "the viewer doesn't get anything out of it"):
- Every concept must TEACH. `lesson`: the one thing a viewer walks away knowing, written so they could repeat
  it to a friend: the how or the why, not just what happened ("here is what we did today" fails;
  a reusable rule with the reason behind it passes).
- `teaching_lines`: the sentence ids (s12 ...) where the creator ACTUALLY explains that how/why on camera.
  At least two. If the footage only narrates what is happening without explaining it, it is not a concept.
- `value` 1-5: how much <AUDIENCE> learn (5 = a reusable rule or insight they did not know,
  explained clearly on camera; 3 = interesting but thin; 1 = a progress update). Only pitch value >= 4.
  If the day has fewer real lessons than asked, pitch fewer. Fewer and better beats filler.
- `seconds`: the length the lesson needs. Main platform is Instagram Reels, so 60-180 s is fine when the
  explanation needs it; never cut a lesson short to stay brief.
- Good lessons for this audience: why the creator makes a choice, what it costs or saves, the mistake most
  people make, how to tell good work from bad, what happens behind the scenes, a real problem and how it
  was solved.
- tools: which toolbox tools (names from the Toolbox section below) this video should use and where, citing
  sentence ids, e.g. {"name": "Cold open", "where": "s88-s90: the sharpest one-line lesson, played first"}.
  Look actively for a cold open: the funniest or sharpest finished line that sits mid-story. Only tools whose
  "when" fits; [] if none. Never a `parked` tool.
- session_label: a short neutral name for the day (what/where, e.g. "Kitchen shoot, recipe test"); no
  addresses, no family.
"""
RULES = RULES.replace("<WHO>", WHO).replace("<AUDIENCE>", AUDIENCE)


def session_brief(con, sid: int) -> tuple[str, set[int]]:
    rows = con.execute("SELECT m.id, f.filename, m.start, m.end, m.type, m.tier, m.special_moment, m.description, "
                       "m.sensitive FROM moments m JOIN files f ON f.id=m.file_id WHERE m.session_id=? AND "
                       "m.description IS NOT NULL ORDER BY f.capture_time, m.start", (sid,)).fetchall()
    lines, ok = [], set()
    for mid, fn, a, b, typ, tier, sp, desc, sens in rows:
        fl = set(json.loads(sens or "[]"))
        if fl & BLOCK or tier == "skip":
            continue
        ok.add(mid)
        tag = " [PHONE CALL]" if "phone_call" in fl else ""
        lines.append(f"m{mid} {fn} {a:.0f}-{b:.0f}s {typ}/{tier}{' SPECIAL' if sp else ''}{tag}: {desc}")
    return "\n".join(lines), ok


def pitch(sid: int, n: int = 3, provider: str | None = None, dry_run: bool = False, replace: bool = False) -> list[int]:
    con = db.connect()
    name = provider or PROVIDERS["board"]["default"]
    privacy, label, start = con.execute("SELECT privacy, label, start_time FROM sessions WHERE id=?", (sid,)).fetchone()
    if is_cloud(name) and privacy != "cloud_ok":
        raise SystemExit(f"refusing: session {sid} is local_only; a cloud model may not see it")
    moments, ok = session_brief(con, sid)
    if not ok:
        print(f"  session {sid}: nothing described yet; run describe first")
        return []
    said, table = numbered_transcript(con, sid)
    mine = set()
    for cid, m in con.execute("SELECT id, moment_ids FROM concepts WHERE status='proposed'"):
        if set(json.loads(m or "[]")) & ok:
            mine.add(cid)
    q = "SELECT title, hook FROM concepts" + (" WHERE status!='superseded'" if not replace else
                                              f" WHERE status!='superseded' AND id NOT IN ({','.join(map(str, mine)) or '0'})")
    existing = "\n".join(f"- {r[0]}: {r[1]}" for r in con.execute(q))
    log = (REPO / "taste" / "decisions_log.md").read_text(encoding="utf-8")
    tools = (REPO / "knowledge" / "toolbox.md").read_text(encoding="utf-8")
    system = (RULES + "\n" + PRIVACY_RULE + "\n\n# Creative director's logged decisions\n" + log
              + "\n\n" + tools)
    prompt = (f"Shoot day {sid} ({start[:10]}{', ' + label if label else ''}). Pitch {n} concepts, best first.\n\n"
              f"Existing concepts (do not repeat):\n{existing or '(none)'}\n\n"
              f"What was filmed (moment id, clip, seconds, type/tier, description):\n{moments}\n\n"
              f"Everything said that day:\n{said}")
    if dry_run:
        print(prompt[:4000] + "\n...")
        print(f"\n(~{(len(system) + len(prompt)) // 4} tokens; private hits in prompt: {text_hits(prompt) or 'none'}; nothing sent)")
        return []

    def check(out):
        errs = []
        for i, c in enumerate(out["concepts"], 1):
            bad = [m for m in c["moment_ids"] if m not in ok]
            if bad or not c["moment_ids"]:
                errs.append(f"concept {i}: moment ids {bad or '[]'} are not usable moments of this day")
            hits = text_hits(" ".join([c["title"], c["hook"], c["angle"], c["lesson"]]))
            if hits:
                errs.append(f"concept {i}: remove private details {hits}")
            bad_l = [s for s in c["teaching_lines"] if s not in table]
            if bad_l or len(c["teaching_lines"]) < 2:
                errs.append(f"concept {i}: teaching_lines must be at least two real sentence ids (bad: {bad_l})")
            if c["value"] < 4:
                errs.append(f"concept {i}: value {c['value']} < 4; drop it or find a real lesson")
        if text_hits(out["session_label"]):
            errs.append("session_label contains private details")
        return errs

    out = describe_frames(name, "board", [], prompt, system, SCHEMA)
    errs = check(out)
    if errs:
        print("  fixing: " + "; ".join(errs))
        out = describe_frames(name, "board", [], prompt, system, SCHEMA,
                              fix="Your previous answer:\n" + json.dumps(out) +
                              "\n\nFix exactly these problems and answer again in full:\n- " + "\n- ".join(errs))
        errs = check(out)
        out["concepts"] = [c for i, c in enumerate(out["concepts"], 1) if not any(e.startswith(f"concept {i}:") for e in errs)]
    if replace and mine and out["concepts"]:
        con.execute(f"UPDATE concepts SET status='superseded' WHERE id IN ({','.join(map(str, mine))})")
    ids = []
    for c in out["concepts"]:
        cur = con.execute("INSERT INTO concepts(title, hook, pillar, moment_ids, voiceover, status) VALUES(?,?,?,?,?,?)",
                          (c["title"], c["hook"], c["pillar"], json.dumps(c["moment_ids"]),
                           f"LESSON: {c['lesson']}\n{c['angle']}\nFormat: {c['format']}, ~{c['seconds']}s. "
                           f"Value {c['value']}/5, strength {c['strength']}/5. Teaching lines: {', '.join(c['teaching_lines'])}. "
                           f"Why: {c['why']} Risks: {c['risks']}"
                           + "".join(f"\nTool: {t['name']} ({t['where']})" for t in c.get("tools", [])),
                           "proposed"))
        ids.append(cur.lastrowid)
    con.execute("UPDATE sessions SET proposed_label=? WHERE id=?", (out["session_label"], sid))
    con.commit()
    md = [f"# Day {sid} ({start[:10]}): {out['session_label']}\n",
          "Proposals only. Nothing has been cut. Pick one (or redirect), then:",
          "`python -m indexer.make --concept <id>` writes a content plan to develop together.\n"]
    for cid, c in zip(ids, out["concepts"]):
        said_lines = [f"> \"{table[s][3]}\"" for s in c["teaching_lines"] if s in table]
        md += [f"## Concept {cid}: {c['title']}  (value {c['value']}/5, footage {c['strength']}/5, ~{c['seconds']}s)\n",
               f"**The viewer learns:** {c['lesson']}\n", "**Where you explain it on camera:**\n", *said_lines, "",
               f"**Hook:** {c['hook']}\n", f"**Angle:** {c['angle']}\n", f"**Pillar:** {c['pillar']}\n",
               f"**Why:** {c['why']}\n", f"**Risks:** {c['risks']}\n",
               *([f"**Tools:** " + "; ".join(f"{t['name']} ({t['where']})" for t in c["tools"]) + "\n"]
                 if c.get("tools") else []),
               f"**Moments:** {', '.join(map(str, c['moment_ids']))}\n"]
    path = safe_output(CONCEPTS_DIR / f"{start[:10]}_day{sid}.md")
    path.write_text("\n".join(md), encoding="utf-8")
    print(f"  day {sid} ({out['session_label']}): {len(ids)} concepts -> {path}")
    for cid, c in zip(ids, out["concepts"]):
        print(f"    #{cid} [value {c['value']}/5, footage {c['strength']}/5, ~{c['seconds']}s] {c['title']}\n        LESSON: {c['lesson']}")
    return ids


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--session", type=int)
    g.add_argument("--all-new", action="store_true", help="every cloud_ok day with no pitches yet")
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--min-words", type=int, default=1000)
    ap.add_argument("--provider")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace", action="store_true", help="re-pitch: this day's old proposals become 'superseded'")
    a = ap.parse_args()
    if a.session:
        pitch(a.session, a.n, a.provider, a.dry_run, a.replace)
        return
    con = db.connect()
    pitched = set()
    for (m,) in con.execute("SELECT moment_ids FROM concepts"):
        ids = json.loads(m or "[]")
        if ids:
            r = con.execute(f"SELECT DISTINCT session_id FROM moments WHERE id IN ({','.join('?' * len(ids))})", ids)
            pitched |= {x[0] for x in r}
    days = con.execute("SELECT s.id, (SELECT COUNT(*) FROM words w JOIN files f ON f.id=w.file_id WHERE f.session_id=s.id) "
                       "FROM sessions s WHERE s.privacy='cloud_ok' ORDER BY s.start_time").fetchall()
    for sid, words in days:
        if sid not in pitched and words >= a.min_words:
            pitch(sid, a.n, a.provider, a.dry_run)


if __name__ == "__main__":
    main()
