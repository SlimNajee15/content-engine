"""Board -> render plan -> finished video.

    .venv\\Scripts\\python -m indexer.plan <slug> [--brand demo-blue] [--no-render]

1. Read the filled planning board (<Content Engine folder>\\Boards\\<slug>.xlsx).
2. Group kept rows into scenes; snap every cut to the quietest point nearby (never inside a word).
3. Prepare speaker clips from the 4K originals (window = 16:9, aroll = 9:16) into motion/public.
4. Write the plan (scenes, captions, titles, visuals, sound cues) as JSON.
5. Render with Remotion (composition "Edit"), level the audio, run the quality check.
Nothing here is specific to one person or business: brand comes from brands/<slug>/brand.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from . import db
from .board import BOARDS, parse_json, read_board
from .config import CACHE, CUTS, DEFAULT_BRAND, NODE_DIR, RAW, REPO, SETTINGS, safe_output

FPS = 30
MOTION = REPO / "motion"
FIXES = {"cam": "can", "lessens": "lessons", "2d": "2D", "3d": "3D", "i": "I", "i'm": "I'm", "i've": "I've",
         "i'll": "I'll", "i'd": "I'd"}


def ff(args: list[str]) -> None:
    r = subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


# ------------------------------------------------------------------ quiet-cut snapping

def _rms_track(wav_path: str) -> tuple[np.ndarray, float]:
    with wave.open(wav_path, "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    hop = sr // 100  # 10 ms
    n = len(x) // hop
    frames = x[: n * hop].reshape(n, hop)
    return np.sqrt((frames ** 2).mean(axis=1) + 1e-12), 0.01


def snap(t: float, lo: float, hi: float, rms: np.ndarray, step: float, words: list[tuple[float, float]],
         fallback: float, margin: float = 0.0) -> float:
    """Quietest 10 ms point in [lo, hi] that is not inside a word. In fast speech the transcript has no
    gaps between words; then the cut goes exactly on the word boundary (`fallback`), never past it."""
    best, best_v = fallback, None
    for k in range(int(lo / step), int(hi / step) + 1):
        c = k * step
        if c < 0 or k >= len(rms):
            continue
        if any(s - margin < c < e + margin for s, e in words):
            continue
        v = rms[k] + 0.0005 * abs(c - t)  # prefer close to the planned point when equally quiet
        if best_v is None or v < best_v:
            best, best_v = c, v
    return round(best, 3)


# ------------------------------------------------------------------ clips

def framing(text: str) -> dict:
    out = {}
    for k, v in re.findall(r"(\w+)\s*=\s*([\d.]+)", str(text or "")):
        out[k] = float(v)
    return out


KIND_OF_LAYOUT = {"stacked": "window", "twoshot": "square", "aroll": "aroll", "cover": "aroll"}


def prep_clip(src: Path, a: float, b: float, kind: str, fr: dict, out: Path) -> None:
    """kind 'window' -> 1280x720 (16:9), 'square' -> 1080x1080 (1:1), 'aroll' -> 1080x1920 (9:16)."""
    zoom, x, y = fr.get("zoom", 1.0), fr.get("x", 0.5), fr.get("y", 0.5)
    aspect, size = {"window": ("16/9", "1280:720"), "square": ("1", "1080:1080"), "aroll": ("9/16", "1080:1920")}[kind]
    w, h = f"ih*{aspect}/{zoom}", f"ih/{zoom}"
    vf = (f"crop=w='min(iw,{w})':h={h}:x='max(0,min(iw-min(iw,{w}),iw*{x}-min(iw,{w})/2))':y='(ih-{h})*{y}',"
          f"scale={size},setsar=1,fps=30000/1001,format=yuv420p")
    d = b - a
    af = f"afade=t=in:d=0.012,afade=t=out:st={max(0, d - 0.012):.3f}:d=0.012"  # no clicks at cut points
    base = ["-ss", f"{a:.3f}", "-t", f"{d:.3f}", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", vf, "-af", af, "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    try:
        ff(["-hwaccel", "cuda", *base, "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18", str(out)])
    except RuntimeError:
        ff([*base, "-c:v", "libx264", "-preset", "fast", "-crf", "18", str(out)])


CLIP_CACHE = CACHE / "clips"
CLIP_VERSION = 1  # bump when prep_clip's output changes, so old cached clips are not reused


def prep_segments(src: Path, segs: list[list[float]], kind: str, fr: dict, out: Path) -> None:
    """Cached: the same source ranges + crop are cut from 4K only once; later rounds reuse the file."""
    key = json.dumps({"src": src.name, "segs": segs, "kind": kind, "fr": fr, "v": CLIP_VERSION}, sort_keys=True)
    cached = CLIP_CACHE / f"{hashlib.sha1(key.encode()).hexdigest()[:20]}.mp4"
    if not cached.exists():
        CLIP_CACHE.mkdir(parents=True, exist_ok=True)
        tmp = cached.with_name(cached.stem + "_tmp.mp4")
        _prep_segments(src, segs, kind, fr, tmp)
        tmp.replace(cached)
    out.unlink(missing_ok=True)
    try:
        os.link(cached, out)  # same drive: instant, no extra space
    except OSError:
        shutil.copy2(cached, out)


def _prep_segments(src: Path, segs: list[list[float]], kind: str, fr: dict, out: Path) -> None:
    """One clip from several source ranges (pauses removed), joined back to back."""
    if len(segs) == 1:
        prep_clip(src, segs[0][0], segs[0][1], kind, fr, out)
        return
    parts = []
    for i, (a, b) in enumerate(segs):
        part = out.with_name(f"{out.stem}_part{i}.mp4")
        prep_clip(src, a, b, kind, fr, part)
        parts.append(part)
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    ff(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    for p in parts:
        p.unlink()
    lst.unlink()


# ------------------------------------------------------------------ word triggers

LEAD = 0.15  # graphics land this long before the word they illustrate (about 4 frames)


def _norm(w: str) -> str:
    return w.lower().replace("\u2212", "-").strip(".,?!;:'\"")


def is_trigger(v) -> bool:
    return isinstance(v, str) and v.strip().startswith("@")


def find_word(words: list[dict], spec: str, lead: float = LEAD) -> float:
    """'@beams' -> scene time just before that word. '@step one' (phrase), '@15#2' (2nd time it is
    said), '@truss+0.3' (offset in seconds). Lets humans direct timing in words, not seconds."""
    m = re.fullmatch(r"@\s*(.+?)\s*(?:#(\d+))?\s*([+-]\d*\.?\d+)?", spec.strip())
    if not m:
        raise ValueError(f"bad trigger: {spec}")
    toks = [_norm(x) for x in m.group(1).split()]
    occ, off = int(m.group(2) or 1), float(m.group(3) or 0)
    ws = [_norm(w["w"]) for w in words]
    n = 0
    for i in range(len(ws) - len(toks) + 1):
        if ws[i:i + len(toks)] == toks:
            n += 1
            if n == occ:
                return round(max(0.0, words[i]["t0"] - lead + off), 3)
    raise ValueError(f"trigger word not found in scene: {spec}  (scene says: {' '.join(ws)})")


def resolve_triggers(params: dict, words: list[dict]) -> None:
    for key, val in list(params.items()):
        if is_trigger(val):  # any time param (at, *_at, end ...) may be a word
            params[key] = find_word(words, val)
        elif key.endswith("_times") and isinstance(val, list):
            params[key] = [find_word(words, v) if is_trigger(v) else v for v in val]
    clips = params.get("clips")
    for c in clips if isinstance(clips, list) else []:
        if isinstance(c, dict) and is_trigger(c.get("at")):
            c["at"] = find_word(words, c["at"])
            c["_resolved"] = True
    for key in ("changes", "beams", "windows", "marks"):  # FloorPlan and similar: lists of timed objects
        for c in params.get(key) or []:
            if isinstance(c, dict) and is_trigger(c.get("at")):
                c["at"] = find_word(words, c["at"])


def parse_beats(text, words: list[dict]) -> list[dict]:
    """'visual@beams; full@so that' -> [{t:0, mode:'full'}, {t:6.5, mode:'visual'}, {t:11.2, mode:'full'}].
    The scene opens on the people full screen and cuts to the graphic right as its word is said."""
    beats = []
    for item in re.split(r"[;\n]", str(text or "")):
        if "@" not in item:
            continue
        mode, phrase = item.split("@", 1)
        mode = mode.strip().lower()
        if mode not in ("visual", "full", "cover"):
            raise ValueError(f"beat mode must be visual, full or cover: {item}")
        beats.append({"t": find_word(words, "@" + phrase), "mode": mode})
    if not beats:
        return []
    beats.sort(key=lambda b: b["t"])
    out = [{"t": 0.0, "mode": "full" if beats[0]["mode"] == "visual" else "visual"}]
    for b in beats:
        if b["t"] <= 0.0:
            out[0] = {"t": 0.0, "mode": b["mode"]}
            continue
        if b["t"] - out[-1]["t"] < 1.2:
            print(f"    note: beat '{b['mode']}' at {b['t']:.2f}s is <1.2 s after the previous one")
        if b["mode"] != out[-1]["mode"]:
            out.append(b)
    # no flash: if the first switch comes within 1.2 s, open the scene on that look instead
    if len(out) > 1 and out[1]["t"] < 1.2:
        out = [{"t": 0.0, "mode": out[1]["mode"]}] + out[2:]
    return out


SHOW = 1.6  # seconds a new move stays on screen before an idle cut-back
IDLE = 4.0  # a graphic with nothing new for longer than this cuts back to the person (creative director rule)


def template_events(p: dict) -> list[float]:
    """Every moment a template does something new (seconds from scene start), after word triggers resolve.
    Things carried over from the previous scene (`continues`, time ~0) are not new."""
    ev: list[float] = []
    for k, v in p.items():
        if (k == "at" or k.endswith("_at")) and isinstance(v, (int, float)):
            ev.append(float(v))
        elif k.endswith("_times") and isinstance(v, list):
            ev += [float(x) for x in v if isinstance(x, (int, float))]
        elif isinstance(v, list):
            ev += [float(x["at"]) for x in v if isinstance(x, dict) and isinstance(x.get("at"), (int, float))]
    if p.get("continues"):
        ev = [e for e in ev if e > 0.05]
    if p.get("words") and isinstance(p.get("end"), (int, float)):  # WordBurst keeps adding words until `end`
        a = float(p.get("at", 0))
        ev += [a + (float(p["end"]) - a) * k / 8 for k in range(1, 9)]
    return sorted(set(round(e, 3) for e in ev))


def tighten_beats(beats: list[dict], events: list[float], dur: float, hold: bool = False) -> list[dict]:
    """Graphics never sit waiting: a graphic segment starts on its first new event (not earlier), and any
    stretch longer than IDLE with nothing new cuts back to the person, returning just before the next event.
    `hold` (visual_params) keeps a graphic up once it starts (e.g. a sequence that keeps building)."""
    if not beats or not events:
        return beats
    segs, cur = [], None
    for i, b in enumerate(beats):
        end = beats[i + 1]["t"] if i + 1 < len(beats) else dur
        segs.append([b["mode"], b["t"], end])
    out: list[list] = []
    for mode, a, b in segs:
        if mode != "visual":
            out.append([mode, a, b])
            continue
        ev = [e for e in events if a - 0.2 <= e < b]
        if not ev:
            out.append(["visual", a, b])
            continue
        start = a if ev[0] - LEAD - a <= 1.0 else ev[0] - LEAD  # do not appear long before the first move
        if start > a:
            out.append(["full", a, start])
        if hold:
            out.append(["visual", start, b])
            continue
        t0 = start
        for x, y in zip(ev, ev[1:] + [None]):
            nxt = y if y is not None else b
            gap_end = (y - LEAD) if y is not None else b
            if nxt - x > IDLE and gap_end - (x + SHOW) >= 1.2:  # show the move, then back to the person
                out.append(["visual", t0, x + SHOW])
                out.append(["full", x + SHOW, gap_end])
                t0 = gap_end
        if t0 < b:
            out.append(["visual", t0, b])
    merged: list[dict] = []
    for mode, a, b in out:
        if b - a <= 0.01:
            continue
        if merged and merged[-1]["mode"] == mode:
            continue
        merged.append({"t": round(max(0.0, a), 3), "mode": mode})
    # no flash shorter than 1.2 s: drop a switch that comes too soon after the previous one
    clean: list[dict] = []
    for i, bt in enumerate(merged):
        nxt = merged[i + 1]["t"] if i + 1 < len(merged) else dur
        if clean and (nxt - bt["t"] < 1.2 - 1e-6) and i + 1 < len(merged):
            continue
        if clean and clean[-1]["mode"] == bt["mode"]:
            continue
        clean.append(bt)
    if clean:
        clean[0]["t"] = 0.0
    return clean


# ------------------------------------------------------------------ sound cues per template

def template_cues(template: str, p: dict, at: float) -> list[tuple[float, str, float]]:
    """(seconds from scene start, sound, volume) for the moments a template animates."""
    c: list[tuple[float, str, float]] = []
    if template == "Pieces":
        n = len(p.get("labels", []))
        c += [(at + i * 0.17 + 0.5, "click", 0.5) for i in range(n)]
        if "arrange_at" in p:
            c.append((p["arrange_at"], "swoosh_short", 0.5))
        if "multiply_at" in p:
            c += [(p["multiply_at"], "rise", 0.6)] + [(p["multiply_at"] + 0.08 * k, "tick", 0.25) for k in range(10)]
        if "caption_at" in p:
            c.append((p["caption_at"], "pop", 0.5))
    elif template == "StackHouse":
        c += [(t, "thud", 0.55) for t in p.get("step_times", [])]
        if "reveal_at" in p:
            c += [(p["reveal_at"] - 0.9, "swoosh_short", 0.5), (p["reveal_at"], "rise", 0.6)]
        if "link_at" in p:
            c.append((p["link_at"], "pop", 0.55))
    elif template == "Ceiling":
        c.append((at + 0.2, "swoosh_short", 0.4))
        if "hit_at" in p:
            c.append((p["hit_at"], "thud", 0.7))
        if "cut_at" in p:
            c.append((p["cut_at"], "click", 0.7))
    elif template == "Radial":
        c += [(t, "tick", 0.45) for t in p.get("node_times", [])]
        if "more_at" in p:
            c += [(p["more_at"], "rise", 0.55)] + [(p["more_at"] + 0.1 * k, "tick", 0.25) for k in range(8)]
    elif template == "EndCard":
        c += [(at + 0.15, "shimmer", 0.6)]
    elif template == "Showcase":
        c += [(float(x["at"]), "swoosh_short", 0.4) for x in p.get("clips", [])]
    elif template == "PlanOverlay":
        c += [(p.get("a_at", 0.2), "swoosh_short", 0.45), (p.get("b_at", 1.5), "swoosh_short", 0.45),
              (p.get("overlay_at", 3) + 0.6, "thud", 0.5), (p.get("mark_at", 4), "pop", 0.5),
              (p.get("move_at", 6), "swoosh_short", 0.4), (p.get("move_at", 6) + 0.8, "click", 0.6)]
    elif template == "WordBurst":
        n = len(p.get("words", []))
        a, e = p.get("at", 0), p.get("end", p.get("at", 0) + 4)
        c += [(a, "rise", 0.45)] + [(a + (e - a) * (i / n) ** 0.6, "tick", 0.3) for i in range(n)]
    elif template == "Compare":
        n = max(len(p.get("left_items", [])), len(p.get("right_items", [])))
        times = p.get("item_times") or [at + 0.4 + i * 0.5 for i in range(n)]
        c += [(at, "swoosh_short", 0.45)] + [(x, "tick", 0.4) for x in times]
        if "pick_at" in p:
            c.append((p["pick_at"], "pop", 0.6))
    elif template == "BeforeAfter":
        c += [(at, "swoosh_short", 0.45), (p.get("flip_at", at + 2), "rise", 0.5), (p.get("flip_at", at + 2) + 0.6, "click", 0.5)]
    elif template == "Quote":
        c += [(at, "pop", 0.45)]
    elif template == "Stat":
        c += [(at, "rise", 0.5)] + [(at + 0.1 * k, "tick", 0.2) for k in range(int(p.get("count_s", 1.2) / 0.1))]
        c.append((at + p.get("count_s", 1.2), "thud", 0.55))
    elif template == "FloorPlan":
        new = (lambda x: not p.get("continues") or float(x.get("at", 0)) > 0.05)  # noqa: E731 (carried-over items are silent)
        if not p.get("continues"):
            c.append((at, "swoosh_short", 0.45))
        c += [(x["at"], "rise", 0.45) for x in p.get("changes", []) if new(x)]
        c += [(x["at"] + 0.7, "thud", 0.5) for x in p.get("changes", []) if new(x)]
        c += [(x["at"], "thud", 0.6) for x in p.get("beams", []) if new(x)]
        c += [(x["at"], "tick", 0.45) for x in p.get("windows", []) if new(x)]
        c += [(x["at"], "pop", 0.45) for x in p.get("marks", []) if new(x)]
    elif template == "Chain":
        c += [(p.get("first_at", 0.3), "pop", 0.55)]
        c += [(p.get("ripple_at", 3) + i * 0.4, "thud", 0.5) for i in range(len(p.get("steps", [])) - 1)]
    return c


# ------------------------------------------------------------------ build

def build_plan(slug: str, brand_slug: str) -> dict:
    con = db.connect()
    rows = [r for r in read_board(BOARDS / f"{slug}.xlsx") if str(r.get("keep", "yes")).lower() != "no"]
    order: list = []
    groups: dict = {}
    for r in rows:
        s = int(r["scene"])
        if s not in groups:
            order.append(s)
            groups[s] = []
        groups[s].append(r)

    pub = MOTION / "public" / "projects" / slug
    if pub.exists():
        shutil.rmtree(pub)
    (pub / "clips").mkdir(parents=True)
    brand_dir = REPO / "brands" / brand_slug
    brand = json.loads((brand_dir / "brand.json").read_text(encoding="utf-8"))
    if (brand_dir / "logo").is_dir():  # a brand without logo files renders without a mark
        shutil.copytree(brand_dir / "logo", MOTION / "public" / "brands" / brand_slug / "logo", dirs_exist_ok=True)
    shutil.copytree(REPO / "assets" / "sfx", MOTION / "public" / "sfx", dirs_exist_ok=True)

    scenes, cues, t_global = [], [], 0.0
    prev_layout, prev_file, prev_cold = None, None, False
    flashes: list[float] = []  # seconds: cold open -> story (Edit.tsx draws a short bright flash)
    last_out: dict[str, float] = {}
    next_in: dict[int, tuple[str, float]] = {}  # scene -> (file, planned in) of the scene after it
    for i, s in enumerate(order[:-1]):
        nr = groups[order[i + 1]][0]
        if nr.get("file"):
            next_in[s] = (nr["file"], float(min(float(r["in"]) for r in groups[order[i + 1]])))
    for s in order:
        g = groups[s]
        head = g[0]
        layout = str(head.get("layout") or "stacked").strip()
        vis = str(head.get("visual") or "").strip()
        vparams = parse_json(head.get("visual_params"))
        scene = {"id": s, "layout": layout, "theme": str(head.get("theme") or "dark").strip(),
                 "title": {"text": str(head.get("title") or ""), "emph": str(head.get("title_emph") or "")},
                 "visual": {"template": vis, "params": vparams} if vis and vis != "none" else None,
                 "words": [], "clip": None, "broll": None}
        if head.get("title_swap"):
            at, text, emph = (str(head["title_swap"]).split("|") + ["", ""])[:3]
            scene["title_swap"] = {"at": at.strip() if is_trigger(at) else float(at), "text": text, "emph": emph}

        if layout == "card":
            dur = float(vparams.get("dur", 2.5))
        else:
            fn = head["file"]
            if any(r["file"] != fn for r in g):
                raise ValueError(f"scene {s}: all rows of a scene must come from one file")
            frow = con.execute("SELECT id, audio_path FROM files WHERE filename=?", (fn,)).fetchone()
            wl = [(a, b) for a, b in con.execute("SELECT start, end FROM words WHERE file_id=?", (frow["id"],))]
            rms, step = _rms_track(frow["audio_path"])
            g_sorted = sorted(g, key=lambda r: float(r["in"]))
            a0, b0 = float(g_sorted[0]["in"]), float(max(float(r["out"]) for r in g))
            # segments: one continuous range, or (trim_pauses) one per sentence with the pauses removed
            if str(head.get("trim_pauses", "")).lower() in ("yes", "y", "true", "1"):
                segs = [[float(r["in"]), float(r["out"])] for r in g_sorted]
                for i in range(len(segs) - 1):  # keep a little air around each word at the inner cuts
                    gap = segs[i + 1][0] - segs[i][1]
                    pad = max(0.0, min(0.08, gap / 3))
                    segs[i][1] += pad
                    segs[i + 1][0] -= min(0.05, pad)
            else:
                segs = [[a0, b0]]
            # neighbouring scenes from the same take must never overlap (no repeated words);
            # a cold open is the one exception: it is a copy of a later line, played first
            cold = str(head.get("cold_open", "")).lower() in ("yes", "y", "true", "1")
            lo_in = a0 - 0.30 if cold else max(a0 - 0.30, last_out.get(fn, -1.0))
            nxt = next_in.get(s)
            hi_out = b0 + 0.35 if nxt is None or nxt[0] != fn or nxt[1] < b0 else min(b0 + 0.35, nxt[1] - 0.01)
            segs[0][0] = snap(max(a0 - 0.08, lo_in), lo_in, a0, rms, step, wl, fallback=a0)
            segs[-1][1] = snap(min(b0 + 0.10, hi_out), b0, hi_out, rms, step, wl, fallback=b0)
            if cold:
                scene["cold_open"] = True
            else:
                last_out[fn] = segs[-1][1]
            segs = [[round(x, 3), round(y, 3)] for x, y in segs]

            def out_t(src_t: float) -> float:
                """source time -> time in the scene's clip (pauses removed)."""
                acc = 0.0
                for x, y in segs:
                    if src_t < x:
                        return acc
                    if src_t <= y:
                        return acc + src_t - x
                    acc += y - x
                return acc

            dur = round(sum(y - x for x, y in segs), 3)
            # board times are written relative to the planned start: map them through the same cuts
            for key, val in list(vparams.items()):
                if (key == "at" or key.endswith("_at")) and not is_trigger(val):
                    vparams[key] = round(out_t(a0 + float(val)), 3)
                elif key.endswith("_times"):
                    vparams[key] = [v if is_trigger(v) else round(out_t(a0 + float(v)), 3) for v in val]
            if scene.get("title_swap") and not is_trigger(scene["title_swap"]["at"]):
                scene["title_swap"]["at"] = round(out_t(a0 + scene["title_swap"]["at"]), 3)
            clip = pub / "clips" / f"s{s:02d}.mp4"
            prep_segments(RAW / fn, segs, KIND_OF_LAYOUT[layout], framing(head.get("framing")), clip)
            scene["clip"] = f"projects/{slug}/clips/{clip.name}"
            scene["source"] = {"file": fn, "in": segs[0][0], "out": segs[-1][1], "planned_in": a0, "planned_out": b0,
                               "segments": segs}
            for ws, we, w in con.execute("SELECT start, end, word FROM words WHERE file_id=? AND start>=? AND start<? "
                                         "ORDER BY start", (frow["id"], segs[0][0] - 0.01, segs[-1][1])):
                we = min(we, segs[-1][1])
                if not any(x - 0.01 <= ws <= y for x, y in segs):
                    continue  # word was in a removed pause range (should not happen) or outside
                raw = w.strip()
                core = raw.strip(".,?!").lower()
                text = raw.replace(raw.strip(".,?!"), FIXES[core]) if core in FIXES else raw
                scene["words"].append({"t0": round(out_t(ws), 3), "t1": round(out_t(we), 3), "w": text})
            # word triggers (graphics land on the word), beats (full screen <-> graphic), title timing
            resolve_triggers(vparams, scene["words"])
            if scene.get("title_swap") and is_trigger(scene["title_swap"]["at"]):
                scene["title_swap"]["at"] = find_word(scene["words"], scene["title_swap"]["at"])
            beats = parse_beats(head.get("beats"), scene["words"])
            if beats and scene["visual"]:
                beats = tighten_beats(beats, template_events(vparams), dur, bool(vparams.get("hold")))
            if beats:
                full = str(head.get("full") or "aroll").strip()
                full_layout = full.split()[0]
                fclip = pub / "clips" / f"s{s:02d}_full.mp4"
                prep_segments(RAW / fn, segs, KIND_OF_LAYOUT[full_layout], framing(full), fclip)
                scene["full"] = {"layout": full_layout, "clip": f"projects/{slug}/clips/{fclip.name}"}
                scene["beats"] = beats
            ta = head.get("title_at")
            if is_trigger(ta):
                scene["title_at"] = find_word(scene["words"], ta)
            elif ta not in (None, ""):
                scene["title_at"] = round(out_t(a0 + float(ta)), 3)
            elif beats:  # default: the title arrives with the first graphic
                scene["title_at"] = next((b["t"] for b in beats if b["mode"] == "visual"), 0.0)
            # cover: their voice over full-screen b-roll, for the whole scene (layout cover) or on cover@ beats
            if head.get("cover"):
                stretches = ([[b["t"], (beats[j + 1]["t"] if j + 1 < len(beats) else dur)]
                              for j, b in enumerate(beats) if b["mode"] == "cover"] if beats else
                             ([[0.0, dur]] if layout == "cover" else []))
                srcs = []
                for k, item in enumerate(x for x in str(head["cover"]).split(";") if x.strip()):
                    cf, cin, cdur, cx = (item.strip().split("|") + ["0.5"])[:4]
                    cc = pub / "clips" / f"s{s:02d}_c{k}.mp4"
                    prep_segments(RAW / cf.strip(), [[float(cin), float(cin) + float(cdur)]], "aroll", {"x": float(cx)}, cc)
                    srcs.append({"clip": f"projects/{slug}/clips/{cc.name}", "dur": float(cdur)})
                plays, k = [], 0
                for a_, b_ in stretches:
                    t_ = a_
                    while srcs and t_ < b_ - 0.05:
                        c = srcs[k % len(srcs)]
                        plays.append({"clip": c["clip"], "from": round(t_, 3), "dur": round(min(c["dur"], b_ - t_), 3)})
                        t_ += c["dur"]
                        k += 1
                scene["cover"] = plays
            if head.get("broll_intro"):
                bf, bin_, bdur, bx = (str(head["broll_intro"]).split("|") + ["0.5"])[:4]
                bclip = pub / "clips" / f"s{s:02d}_broll.mp4"
                prep_segments(RAW / bf, [[float(bin_), float(bin_) + float(bdur)]], "aroll", {"x": float(bx)}, bclip)
                scene["broll"] = {"clip": f"projects/{slug}/clips/{bclip.name}", "dur": float(bdur)}

        # templates that show real footage (e.g. Showcase): prep each b-roll clip they list
        for i, c in enumerate(vparams.get("clips", [])):
            if isinstance(c, dict) and c.get("file"):
                bc = pub / "clips" / f"s{s:02d}_v{i}.mp4"
                prep_segments(RAW / c["file"], [[float(c["in"]), float(c["in"]) + float(c.get("dur", 4))]], "window",
                              {"x": float(c.get("x", 0.5)), "zoom": float(c.get("zoom", 1.0))}, bc)
                c["clip"] = f"projects/{slug}/clips/{bc.name}"
                if scene.get("source") and not c.pop("_resolved", False):
                    c["at"] = round(out_t(scene["source"]["planned_in"] + float(c["at"])), 3)

        scene["dur"] = dur
        scene["from"] = round(t_global, 3)
        # sound cues: layout changes whoosh, titles pop, templates add their own
        # whoosh = a new place (source clip changes); quiet click = a layout change in the same place
        cur_file = head.get("file") or ""
        bts = scene.get("beats") or []
        look = lambda m: scene["full"]["layout"] if m == "full" else ("cover" if m == "cover" else layout)  # noqa: E731
        start_look = look(bts[0]["mode"]) if bts else layout
        if prev_cold:  # out of a cold open: bright flash + rewind sound, then the story from the top
            flashes.append(round(t_global, 3))
            cues.append((max(0.0, t_global - 0.25), "rewind", 0.5))
        elif prev_layout is not None and (scene["broll"] or (cur_file and prev_file and cur_file != prev_file)):
            cues.append((t_global, "whoosh", 0.45))
        elif prev_layout is not None and start_look != prev_layout:
            cues.append((t_global, "click", 0.3))
        cues += [(t_global + b["t"], "click", 0.3) for b in bts[1:]]
        prev_file = cur_file
        if scene["title"]["text"]:
            cues.append((t_global + scene.get("title_at", 0.0) + 0.12, "pop", 0.35))
        if scene.get("title_swap"):
            cues.append((t_global + scene["title_swap"]["at"], "pop", 0.35))
        if scene["visual"]:
            at = float(vparams.get("at", 0))
            cues += [(t_global + t, n, v) for t, n, v in template_cues(vis, vparams, at)]
        prev_layout = look(bts[-1]["mode"]) if bts else layout
        prev_cold = bool(scene.get("cold_open"))
        scenes.append(scene)
        t_global += dur

    plan = {"slug": slug, "fps": FPS, "width": 1080, "height": 1920,
            "total_frames": int(round(t_global * FPS)),
            "brand": brand | {"logo_base": f"brands/{brand_slug}/"},
            "scenes": scenes, "flashes": flashes,
            "cues": [{"t": round(t, 3), "sfx": n, "vol": v} for t, n, v in sorted(cues) if t < t_global]}
    out = safe_output(REPO / "projects" / slug / "plan.json")
    out.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"  plan: {len(scenes)} scenes, {t_global:.1f}s, {len(plan['cues'])} sound cues -> {out}")
    for sc in scenes:
        if sc.get("source"):
            src = sc["source"]
            print(f"    scene {sc['id']}: cut {src['planned_in']:.2f}->{src['in']:.2f}, "
                  f"{src['planned_out']:.2f}->{src['out']:.2f} (snapped to quiet)")
    return plan


