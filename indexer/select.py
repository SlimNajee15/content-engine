"""AI picks the clips for a concept: which spoken sentences, in what order (any provider).

    .venv\\Scripts\\python -m indexer.select --concept 1 [--slug my-video] [--seconds 60-95] [--dry-run]

The model sees every sentence said in the concept's session (numbered s1, s2, ...), what each clip
shows, and the creative director's rules. It returns scenes as sentence spans, so every cut starts
and ends on a whole sentence: never mid-word, never mid-thought. Spans are validated (same clip,
in order, no overlap, total length) and sent back once to fix if wrong.
Writes projects/<slug>/ranges.json for `indexer.draft`.

Privacy: a local_only session is never sent to a cloud model.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from . import db
from .board import sentences
from .config import REPO, safe_output
from .privacy import BLOCK, RULE as PRIVACY_RULE, flags
from .providers import PROVIDERS, describe_frames, is_cloud

SCHEMA = {
    "type": "object",
    "properties": {
        "slug": {"type": "string"},
        "scenes": {"type": "array", "items": {
            "type": "object",
            "properties": {"from": {"type": "string"}, "to": {"type": "string"}, "why": {"type": "string"}},
            "required": ["from", "to", "why"], "additionalProperties": False}},
        "end_card": {"type": "boolean"},
        "lesson": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["slug", "lesson", "scenes", "end_card", "summary"],
    "additionalProperties": False,
}

RULES = """You are the story editor for short vertical videos (Reels/TikTok) cut from real footage.
Pick the spoken sentences that tell ONE idea well, in story order, and return them as scenes.

- Every video TEACHES one clear, concrete thing. The audience's favourite reaction is "I learned something"
  and their most common comment is "how?". Write that one thing in `lesson`, as a sentence a viewer could
  repeat to a friend (the how/why, not just what happened). Then pick the sentences that set it up,
  explain the how/why, and land the payoff. Look beyond the concept's own moments: search the whole day,
  especially the clips just before and after, for the setup or the explanation that makes it click.
  If the footage cannot really teach it, say so in `summary` and pick the best lesson it CAN teach.

- A scene is a span of consecutive sentences from ONE clip ("from": "s12", "to": "s15").
  A new scene starts when the clip changes, or when the next part should look different
  (a new idea, a new graphic, a strong line that deserves full screen).
- Open on the strongest, most human line (the hook is the people, not a graphic).
- Complete thoughts only: never end a scene on a sentence that the next sentence finishes,
  and never start on a sentence that depends on one you left out. Let explanations play through.
- Cut repetition, false starts, small talk and filler. Keep the specific, concrete example.
- Story order may differ from filmed order, but keep a conversation's logic intact.
- Total spoken length should land in the target range. If the idea needs more, say so in `summary`
  and suggest splitting it into two videos rather than truncating.
- end_card: true if the video should close on a short end card that restates the idea.
- why (per scene): the STORY reason this span is in the video (what it says, why here). Do not plan visuals,
  graphics, b-roll or layout; the board editor decides those.
