"""Study another creator's video so the engine can learn from it.

    python -m indexer.study [files or folders...] [--creator NAME] [--dry-run] [--force]
    python -m indexer.study --compare [files or folders...] [--no-baseline]

Input: local video files, or folders such as <Content Engine folder>\\Study\\<creator>\\*.mp4
(no arguments = everything in the Study folder not studied yet). Links are downloaded with yt-dlp (.venv).

Per video: transcribe (same faster-whisper model as the indexer; nothing goes into the footage
DB), find cuts with ffmpeg scene detection, grab a frame at each cut plus every ~2 s, then ONE
vision-model call (indexer/providers.py) with a strict JSON schema.

Outputs:
- research/studies/<creator>_<video>.md + .json  PRIVATE (git-ignored); may name the creator.
- knowledge/study_candidates.md  the generic `adopt` techniques, no names, no quotes, each marked
  "candidate (not approved)". The creator's own videos are a baseline, not outside advice, so their
  adopt items stay in the private study only.

The model job is "study" in config/providers.yaml if present; otherwise the "vision" settings are
used with a larger output budget.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from . import providers
from .config import CUTS, EXPORTS, RAW, REPO, cache_dir, safe_output
from .media import probe, run_ffmpeg, tool
from .providers import ProviderUnavailable, describe_frames, provider_for

STUDY_DIR = EXPORTS.parent / "Study"
RESEARCH = REPO / "research" / "studies"
CANDIDATES = REPO / "knowledge" / "study_candidates.md"
OWN = "own"                       # creator label for the creator's own posted renders
SCENE = 0.3
EVERY = 2.0                       # seconds between periodic frames
MAX_FRAMES = 60                   # one request; well under provider image limits
FRAME_WIDTH = 360
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}

# "study" job: use config/providers.yaml if it has one, else vision settings with room to answer.
providers.PROVIDERS.setdefault("study", {**providers.PROVIDERS["vision"],
                                         "max_tokens": 16000, "effort": "medium"})

ROLE = {"type": "object", "additionalProperties": False,
        "required": ["role", "start", "end", "what_happens"],
        "properties": {"role": {"type": "string", "enum": ["hook", "lock_in", "body", "rehook",
                                                             "payoff", "close"]},
                       "start": {"type": "number"}, "end": {"type": "number"},
                       "what_happens": {"type": "string"}}}
SHOT = {"type": "object", "additionalProperties": False,
        "required": ["start", "end", "kind", "note"],
        "properties": {"start": {"type": "number"}, "end": {"type": "number"},
                       "kind": {"type": "string", "enum": ["talking_head", "b_roll", "graphic",
                                                            "screen", "text"]},
                       "note": {"type": "string"}}}
SOUND = {"type": "object", "additionalProperties": False, "required": ["note", "inferred"],
         "properties": {"note": {"type": "string"}, "inferred": {"type": "boolean"}}}
ADOPT = {"type": "object", "additionalProperties": False,
         "required": ["category", "technique", "how_to_apply"],
         "properties": {"category": {"type": "string", "enum": [
             "hook", "lock_in", "structure", "pacing", "shots", "graphics", "captions", "sound",
             "close"]},
             "technique": {"type": "string"}, "how_to_apply": {"type": "string"}}}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "format", "format_note", "hook_seconds", "lock_in_type", "roles",
                 "shots", "graphic_style", "caption_style", "sound", "adopt"],
    "properties": {
        "summary": {"type": "string"},
        "format": {"type": "string", "enum": ["breakdown", "tutorial", "listicle", "story", "tour"]},
        "format_note": {"type": "string"},
        "hook_seconds": {"type": "number"},
        "lock_in_type": {"type": "string", "enum": ["proof", "before_after", "contrast",
                                                    "named_concept", "objection", "stakes", "none"]},
        "roles": {"type": "array", "items": ROLE},
        "shots": {"type": "array", "items": SHOT},
        "graphic_style": {"type": "string"},
        "caption_style": {"type": "string"},
        "sound": {"type": "array", "items": SOUND},
        "adopt": {"type": "array", "items": ADOPT},
    },
}

SYSTEM = """You break down short-form videos (Reels / Shorts / TikToks) so a construction and
design-build creator can learn the craft. You get frames in time order (each labelled with its
timestamp, and whether it sits right after a detected cut) and the timed transcript.

