"""Quality gate for a finished cut. Runs automatically after `indexer.plan` renders.

Technical checks: length vs plan, loudness (-16..-12 LUFS) and true peak, black frames, frozen picture,
silent opening, no cut inside a spoken word, no repeated words between scenes.
Taste checks (the creative director's notes, made automatic; see docs/style/stacked-explainer.md):
graphic waiting before its first move, title up long before its words are said, the same graphic used
twice, a scene ending mid-thought, layout switches that strobe. Writes projects/<slug>/qc.txt.

    .venv\Scripts\python -m indexer.qc <slug>     # taste checks only, straight from plan.json (no render needed)
    .venv\Scripts\python -m indexer.qc <slug> --frames [--all-events] [--video x.mp4] [--plan y.json] [--dry-run]
        # also LOOKS at the render: frames just before/after every cut and graphic entry go to the vision
        # model (config/providers.yaml -> vision), which reports faces covered, clipped/overlapping text,
        # flashes and graphics that show an idea before it is said. Refuses cloud models for local_only
        # footage. Findings -> projects/<slug>/qc_frames.txt
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import db
from .config import cache_dir


def _ff_stderr(args: list[str]) -> str:
    return subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-nostdin", *args],
                          capture_output=True, text=True).stderr


def check(video: Path, plan_path: Path) -> bool:
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    results: list[tuple[str, bool, str]] = []

    dur = float(subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout)
    want = plan["total_frames"] / plan["fps"]
    results.append(("length", abs(dur - want) < 0.3, f"{dur:.2f}s (plan {want:.2f}s)"))

    lo = _ff_stderr(["-i", str(video), "-af", "ebur128=peak=true", "-f", "null", "-"])
    i_m = re.findall(r"I:\s+(-?[\d.]+) LUFS", lo)
    p_m = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", lo)
    lufs = float(i_m[-1]) if i_m else 0.0
    peak = float(p_m[-1]) if p_m else 0.0
    results.append(("loudness", -16 <= lufs <= -12, f"{lufs} LUFS"))
    results.append(("true peak", peak <= -0.5, f"{peak} dBFS"))

    vd = _ff_stderr(["-i", str(video), "-vf", "blackdetect=d=0.15:pix_th=0.06,freezedetect=n=0.002:d=2.5",
                     "-an", "-f", "null", "-"])
    blacks = re.findall(r"black_start:([\d.]+)", vd)
    freezes = re.findall(r"freeze_start: ([\d.]+)", vd)
    results.append(("black frames", not blacks, ", ".join(blacks) or "none"))
    results.append(("frozen picture", not freezes, ", ".join(freezes) or "none"))

    op = _ff_stderr(["-t", "0.6", "-i", str(video), "-af", "volumedetect", "-f", "null", "-"])
    mv = re.findall(r"mean_volume: (-?[\d.]+) dB", op)
    results.append(("opening not silent", bool(mv) and float(mv[-1]) > -45, f"{mv[-1] if mv else '?'} dB"))

    con = db.connect()
    bad = []
    for sc in plan["scenes"]:
        src = sc.get("source")
        if not src:
            continue
        fid = con.execute("SELECT id FROM files WHERE filename=?", (src["file"],)).fetchone()[0]
        for t in (src["in"], src["out"]):
            if con.execute("SELECT 1 FROM words WHERE file_id=? AND start<? AND end>?", (fid, t, t)).fetchone():
                bad.append(f"scene {sc['id']} @ {t:.2f}s")
    results.append(("no cut inside a word", not bad, ", ".join(bad) or "all cuts in gaps"))

    # no repeated audio: scenes from the same take must not overlap (a cold open repeats on purpose)
    over, srcs = [], [(sc["id"], sc["source"]) for sc in plan["scenes"] if sc.get("source") and not sc.get("cold_open")]
    for i, (ida, a) in enumerate(srcs):
        for idb, b in srcs[i + 1:]:
            if a["file"] == b["file"] and a["in"] < b["out"] and b["in"] < a["out"]:
                over.append(f"scenes {ida}+{idb}")
    results.append(("no repeated words between scenes", not over, ", ".join(over) or "none"))
    for name_, ok_, detail in cold_open_checks(plan):
        results.append((name_, ok_, detail))

    results += taste(plan, con)
    lines = [f"{'PASS' if ok else 'WARN'}  {name}: {detail}" for name, ok, detail in results]
    report = "\n".join(lines)
    print("  quality check:\n    " + report.replace("\n", "\n    "))
    (Path(plan_path).parent / "qc.txt").write_text(report + "\n", encoding="utf-8")
    return all(ok for _, ok, _ in results)


# ------------------------------------------------------------------ taste checks (plan only)

STOP = {"the", "and", "you", "your", "that", "this", "with", "from", "into", "every", "more", "than",
        "have", "just", "like", "what", "it's", "they", "them", "about", "before", "after", "only"}
CARRY_ON = {"and", "but", "because", "cause", "'cause", "or", "then", "which", "plus"}  # next word continues the thought
DANGLING = {"and", "but", "so", "because", "or", "if", "then", "the", "a", "to", "of", "whereby", "we",
            "i", "is", "that", "which", "when", "like"}


def cold_open_checks(plan: dict) -> list[tuple[str, bool, str]]:
    """Toolbox 'Cold open': first scene only, 4-14 s, and its words really replay later, in context."""
    out = []
    for k, sc in enumerate(plan["scenes"]):
        if not sc.get("cold_open"):
            continue
        a = sc["source"]
        later = [s for s in plan["scenes"][k + 1:] if s.get("source") and not s.get("cold_open")
                 and s["source"]["file"] == a["file"]
                 and s["source"]["in"] <= a["in"] + 0.4 and a["out"] - 0.4 <= s["source"]["out"]]
        probs = []
        if k != 0:
            probs.append(f"it is scene {k + 1}, should be the first")
        if not 4.0 <= sc["dur"] <= 14.5:
            probs.append(f"{sc['dur']:.1f}s, keep it 4-14 s")
        if not later:
            probs.append("its line never replays later in context")
        if not any(abs(sc["from"] + sc["dur"] - f) < 0.05 for f in plan.get("flashes", [])):
            probs.append("no flash after it")
        out.append((f"cold open (scene {sc['id']})", not probs,
                    "; ".join(probs) or f"{sc['dur']:.1f}s, replays in scene {later[0]['id']}"))
    return out


def _n(w: str) -> str:
    return w.lower().replace("−", "-").strip(".,?!;:'\"")


def _first_move(p: dict) -> float | None:
    ts = []
    for k, v in p.items():
        if (k == "at" or k.endswith("_at")) and isinstance(v, (int, float)):
            ts.append(float(v))
        elif k.endswith("_times") and isinstance(v, list):
            ts += [float(x) for x in v if isinstance(x, (int, float))]
    ts += [float(c["at"]) for c in p.get("clips", []) if isinstance(c, dict) and isinstance(c.get("at"), (int, float))]
    return min(ts) if ts else None


def taste(plan: dict, con=None) -> list[tuple[str, bool, str]]:
    con = con or db.connect()
    scenes = plan["scenes"]
    early, title, mid, strobe = [], [], [], []
    for i, sc in enumerate(scenes):
        beats = sc.get("beats") or []
        vis = sc.get("visual")
        # 1. graphics land on the word and never sit idle: check every stretch the graphic is on screen
        if vis and sc.get("layout") == "stacked":
            from .plan import IDLE, template_events
            ev = template_events(vis["params"])
            segs = []
            if beats:
                for j, b in enumerate(beats):
                    if b["mode"] == "visual":
                        segs.append((b["t"], beats[j + 1]["t"] if j + 1 < len(beats) else sc["dur"]))
            else:
                segs = [(0.0, sc["dur"])]
            for a, b in segs:
                inside = [e for e in ev if a - 0.2 <= e < b]
                if not inside:
                    continue
                if inside[0] - a > 1.0:
                    early.append(f"scene {sc['id']} {vis['template']} waits {inside[0] - a:.1f}s at {a:.1f}s")
                if not vis["params"].get("hold"):
                    for x, y in zip(inside, inside[1:] + [b]):
                        if y - x > IDLE + 1.3:
                            early.append(f"scene {sc['id']} {vis['template']} idle {y - x:.1f}s at {x:.1f}s")
        # 2. titles arrive with their idea, not seconds before it is said
        words = sc.get("words") or []
        keys = {_n(w)[:4] for w in sc.get("title", {}).get("text", "").split() if len(_n(w)) >= 4 and _n(w) not in STOP}
        said = next((w["t0"] for w in words if _n(w["w"])[:4] in keys), None)
        t_on = sc.get("title_at", 0.0)
        with_graphic = vis and sc.get("layout") == "stacked" and abs(
            t_on - (next((b["t"] for b in beats if b["mode"] == "visual"), 0.0) if beats else 0.0)) < 0.3
        if sc.get("title", {}).get("text") and said is not None and said - t_on > 1.5 and not with_graphic:
            title.append(f"scene {sc['id']} title {said - t_on:.1f}s early")
        # 3. full screen <-> graphic switches must not strobe
        for a, b in zip(beats, beats[1:]):
            if b["t"] - a["t"] < 1.2:
                strobe.append(f"scene {sc['id']} @ {b['t']:.1f}s")
        # 4. complete thoughts: a scene may end on 'and/because/so...' only if the next scene carries on
        src = sc.get("source")
        if src and words:
            nxt = scenes[i + 1].get("source") if i + 1 < len(scenes) else None
            carries_on = nxt and nxt["file"] == src["file"] and 0 <= nxt["in"] - src["out"] < 0.6
            if not carries_on:
                last = _n(words[-1]["w"])
                fid = con.execute("SELECT id FROM files WHERE filename=?", (src["file"],)).fetchone()[0]
                nw = con.execute("SELECT start, word FROM words WHERE file_id=? AND start>=? ORDER BY start LIMIT 1",
                                 (fid, src["out"])).fetchone()
                tail = " ".join(_n(w["w"]) for w in words[-3:])
                natural = tail.endswith(("like that", "stuff like that", "or something", "you know", "right"))
                if last in DANGLING and not natural:
                    mid.append(f"scene {sc['id']} ends on '{last}'")
                elif nw and nw[0] - src["out"] < 0.3 and _n(nw[1]) in CARRY_ON:
                    mid.append(f"scene {sc['id']} cut before '{_n(nw[1])} ...' (the thought may go on)")
    from .privacy import BLOCK, flags, text_hits
    priv, calls = [], []
    for sc in scenes:
        text = " ".join(w["w"] for w in sc.get("words") or []) + " " + sc.get("title", {}).get("text", "") + " " + \
            (sc.get("title_swap") or {}).get("text", "") + " " + json.dumps((sc.get("visual") or {}).get("params", {}))
        hits = text_hits(text)
        if hits:
            priv.append(f"scene {sc['id']} says/shows {hits}")
        srcs = [sc["source"]] if sc.get("source") else []
        srcs += [{"file": c["file"], "in": c["in"], "out": c["in"] + c.get("dur", 4)}
                 for c in ((sc.get("visual") or {}).get("params", {}).get("clips") or []) if isinstance(c, dict) and c.get("file")]
        for src in srcs:
            fl = flags(con, src["file"], src["in"], src["out"])
            if fl & BLOCK:
                priv.append(f"scene {sc['id']} uses footage flagged {sorted(fl & BLOCK)}")
            if "phone_call" in fl:
                calls.append(f"scene {sc['id']}")
    used: dict[str, list] = {}
    for sc in scenes:
        if sc.get("visual") and sc["visual"]["template"] != "EndCard" and not sc["visual"]["params"].get("continues"):
            used.setdefault(sc["visual"]["template"], []).append(sc["id"])
    dup = [f"{t} in scenes {ids}" for t, ids in used.items() if len(ids) > 1]
    return [
        ("taste: graphics land on the word, never sit idle", not early, "; ".join(early) or "no graphic waits or sits idle"),
        ("taste: titles arrive with their idea", not title, "; ".join(title) or "ok"),
        ("taste: no repeated visual", not dup, "; ".join(dup) or "each graphic used once"),
        ("taste: complete thoughts", not mid, "; ".join(mid) or "every scene ends on a finished thought"),
        ("taste: no strobing layout switches", not strobe, "; ".join(strobe) or "ok"),
        ("privacy: no address / phone number / family", not priv, "; ".join(priv) or "none found"),
        ("privacy: phone calls approved", not calls, ("needs the creative director's OK: " + ", ".join(calls)) if calls else "no phone calls used"),
    ]


# ------------------------------------------------------------------ frame checks (looks at the render)

BEFORE, AFTER = 0.15, 0.7  # seconds either side of a moment: just before it, and once the entry has landed
PER_CALL = 4               # moments per model call (2 frames each)
FRAME_W = 540
ISSUES = ["face_covered", "text_clipped", "text_overlap", "flash", "graphic_before_word", "other"]

FRAME_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "time": {"type": "number"},
                "issue": {"type": "string", "enum": ISSUES},
                "severity": {"type": "string", "enum": ["warn", "fail"]},
                "description": {"type": "string"},
            },
            "required": ["time", "issue", "severity", "description"], "additionalProperties": False}},
    },
    "required": ["findings"],
    "additionalProperties": False,
}

FRAME_RULES = """You are the finishing editor checking a rendered vertical short (1080x1920, shown here smaller)
for visible mistakes. You get pairs of frames: one just BEFORE a moment (a cut, a layout switch, or a graphic's
first move) and one just AFTER it, plus the words spoken around that moment with their times.
Report only real, visible problems a viewer would notice:
- face_covered: a graphic or title hides the speaker's eyes or mouth. (Word captions over talking footage
  are by design; flag them only if they hide the eyes or mouth.)