- summary: the story you chose and what you left out, and any risk in the footage (e.g. a mid-sentence start).
- slug: short kebab-case name for the video (e.g. "step-negative-10").
Follow the creative director's logged decisions below; never repeat a mistake they corrected.
"""


def _session_of(con, concept: dict) -> int:
    ids = json.loads(concept["moment_ids"] or "[]")
    row = con.execute(f"SELECT session_id FROM moments WHERE id IN ({','.join('?' * len(ids))}) "
                      "GROUP BY session_id ORDER BY COUNT(*) DESC LIMIT 1", ids).fetchone()
    if not row:
        raise SystemExit("concept has no moments")
    return row[0]


def split_long(con, fid: int, fn: str, sents: list, max_len: float = 12.0) -> list:
    """Fast talkers: the transcript can run 2 minutes with no gaps between words. Split such runs at
    their quietest word boundaries (breaths between thoughts, measured in the audio) until every
    piece is <= max_len seconds, so the editor can choose inside a monologue."""
    if all(b - a <= max_len for a, b, _ in sents):
        return sents
    from .plan import _rms_track
    audio = con.execute("SELECT audio_path FROM files WHERE id=?", (fid,)).fetchone()[0]
    rms, step = _rms_track(audio)

    def quiet(t: float) -> float:
        i, j = max(0, int((t - 0.1) / step)), int((t + 0.1) / step) + 1
        return float(rms[i:j].mean()) if j > i else 1.0

    out = []
    for a, b, text in sents:
        ws = con.execute("SELECT start, end, word FROM words WHERE file_id=? AND start>=? AND start<=? ORDER BY start",
                         (fid, a - 0.01, b)).fetchall()
        parts = [ws]
        while any(p[-1][1] - p[0][0] > max_len for p in parts):
            nxt = []
            for p in parts:
                if p[-1][1] - p[0][0] <= max_len or len(p) < 4:
                    nxt.append(p)
                    continue
                cands = [k for k in range(1, len(p)) if p[k][0] - p[0][0] >= 3 and p[-1][1] - p[k][0] >= 3]
                if not cands:
                    nxt.append(p)
                    continue
                k = min(cands, key=lambda k: quiet((p[k - 1][1] + p[k][0]) / 2))
                nxt += [p[:k], p[k:]]
            if len(nxt) == len(parts):
                break
            parts = nxt
        out += [(p[0][0], p[-1][1], " ".join(w[2].strip() for w in p)) for p in parts]
    return out


def numbered_transcript(con, session_id: int) -> tuple[str, dict]:
    """All sentences of a session as 's1 [file 12.3-15.0] text', with a lookup table."""
    files = con.execute("SELECT id, filename, duration FROM files WHERE session_id=? AND transcribed_at IS NOT NULL "
                        "ORDER BY capture_time, filename", (session_id,)).fetchall()
    lines, table, k = [], {}, 0
    for fid, fn, dur in files:
        sents = split_long(con, fid, fn, sentences(con, fn, 0.0, float(dur or 0) + 1))
        if not sents:
            continue
        shows = con.execute("SELECT description FROM moments WHERE file_id=? AND description IS NOT NULL "
                            "ORDER BY start LIMIT 2", (fid,)).fetchall()
        lines.append(f"\n### clip {fn} ({dur:.0f}s). Shows: {' '.join(r[0] for r in shows)[:300]}")
        for a, b, text in sents:
            fl = flags(con, fn, a, b)
            if fl & BLOCK:
                continue  # address / phone number / family: never offered for a video
            if "phone_call" in fl:
                text = "[PHONE CALL] " + text
            k += 1
            table[f"s{k}"] = (fn, a, b, text)
            lines.append(f"s{k} [{a:.1f}-{b:.1f}] {text}")
    return "\n".join(lines), table


def validate(out: dict, table: dict, lo: float, hi: float) -> list[str]:
    errs, spans, total = [], [], 0.0
    order = {sid: i for i, sid in enumerate(table)}
    for n, sc in enumerate(out["scenes"], 1):
        a, b = sc["from"], sc["to"]
        if a not in table or b not in table:
            errs.append(f"scene {n}: unknown sentence id {a if a not in table else b}")
            continue
        if table[a][0] != table[b][0]:
            errs.append(f"scene {n}: {a} and {b} are in different clips; a scene is one clip")
            continue
        if order[a] > order[b]:
            errs.append(f"scene {n}: {a} comes after {b}")
            continue
        fn, start, end = table[a][0], table[a][1], table[b][2]
        for m, (f2, s2, e2) in enumerate(spans, 1):
            if f2 == fn and start < e2 and s2 < end:
                errs.append(f"scene {n} overlaps scene {m} (same words twice)")
        spans.append((fn, start, end))
        total += end - start
    if not errs and not lo <= total <= hi:
        errs.append(f"total spoken length is {total:.0f}s; target is {lo:.0f}-{hi:.0f}s")
    return errs


def to_ranges(out: dict, table: dict) -> list[dict]:
    ranges = []
    for sc in out["scenes"]:
        fn, a, _b, _t = table[sc["from"]]
        b = table[sc["to"]][2]
        ranges.append({"file": fn, "in": round(a, 2), "out": round(b, 2), "why": sc["why"]})
    if out["end_card"]:
        ranges.append({"card": True})
    return ranges


def select(concept_id: int, slug: str | None = None, seconds: str = "60-95", provider: str | None = None,
           dry_run: bool = False, notes: str = "") -> tuple[str, list[dict]] | None:
    con = db.connect()
    concept = con.execute("SELECT * FROM concepts WHERE id=?", (concept_id,)).fetchone()
    if not concept:
        raise SystemExit(f"no concept {concept_id}")
    sid = _session_of(con, concept)
    privacy, label = con.execute("SELECT privacy, label FROM sessions WHERE id=?", (sid,)).fetchone()
    name = provider or PROVIDERS["board"]["default"]
    if is_cloud(name) and (privacy or "local_only") != "cloud_ok":
        raise SystemExit(f"refusing: session {sid} ({label}) is local_only; a cloud model may not see it")
    lo, hi = (float(x) for x in seconds.split("-"))
    text, table = numbered_transcript(con, sid)
    log = (REPO / "taste" / "decisions_log.md").read_text(encoding="utf-8")
    system = RULES + "\n" + PRIVACY_RULE + "\n\n# Creative director's logged decisions\n" + log
    if notes:
        log += f"\n\nNOTES FROM THE CREATIVE DIRECTOR ON THIS VIDEO (follow these first):\n{notes}\n"
    prompt = (f"Concept: {concept['title']}\nHook idea: {concept['hook']}\nAngle / voiceover idea: {concept['voiceover']}\n"
              f"Pillar: {concept['pillar']}\nTarget spoken length: {lo:.0f}-{hi:.0f} seconds.\n\n"
              f"Everything said during the session '{label}':\n{text}")
    if dry_run:
        print(system[:800] + "\n...\n" + prompt[:3000] + "\n...")
        print(f"\n(prompt ~{(len(system) + len(prompt)) // 4} tokens, {len(table)} sentences; nothing sent)")
        return None
    out = describe_frames(name, "board", [], prompt, system, SCHEMA)
    errs = validate(out, table, lo, hi)
    if errs:
        print("  first pick had problems, asking the model to fix:\n    " + "\n    ".join(errs))
        out = describe_frames(name, "board", [], prompt, system, SCHEMA,
                              fix="Your previous answer:\n" + json.dumps(out) +
                              "\n\nFix exactly these problems and answer again in full:\n- " + "\n- ".join(errs))
        errs = validate(out, table, lo, hi)
        if errs:
            raise SystemExit("clip selection still invalid: " + "; ".join(errs))
    slug = slug or re.sub(r"[^a-z0-9-]+", "-", out["slug"].lower()).strip("-")
    ranges = to_ranges(out, table)
    path = safe_output(REPO / "projects" / slug / "ranges.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ranges, indent=1, ensure_ascii=False), encoding="utf-8")
    (path.parent / "selection.json").write_text(json.dumps({"concept": concept_id, "notes": notes, "lesson": out["lesson"],
                                                            "summary": out["summary"],
                                                            "scenes": [{**sc, "said": table[sc["from"]][3] + " ... " + table[sc["to"]][3]}
                                                                       for sc in out["scenes"]]},
                                                           indent=1, ensure_ascii=False), encoding="utf-8")
    total = sum(r["out"] - r["in"] for r in ranges if not r.get("card"))
    print(f"  LESSON: {out['lesson']}\n  {out['summary']}\n  {len(out['scenes'])} scenes, {total:.0f}s spoken -> {path}")
    for sc in out["scenes"]:
        print(f"    {sc['from']}-{sc['to']}: {table[sc['from']][3][:70]} ... {table[sc['to']][3][-50:]}")
    return slug, ranges


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--concept", type=int, required=True)
    ap.add_argument("--slug")
    ap.add_argument("--seconds", default="60-95", help="target spoken length, e.g. 45-70")
    ap.add_argument("--provider")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--notes", default="", help="creative-director notes on the story (what to keep, cut, open on)")
    a = ap.parse_args()
    select(a.concept, a.slug, a.seconds, a.provider, a.dry_run, a.notes)


if __name__ == "__main__":
    main()