Describe only what the frames and transcript show. Times are seconds from the start.

- format: breakdown (explains why/how something is the way it is), tutorial (teaches the viewer to
  do it), listicle (numbered or parallel items), story (events in order with a turn), tour (walks
  through a space or object).
- roles: script roles in order, each with start/end. hook = the opening that earns the next few
  seconds; lock_in = the moment that commits the viewer (lock_in_type: proof, before_after,
  contrast, named_concept, objection, stakes, or none); body = each teaching/story block; rehook =
  a mid-video line or visual that re-earns attention; payoff = where the promise is delivered;
  close = the last beat (call to action, loop, sign-off).
- hook_seconds: when the hook ends.
- shots: cover the whole runtime. talking_head = a person speaking to camera; b_roll = footage
  that is not someone talking to camera; graphic = animation, diagram, overlay-dominant frame;
  screen = screen recording / app / website; text = a frame that is mostly on-screen text.
- graphic_style / caption_style: fonts, colours, placement, motion, how often, what they add.
- sound: you cannot hear the audio. Only note what the transcript and pacing suggest (gaps with no
  speech, beat-like cut rhythm, sound-effect cues) and mark those inferred=true. inferred=false
  only for facts the transcript itself shows.
- adopt: 3 to 8 techniques another creator could reuse. Write them GENERICALLY: never name the
  creator, their brand, places or people, and never quote their words. Describe the move, not the
  line ("open on the finished result, then rewind to the problem", not what they said).