- text_clipped: any text (title, caption, label, callout) runs off the frame edge or is cut off.
- text_overlap: two pieces of text overlap each other and become hard to read. (WordBurst piles many words
  on top of each other on purpose, to show "too much"; overlap inside a WordBurst is by design.)
- flash: a blank, white/black or wrong frame, or a jump that looks like a glitch. (A planned cut between a
  dark layout and a light end card is by design, and so is the warm bright flash at a moment marked
  "cold open -> story".)
- graphic_before_word: an item that is NEW in the AFTER frame (not already in the BEFORE frame) shows a
  specific thing (a label, number, object) that the speaker only names LATER in the listed words, at least
  1 s after the AFTER frame: the same thing (its own words or a close synonym), not a broader category it is
  an example of. Give the word and its time. Not a problem: items carried over from earlier,
  items being said right now or said before, ideas never said in the listed words, titles, and a plain
  diagram that sets the scene. When a graphic RETURNS (the moment says so), everything already shown on it
  earlier counts as carried over, even though the BEFORE frame shows the speaker.
  severity "fail" if the word comes 2 s or more after the AFTER frame.
- other: anything else clearly broken.
Use the moment's time (seconds in the video) as `time`. severity "fail" = must fix before posting,
"warn" = worth a look. If a pair looks fine, report nothing for it: never add a finding that you then
describe as fine or not an issue. Do not comment on taste or style.
Never repeat an address, phone number or family detail you might see; describe it as "private detail".
"""


def frame_moments(plan: dict, all_events: bool = False) -> list[dict]:
    """Times worth looking at: every cut (scene start, full <-> graphic switch) and each graphic's first move
    in every stretch it is on screen (every move with all_events). Seconds in the video."""
    from .plan import template_events
    pts: list[dict] = []
    for sc in plan["scenes"]:
        t0, dur = float(sc["from"]), float(sc["dur"])
        if t0 > 0:
            flash = any(abs(t0 - f) < 0.05 for f in plan.get("flashes", []))
            pts.append({"t": t0, "scene": sc["id"], "what": "cold open -> story (planned flash)" if flash
                        else "cut to next scene"})
        beats = sc.get("beats") or []
        vis = sc.get("visual")
        shown = bool(vis and vis["params"].get("continues"))  # graphic already seen (earlier stretch / scene)
        for b in beats[1:]:
            what = "switch back to speaker"
            if b["mode"] == "visual":
                what = "graphic RETURNS (shown earlier)" if shown else "switch to graphic"
                shown = True
            pts.append({"t": t0 + b["t"], "scene": sc["id"], "what": what})
        if not vis:
            continue
        ev = template_events(vis["params"])
        segs = ([(b["t"], beats[j + 1]["t"] if j + 1 < len(beats) else dur)
                 for j, b in enumerate(beats) if b["mode"] == "visual"] if beats else [(0.0, dur)])
        for a, b in segs:
            inside = [e for e in ev if a - 0.2 <= e < b]
            for e in (inside if all_events else inside[:1]):
                pts.append({"t": t0 + e, "scene": sc["id"], "what": f"{vis['template']} move"})
    pts.sort(key=lambda p: p["t"])
    merged: list[dict] = []
    for p in pts:  # moments closer than the after-frame share one pair of frames
        if merged and p["t"] - merged[-1]["t"] < AFTER - 0.1:
            merged[-1]["what"] += " + " + p["what"]
        else:
            merged.append(dict(p))
    return merged


def _said_near(plan: dict, t: float, lo: float = 1.5, hi: float = 4.0) -> str:
    out = []
    for sc in plan["scenes"]:
        for w in sc.get("words") or []:
            wt = float(sc["from"]) + w["t0"]
            if t - lo <= wt <= t + hi:
                out.append(f"{wt:.1f}:{w['w']}")
    return " ".join(out) or "(nothing said)"


def _plan_sessions_ok(plan: dict, con) -> list[str]:
    """Source files whose shoot session is not cloud_ok (frames from them may not go to a cloud model)."""
    files = {sc["source"]["file"] for sc in plan["scenes"] if sc.get("source")}
    files |= {c["file"] for sc in plan["scenes"] for c in ((sc.get("visual") or {}).get("params", {}).get("clips") or [])
              if isinstance(c, dict) and c.get("file")}
    bad = []
    for f in sorted(files):
        row = con.execute("SELECT s.privacy FROM files fl LEFT JOIN sessions s ON s.id=fl.session_id "
                          "WHERE fl.filename=?", (f,)).fetchone()
        if not row or row[0] != "cloud_ok":
            bad.append(f)
    return bad


def frames(video: Path, plan_path: Path, provider: str | None = None, all_events: bool = False,
           out_dir: Path | None = None, dry_run: bool = False) -> tuple[list[tuple[str, str, str]], int]:
    """Look at rendered frames around every cut and graphic entry.
    Returns ([(PASS|WARN|FAIL, check name, detail)], model calls made)."""
    from .providers import PROVIDERS, describe_frames, is_cloud, provider_for
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    con = db.connect()
    bad = _plan_sessions_ok(plan, con)
    name = provider or provider_for("vision", private=bool(bad))
    if is_cloud(name) and bad:
        raise SystemExit(f"refusing: {len(bad)} source file(s) in this plan are local_only; "
                         "a cloud model may not see their frames")
    total = plan["total_frames"] / plan["fps"]
    pts = frame_moments(plan, all_events)
    out_dir = out_dir or cache_dir("qc_frames", plan["slug"])
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("t*.jpg"):  # frames from an earlier check of a different cut
        old.unlink()
    for p in pts:
        p["imgs"] = []
        for tag, t in (("before", p["t"] - BEFORE), ("after", p["t"] + AFTER)):
            t = min(max(t, 0.0), total - 0.05)
            img = out_dir / f"t{p['t']:07.2f}_{tag}.jpg"
            r = subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                                "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                                "-vf", f"scale={FRAME_W}:-2", "-q:v", "3", str(img)], capture_output=True, text=True)
            if r.returncode != 0 or not img.exists():
                raise RuntimeError(f"frame grab failed at {t:.2f}s: {r.stderr[-300:]}")
            p["imgs"].append((tag, t, str(img)))
    findings, calls = [], 0
    for i in range(0, len(pts), PER_CALL):
        batch = pts[i:i + PER_CALL]
        images, lines = [], []
        for p in batch:
            for tag, t, img in p["imgs"]:
                lines.append(f"image {len(images) + 1}: {tag} the moment at {p['t']:.2f}s (frame at {t:.2f}s)")
                images.append(img)
            lines.append(f"  moment {p['t']:.2f}s, scene {p['scene']}: {p['what']}. "
                         f"Said around it (time:word): {_said_near(plan, p['t'])}")
        prompt = "\n".join(lines)
        if dry_run:
            print(prompt + "\n")
            continue
        out = describe_frames(name, "vision", images, prompt, FRAME_RULES, FRAME_SCHEMA)
        calls += 1
        findings += out["findings"]
    findings.sort(key=lambda f: f["time"])
    results = [(f["severity"].upper(), f"frames: {f['issue']} @ {f['time']:.1f}s", f["description"]) for f in findings]
    if not dry_run and not findings:
        results.append(("PASS", "frames: rendered frames look clean", f"{len(pts)} moments checked"))
    return results, calls


if __name__ == "__main__":
    import argparse
    import sys
    from .config import CUTS, REPO
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="taste checks from plan.json; --frames also looks at the render")
    ap.add_argument("slugs", nargs="+")
    ap.add_argument("--frames", action="store_true", help="vision check of frames around cuts and graphic entries")
    ap.add_argument("--all-events", action="store_true", help="with --frames: every graphic move, not just the first")
    ap.add_argument("--video", help="video to check (default: Cuts/<slug>_preview.mp4)")
    ap.add_argument("--plan", help="plan.json to use (default: projects/<slug>/plan.json)")
    ap.add_argument("--provider")
    ap.add_argument("--dry-run", action="store_true", help="grab frames and show the prompts; send nothing")
    a = ap.parse_args()
    for slug in a.slugs:
        plan_path = Path(a.plan) if a.plan else REPO / "projects" / slug / "plan.json"
        pl = json.loads(plan_path.read_text(encoding="utf-8"))
        print(f"=== {slug}")
        lines = [f"{'PASS' if ok else 'WARN'}  {name}: {detail}" for name, ok, detail in taste(pl)]
        if a.frames:
            video = Path(a.video) if a.video else CUTS / f"{slug}_preview.mp4"
            res, n = frames(video, plan_path, a.provider, a.all_events, dry_run=a.dry_run)
            frame_lines = [f"{st}  {name}: {detail}" for st, name, detail in res]
            lines += frame_lines
            print(f"  ({n} vision call(s); frames in {cache_dir('qc_frames', pl['slug'])})")
            if not a.plan and not a.dry_run:
                (plan_path.parent / "qc_frames.txt").write_text("\n".join(frame_lines) + "\n", encoding="utf-8")
        for ln in lines:
            print("  " + ln)