def stills(slug: str, brand_slug: str = DEFAULT_BRAND) -> list[Path]:
    """Three frames on the real footage, before any full render: the hook, the main diagram, the payoff.
    The creative director approves the LOOK here (faces clear, text readable) before motion is rendered."""
    plan = build_plan(slug, brand_slug)
    scenes = [s for s in plan["scenes"] if s["layout"] != "card"]
    picks = [("hook", scenes[0]["from"] + min(scenes[0]["dur"] - 0.2, scenes[0].get("title_at", 0.0) + 1.0))]
    vis = [s for s in scenes if s.get("visual")]
    if vis:
        main = max(vis, key=lambda s: len(template_events(s["visual"]["params"])))
        ev = template_events(main["visual"]["params"]) or [0.0]
        picks.append(("diagram", main["from"] + min(main["dur"] - 0.2, ev[-1] + 1.2)))
    cov = [s for s in scenes if s.get("cover")]
    if cov:
        picks.append(("cover", cov[0]["from"] + cov[0]["cover"][0]["from"] + 1.0))
    last = scenes[-1]
    lev = template_events(last["visual"]["params"]) if last.get("visual") else []
    t_pay = last["from"] + (min(last["dur"] - 0.2, lev[-1] + 1.2) if lev else last["dur"] * 0.6)
    if any(abs(t_pay - t) < 1.0 for _n, t in picks):  # same frame as the diagram: show the very end instead
        t_pay = last["from"] + last["dur"] * 0.9
    picks.append(("payoff", t_pay))
    env = {**__import__("os").environ, "PATH": f"{NODE_DIR};" + __import__("os").environ["PATH"]}
    plan_path = REPO / "projects" / slug / "plan.json"
    outs = []
    for name, t in picks:
        out = safe_output(CUTS / f"{slug}_still_{name}.png")
        r = subprocess.run([str(NODE_DIR / "npx.cmd"), "remotion", "still", "src/index.ts", "Edit", str(out),
                            f"--frame={int(t * FPS)}", f"--props={plan_path}", "--log=error"],
                           cwd=MOTION, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
        print(f"  still ({name}, {t:.1f}s): {out}")
        outs.append(out)
    return outs


def render(slug: str) -> Path:
    plan_path = REPO / "projects" / slug / "plan.json"
    raw = CACHE / "motion" / f"{slug}_raw.mp4"
    env = {**__import__("os").environ, "PATH": f"{NODE_DIR};" + __import__("os").environ["PATH"]}
    r = subprocess.run([str(NODE_DIR / "npx.cmd"), "remotion", "render", "src/index.ts", "Edit", str(raw), f"--props={plan_path}",
                        "--log=error", f"--concurrency={SETTINGS.get('render', {}).get('concurrency', 4)}"], cwd=MOTION, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
    final = safe_output(CUTS / f"{slug}.mp4")
    ff(["-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final)])
    preview = CUTS / f"{slug}_preview.mp4"
    ff(["-i", str(final), "-vf", "scale=720:1280", "-c:v", "libx264", "-preset", "medium", "-b:v", "2400k",
        "-maxrate", "2800k", "-bufsize", "5000k", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        str(preview)])
    # posting copy: Instagram/TikTok spec (1080x1920 H.264 High, standard-range BT.709 colour, 30 fps, AAC 48k).
    # Remotion writes full-range colour, which phones/apps can show washed out or too contrasty.
    post = CUTS / f"{slug}_POST.mp4"
    ff(["-i", str(final), "-vf", "scale=1080:1920:in_range=full:out_range=tv,format=yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-preset", "slow", "-crf", "17",
        "-maxrate", "14M", "-bufsize", "20M", "-g", "60", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", str(post)])
    print(f"  video: {final}\n  post this: {post}\n  phone preview: {preview} ({preview.stat().st_size / 1e6:.1f} MB)")
    return final


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--brand", default=DEFAULT_BRAND)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--render-only", action="store_true", help="re-render the existing plan (after template changes)")
    a = ap.parse_args()
    if not a.render_only:
        build_plan(a.slug, a.brand)
    if not a.no_render:
        final = render(a.slug)
        from .qc import check
        check(final, REPO / "projects" / a.slug / "plan.json")


if __name__ == "__main__":
    main()