"""


# ---------- inputs ----------

def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "video"


def creator_of(video: Path) -> str:
    if video.parent.resolve() == CUTS.resolve() and video.stem.endswith("_POST"):
        return OWN
    if video.parent.parent.name.lower() == "study":
        return slug(video.parent.name)
    return slug(video.parent.name)


def fetch(url: str, creator: str | None = None) -> Path | None:
    """Download a public YouTube / Instagram / TikTok video into Study\\<creator>\\ for private study
    (yt-dlp, installed in the project .venv only). Never reposted; studies stay in research/."""
    try:
        import yt_dlp
    except ImportError:
        print(f"  skip URL {url}: yt-dlp is not installed in .venv")
        return None
    if not url.lower().startswith("http"):
        url = "https://" + url
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True,
            "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b",
            "merge_output_format": "mp4", "ffmpeg_location": str(Path(tool("ffmpeg")).parent)}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False)
            who = slug(creator or info.get("uploader") or info.get("channel") or info.get("uploader_id") or "unknown")
            folder = STUDY_DIR / who
            folder.mkdir(parents=True, exist_ok=True)
            name = slug(info.get("title") or info.get("id") or "video")[:50] + f"-{info.get('id', '')}"
            target = folder / f"{name}.mp4"
            if target.exists():
                print(f"  already downloaded: {target}")
                return target
            y.params["outtmpl"] = {"default": str(folder / f"{name}.%(ext)s")}
            y.download([url])
    except Exception as e:  # noqa: BLE001 - login walls, private posts, removed videos
        print(f"  could not download {url}: {str(e).splitlines()[0][:200]}\n"
              f"  -> save a screen recording into {STUDY_DIR}\\<creator>\\ instead")
        return None
    hits = sorted(folder.glob(f"{name}.*"), key=lambda p: p.stat().st_mtime)
    hits = [p for p in hits if p.suffix.lower() in VIDEO_EXT]
    if not hits:
        print(f"  download finished but no video file found for {url}")
        return None
    print(f"  downloaded ({who}): {hits[-1]}")
    return hits[-1]


def collect(args: list[str], creator: str | None = None) -> list[Path]:
    out: list[Path] = []
    for a in args:
        if re.match(r"^[a-z]+://", a, re.I) or a.lower().startswith("www."):
            got = fetch(a, creator)
            if got:
                out.append(got)
            continue
        p = Path(a)
        if not p.exists():
            print(f"  not found: {a}")
            continue
        files = sorted(f for f in p.rglob("*") if f.suffix.lower() in VIDEO_EXT) if p.is_dir() else [p]
        for f in files:
            r = f.resolve()
            if r == RAW.resolve() or RAW.resolve() in r.parents:
                print(f"  skip {f.name}: raw footage is not studied (it stays local; use the indexer)")
                continue
            out.append(f)
    return out


def study_paths(video: Path, creator: str) -> tuple[Path, Path]:
    base = RESEARCH / f"{creator}_{slug(video.stem)}"
    return base.with_suffix(".md"), base.with_suffix(".json")


def study_id(creator: str, video: Path) -> str:
    return "S-" + hashlib.sha1(f"{creator}/{video.name}".encode()).hexdigest()[:8]


def work_dir(video: Path) -> Path:
    st = video.stat()
    key = hashlib.sha1(f"{video.resolve()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:10]
    return cache_dir("study", f"{slug(video.stem)[:40]}_{key}")


# ---------- measuring (no model) ----------

def duration(video: Path) -> float:
    return float(probe(video)["format"]["duration"])


def detect_cuts(video: Path) -> list[float]:
    cache = work_dir(video) / "cuts.json"
    if cache.exists():
        return json.loads(cache.read_text())
    res = subprocess.run(
        [tool("ffmpeg"), "-hide_banner", "-nostdin", "-i", str(video), "-an",
         "-vf", f"scale=320:-2,select='gt(scene,{SCENE})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    cuts = sorted({round(float(m), 3) for m in re.findall(r"pts_time:\s*([0-9.]+)", res.stderr)})
    safe_output(cache).write_text(json.dumps(cuts))
    return cuts


def measured(video: Path) -> dict:
    dur = duration(video)
    cuts = [c for c in detect_cuts(video) if 0.2 < c < dur - 0.2]
    return {"duration": round(dur, 2), "cuts": cuts, "shots": len(cuts) + 1,
            "avg_shot_seconds": round(dur / (len(cuts) + 1), 2)}


def frame_times(dur: float, cuts: list[float]) -> list[tuple[float, bool]]:
    """A frame just after every cut plus every EVERY seconds; thin the periodic ones if too many."""
    at_cut = [(min(c + 0.15, dur - 0.05), True) for c in cuts]
    periodic = [(t, False) for t in [i * EVERY + 0.1 for i in range(int(dur // EVERY) + 1)]
                if t < dur - 0.05]
    room = MAX_FRAMES - len(at_cut)
    if room < len(periodic):
        if room <= 0:  # very cut-heavy: keep evenly spaced cut frames only
            step = len(at_cut) / MAX_FRAMES
            return [at_cut[int(i * step)] for i in range(MAX_FRAMES)]
        step = len(periodic) / room
        periodic = [periodic[int(i * step)] for i in range(room)]
    chosen: list[tuple[float, bool]] = []
    for t, is_cut in sorted(at_cut + periodic):
        if chosen and t - chosen[-1][0] < 0.5:
            if is_cut and not chosen[-1][1]:
                chosen[-1] = (t, True)  # prefer the cut frame
            continue
        chosen.append((t, is_cut))
    return chosen


def extract_frames(video: Path, times: list[tuple[float, bool]]) -> list[str]:
    d = work_dir(video) / "frames"
    paths = []
    for t, _ in times:
        p = safe_output(d / f"f_{t:08.2f}.jpg")
        if not p.exists():
            res = run_ffmpeg(["-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                              "-vf", f"scale={FRAME_WIDTH}:-2", "-q:v", "4", str(p)])
            if res.returncode != 0 or not p.exists():
                raise RuntimeError(f"frame at {t:.2f}s failed: {res.stderr[-200:]}")
        paths.append(str(p))
    return paths


def transcribe_video(video: Path) -> list[dict]:
    """Same faster-whisper model and settings as indexer.transcribe; results stay in the cache."""
    cache = work_dir(video) / "transcript.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    from . import transcribe
    from .config import SETTINGS
    wav = safe_output(work_dir(video) / "audio.wav")
    res = run_ffmpeg(["-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                      "-c:a", "pcm_s16le", str(wav)])
    segs: list[dict] = []
    if res.returncode == 0 and wav.exists():
        model = transcribe.get_model()
        segments, _ = model.transcribe(transcribe.load_wav(str(wav)),
                                       language=SETTINGS["transcribe"].get("language"),
                                       word_timestamps=False, vad_filter=True,
                                       condition_on_previous_text=False)
        segs = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
                for s in segments]
        wav.unlink(missing_ok=True)
    else:
        print("  no audio track (or decode failed): studying visuals only")
    safe_output(cache).write_text(json.dumps(segs, ensure_ascii=False), encoding="utf-8")
    return segs


# ---------- the model call ----------

def user_prompt(video: Path, m: dict, times, segs) -> str:
    frames = "\n".join(f"Image {i + 1}: {t:.2f}s{' (just after a cut)' if c else ''}"
                       for i, (t, c) in enumerate(times))
    said = "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segs) or "(no speech)"
    speech = sum(s["end"] - s["start"] for s in segs)
    return (f"Video length {m['duration']:.1f}s. Detected cuts ({len(m['cuts'])}): "
            f"{', '.join(f'{c:.2f}' for c in m['cuts']) or 'none'}.\n"
            f"Speech covers about {100 * speech / max(m['duration'], 0.1):.0f}% of the runtime.\n\n"
            f"Frames:\n{frames}\n\nTimed transcript:\n{said}")


def clean_adopt(items: list[dict], creator: str, segs: list[dict]) -> tuple[list[dict], list[str]]:
    """Drop any adopt item that names the creator or quotes the video (6+ words in a row)."""
    names = {w for w in re.split(r"[-_\s]+", creator.lower()) if len(w) > 2}
    words = re.findall(r"[a-z0-9']+", " ".join(s["text"] for s in segs).lower())
    grams = {" ".join(words[i:i + 6]) for i in range(len(words) - 5)}
    keep, dropped = [], []
    for it in items:
        text = f"{it['technique']} {it['how_to_apply']}"
        toks = re.findall(r"[a-z0-9']+", text.lower())
        reason = None
        if names & set(toks):
            reason = "names the creator"
        elif any(" ".join(toks[i:i + 6]) in grams for i in range(len(toks) - 5)):
            reason = "quotes the video"
        elif re.search(r"[\"“”]", text):
            reason = "contains a quotation"
        (dropped.append(f"{reason}: {it['technique']}") if reason else keep.append(it))
    return keep, dropped


def shot_mix(shots: list[dict], dur: float) -> dict:
    mix: dict[str, float] = {}
    for s in shots:
        mix[s["kind"]] = mix.get(s["kind"], 0) + max(0.0, s["end"] - s["start"])
    total = sum(mix.values()) or dur or 1
    return {k: round(100 * v / total) for k, v in sorted(mix.items(), key=lambda kv: -kv[1])}


# ---------- writing ----------

def fmt_t(t: float) -> str:
    return f"{t:5.1f}s"


def write_markdown(path: Path, video: Path, creator: str, sid: str, m: dict, out: dict,
                   segs: list[dict], provider: str, dropped: list[str]) -> None:
    mix = shot_mix(out["shots"], m["duration"])
    model_avg = m["duration"] / max(len(out["shots"]), 1)
    L = [f"# Study {sid}: {creator} / {video.name}", "",
         f"PRIVATE (research/ is git-ignored). Studied {date.today()} with `{provider}`. "
         f"Source file: `{video}`", "",
         f"**Summary:** {out['summary']}", "",
         "| | |", "|---|---|",
         f"| Format | {out['format']} ({out['format_note']}) |",
         f"| Length | {m['duration']:.1f}s |",
         f"| Hook length | {out['hook_seconds']:.1f}s |",
         f"| Lock-in type | {out['lock_in_type']} |",
         f"| Cuts detected (ffmpeg scene>{SCENE}) | {len(m['cuts'])} |",
         f"| Avg shot length | {m['avg_shot_seconds']:.2f}s measured; {model_avg:.2f}s by model shot list |",
         f"| Shot mix (time) | {', '.join(f'{k} {v}%' for k, v in mix.items())} |", "",
         "## Script roles", "", "| Start | End | Role | What happens |", "|---|---|---|---|"]
    L += [f"| {fmt_t(r['start'])} | {fmt_t(r['end'])} | {r['role']} | {r['what_happens']} |"
          for r in out["roles"]]
    L += ["", "## Shot list", "", "| Start | End | Kind | Note |", "|---|---|---|---|"]
    L += [f"| {fmt_t(s['start'])} | {fmt_t(s['end'])} | {s['kind']} | {s['note']} |"
          for s in out["shots"]]
    L += ["", "## Graphics", "", out["graphic_style"], "", "## Captions", "", out["caption_style"],
          "", "## Sound / music", ""]
    L += [f"- {s['note']}{' *(inferred)*' if s['inferred'] else ''}" for s in out["sound"]]
    L += ["", "## Adopt (generic, also in knowledge/study_candidates.md)"
          if creator != OWN else "## Adopt (own video: kept here, not added to candidates)", ""]
    L += [f"- **{a['category']}**: {a['technique']} - {a['how_to_apply']}" for a in out["adopt"]]
    if dropped:
        L += ["", "Dropped from candidates by the no-names/no-quotes check:", ""]
        L += [f"- {d}" for d in dropped]
    L += ["", "## Timed transcript", ""]
    L += [f"- [{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segs] or ["(no speech)"]
    safe_output(path).write_text("\n".join(L) + "\n", encoding="utf-8")


CAND_HEADER = """# Study candidates (from outside videos)

Techniques pulled from other creators' videos by `python -m indexer.study`. Written generically:
no names, no quotes. Every line is a **candidate (not approved)**. The creative director's own feedback outranks
anything here; a human promotes a candidate into storytelling.md / editing.md or the style guide.
Who taught what is kept privately in research/ (git-ignored), keyed by the study id.
"""


def append_candidates(items: list[dict], sid: str, path: Path = CANDIDATES) -> int:
    if not items:
        return 0
    text = path.read_text(encoding="utf-8") if path.exists() else CAND_HEADER
    if f"study {sid}" in text:
        return 0  # already added (re-study with --force keeps the first set)
    text = text.rstrip("\n") + f"\n\n## {date.today()} - study {sid}\n\n"
    text += "\n".join(f"- [{a['category']}] {a['technique']} - {a['how_to_apply']} "
                      f"*candidate (not approved)*" for a in items) + "\n"
    safe_output(path).write_text(text, encoding="utf-8")
    return len(items)


# ---------- commands ----------

def study_one(video: Path, creator: str | None, dry_run: bool, force: bool) -> int:
    """Returns the number of model calls made (0 or 1)."""
    creator = slug(creator) if creator else creator_of(video)
    md, js = study_paths(video, creator)
    sid = study_id(creator, video)
    if js.exists() and not force:
        print(f"  {video.name}: already studied ({md.relative_to(REPO)}); --force to redo")
        return 0
    print(f"  {video.name} ({creator}, {sid})")
    m = measured(video)
    print(f"    {m['duration']:.1f}s, {len(m['cuts'])} cuts, avg shot {m['avg_shot_seconds']}s")
    segs = transcribe_video(video)
    print(f"    transcript: {len(segs)} segments")
    times = frame_times(m["duration"], m["cuts"])
    images = extract_frames(video, times)
    print(f"    frames: {len(images)} ({sum(c for _, c in times)} at cuts)")
    prompt = user_prompt(video, m, times, segs)
    name = provider_for("study", private=False)  # outside / already-posted video: public
    if dry_run:
        prev = safe_output(work_dir(video) / "request_preview.json")
        prev.write_text(json.dumps({"provider": name, "images": images, "system": SYSTEM,
                                    "prompt": prompt, "schema": SCHEMA}, indent=2), encoding="utf-8")
        print(f"    dry run: request written to {prev} (nothing sent)")
        return 0
    out = describe_frames(name, "study", images, prompt, SYSTEM, SCHEMA)
    keep, dropped = clean_adopt(out["adopt"], creator, segs)
    write_markdown(md, video, creator, sid, m, out, segs, name, dropped)
    record = {"id": sid, "creator": creator, "video": video.name, "path": str(video),
              "studied": str(date.today()), "provider": name, "measured": m, "study": out}
    safe_output(js).write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    added = append_candidates(keep, sid) if creator != OWN else 0
    print(f"    wrote {md.relative_to(REPO)}; {added} candidates added"
          f"{f', {len(dropped)} dropped by name/quote check' if dropped else ''}")
    return 1


def compare(args: list[str], baseline: bool) -> None:
    videos, studies = [], []
    for a in args:
        p = Path(a)
        if p.suffix.lower() == ".json" and p.exists():
            studies.append(json.loads(p.read_text(encoding="utf-8")))
        elif p.is_dir() and p.resolve() == RESEARCH.resolve():
            studies += [json.loads(f.read_text(encoding="utf-8")) for f in sorted(p.glob("*.json"))]
        else:
            videos += collect([a])
    if baseline:
        videos += sorted(CUTS.glob("*_POST.mp4"))
    seen = {s["path"] for s in studies}
    rows = [s for s in studies]
    missing = []
    for v in videos:
        if str(v) in seen:
            continue
        seen.add(str(v))
        creator = creator_of(v)
        _, js = study_paths(v, creator)
        if js.exists():
            rows.append(json.loads(js.read_text(encoding="utf-8")))
        else:  # measured columns only; no model call
            rows.append({"creator": creator, "video": v.name, "measured": measured(v), "study": None})
            missing.append(v)
    head = ("| Creator | Video | Length | Hook | Lock-in | Format | Shot mix (time) | Avg shot | Cuts |\n"
            "|---|---|---|---|---|---|---|---|---|")
    lines = [head]
    for r in sorted(rows, key=lambda r: (r["creator"] == OWN, r["creator"], r["video"])):
        m, s = r["measured"], r["study"]
        if s:
            mix = ", ".join(f"{k.replace('_', ' ')} {v}%" for k, v in shot_mix(s["shots"], m["duration"]).items())
            hook, lock, fmt = f"{s['hook_seconds']:.1f}s", s["lock_in_type"], s["format"]
        else:
            mix = hook = lock = fmt = "(not studied)"
        name = r["video"].replace("_POST.mp4", "").replace("|", "/")
        lines.append(f"| {r['creator']} | {name} | {m['duration']:.0f}s | {hook} | {lock} | {fmt} | "
                     f"{mix} | {m['avg_shot_seconds']:.2f}s | {len(m['cuts'])} |")
    table = "\n".join(lines)
    print(table)
    out = safe_output(RESEARCH / "_compare.md")
    out.write_text(f"# Compare ({date.today()})\n\nPRIVATE. Avg shot = measured from ffmpeg scene cuts "
                   f"(scene>{SCENE}); other columns from each study.\n\n{table}\n", encoding="utf-8")
    print(f"\n  written to {out.relative_to(REPO)}")
    if missing:
        print(f"  {len(missing)} not studied yet (one model call each): "
              f"python -m indexer.study " + " ".join(f'"{v}"' for v in missing[:3])
              + (" ..." if len(missing) > 3 else ""))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m indexer.study", description=__doc__.split("\n")[0])
    ap.add_argument("inputs", nargs="*", help=f"videos or folders (default: {STUDY_DIR})")
    ap.add_argument("--creator", help="creator label (default: the folder under Study)")
    ap.add_argument("--compare", action="store_true", help="side-by-side table, no model calls")
    ap.add_argument("--no-baseline", action="store_true", help="--compare without Cuts\\*_POST.mp4")
    ap.add_argument("--dry-run", action="store_true", help="write the request, send nothing")
    ap.add_argument("--force", action="store_true", help="study again even if done")
    a = ap.parse_args(argv)
    if a.compare:
        compare(a.inputs or ([str(STUDY_DIR)] if STUDY_DIR.exists() else []), not a.no_baseline)
        return
    inputs = a.inputs or [str(STUDY_DIR)]
    videos = collect(inputs, a.creator)
    if not videos:
        print(f"  nothing to study. Drop videos into {STUDY_DIR}\\<creator>\\ or pass file paths.")
        return
    calls = 0
    for v in videos:
        try:
            calls += study_one(v, a.creator, a.dry_run, a.force)
        except ProviderUnavailable as e:
            print(f"  model not available: {e}")
            break
        except Exception as e:
            print(f"  study failed for {v.name}: {e}")
    print(f"  model calls: {calls}")


if __name__ == "__main__":
    main(sys.argv[1:])
