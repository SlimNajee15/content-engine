"""Rough cut: turn a recipe (recipes/*.json) into a vertical 1080x1920 MP4 with burned-in
captions, hook text and an end card. Reads the 4K originals; never writes near them.

    .venv\\Scripts\\python -m indexer.roughcut recipes\\<name>.json

Layouts per segment:
  full  - 9:16 crop of the frame, centred at x (0-1 across the width)
  wide  - a crop_w-wide slice of the frame, shown in the middle over a blurred copy
          (keeps two people in shot)
Captions come from the Whisper word timings already in the database.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import db
from .config import RAW, REPO, cache_dir, safe_output

W, H, FPS = 1080, 1920, "30000/1001"
from .config import CUTS  # noqa: E402


def ff(args: list[str]) -> None:
    res = subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                          *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr[-1500:])


def crop_expr(aspect: str, zoom: float, x: float, y: float) -> str:
    """Crop a region of the given aspect (w/h as an ffmpeg expression of ih) at zoom,
    centred at x (0-1 across) and placed at y (0 = top, 1 = bottom)."""
    h = f"ih/{zoom}"
    w = f"ih*{aspect}/{zoom}"
    return (f"crop=w={w}:h={h}:x='max(0,min(iw-{w},iw*{x}-{w}/2))':y='(ih-{h})*{y}'")


def frame_filter(seg: dict) -> str:
    """Main picture for a segment (without the trailing fps/format)."""
    x, zoom, y = seg.get("x", 0.5), seg.get("zoom", 1.0), seg.get("y", 0.5)
    if seg["layout"] == "full":
        return f"{crop_expr('9/16', zoom, x, y)},scale={W}:{H},setsar=1"
    cwf = seg.get("crop_w", 0.75)
    fg_w = f"iw*{cwf}/{zoom}"
    fg_h = f"ih/{zoom}"
    fg_x = f"max(0,min(iw-{fg_w},iw*{x}-{fg_w}/2))"
    return (f"split[a][b];"
            f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"boxblur=30:2,eq=brightness=-0.12[bg];"
            f"[b]crop=w={fg_w}:h={fg_h}:x='{fg_x}':y='(ih-{fg_h})*{y}',scale={W}:-2[fg];"
            f"[bg][fg]overlay=0:(H-h)/2,setsar=1")


def overlay_chain(k: int, ov: dict, base_label: str, out_label: str) -> str:
    """Overlay input #k on the segment picture.
    mode 'cutaway': fills the whole frame (b-roll while the speaker keeps talking).
    mode 'pip'    : framed inset, width w (fraction of 1080), top edge at pos_y px."""
    at, dur = ov["at"], ov["dur"]
    fd = min(0.15, dur / 4)
    if ov.get("mode", "pip") == "cutaway":
        pic = f"{crop_expr('9/16', ov.get('zoom', 1.0), ov.get('x', 0.5), ov.get('y', 0.5))},scale={W}:{H}"
        pos = "0:0"
        fade = f"fade=t=out:st={dur - fd:.3f}:d={fd}:alpha=1"
    else:
        pw = int(W * ov.get("w", 0.8)) // 2 * 2
        pic = (f"{crop_expr('16/9', ov.get('zoom', 1.0), ov.get('x', 0.5), ov.get('y', 0.5))},"
               f"scale={pw - 12}:-2,pad=iw+12:ih+12:6:6:white")
        pos = f"(W-w)/2:{ov.get('pos_y', 160)}"
        fade = f"fade=t=in:st=0:d={fd}:alpha=1,fade=t=out:st={dur - fd:.3f}:d={fd}:alpha=1"
    return (f"[{k}:v:0]{pic},format=yuva420p,{fade},setpts=PTS-STARTPTS+{at}/TB[ov{k}];"
            f"[{base_label}][ov{k}]overlay={pos}:eof_action=pass:"
            f"enable='between(t,{at},{at + dur})'[{out_label}]")


def render_segment(seg: dict, out: Path) -> None:
    src = RAW / seg["file"]
    dur = seg["out"] - seg["in"]
    vol = seg.get("audio", 1.0)
    fade = 0.04
    af = (f"volume={vol},afade=t=in:d={fade},afade=t=out:st={max(0, dur - fade):.3f}:d={fade},"
          f"aresample=48000")
    inputs = ["-ss", f"{seg['in']:.3f}", "-t", f"{dur:.3f}", "-i", str(src)]
    graph = f"[0:v:0]{frame_filter(seg)}[m0]"
    label = "m0"
    for k, ov in enumerate(seg.get("overlays", []), 1):
        ov_path = Path(ov["file"]) if Path(ov["file"]).is_absolute() else RAW / ov["file"]  # graphics live outside RAW
        inputs += ["-ss", f"{ov['src_in']:.3f}", "-t", f"{ov['dur']:.3f}", "-i", str(ov_path)]
        graph += ";" + overlay_chain(k, ov, label, f"m{k}")
        label = f"m{k}"
    graph += f";[{label}]fps={FPS},format=yuv420p[v];[0:a:0]{af}[a]"
    base = [*inputs, "-filter_complex", graph,
            "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]  # always stereo: concat breaks on mixed channels
    try:  # GPU decode of the 4K HEVC, then CPU filters, NVENC encode
        ff(["-hwaccel", "cuda", *base, "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18", str(out)])
    except RuntimeError:
        ff([*base, "-c:v", "libx264", "-preset", "medium", "-crf", "17", str(out)])


# ---------- captions (ASS) ----------

def ass_time(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def chunk_words(words: list[dict], max_chars=16, max_words=4) -> list[tuple[float, float, str]]:
    chunks, cur = [], []
    for w in words:
        if cur and (len(" ".join(x["text"] for x in cur + [w])) > max_chars or len(cur) >= max_words
                    or w["start"] - cur[-1]["end"] > 0.35):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if w["text"][-1:] in ".?!,":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    out = []
    for i, c in enumerate(chunks):
        start, end = c[0]["start"], c[-1]["end"]
        nxt = chunks[i + 1][0]["start"] if i + 1 < len(chunks) else None
        if nxt is not None and nxt - end < 0.4:
            end = nxt  # no flicker between close chunks
        text = " ".join(x["text"] for x in c).strip(" ,")
        out.append((start, end, text))
    return out


def build_ass(recipe: dict, timeline: list[dict], con) -> str:
    fixes = {k.lower(): v for k, v in recipe.get("fixes", {}).items()}
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Arial Black,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,6,2,2,60,60,560,1
Style: Hook,Arial Black,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,3,18,0,8,70,70,260,1
Style: End,Arial Black,80,&H0000D7FF,&H00FFFFFF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,3,20,0,5,70,70,0,1
Style: Callout,Arial Black,70,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,1,0,0,0,100,100,0,0,3,16,0,5,70,70,0,1
Style: Big,Arial Black,140,&H0000D7FF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,2,0,1,9,4,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    emph = {w.lower() for w in recipe.get("emphasis", [])}
    # emphasis = olive (#5C6B4A, BGR in ASS) glow behind cream text
    gold, white = "{\\c&H00E8F1F5&\\3c&H004A6B5C&\\bord11}", "{\\c&H00FFFFFF&\\3c&H00000000&\\bord6}"
    pop = "{\\fscx82\\fscy82\\t(0,90,\\fscx100\\fscy100)}"
    lines = []
    for seg in timeline:
        t0 = seg["t0"]
        if seg.get("text") == "hook":
            hd = recipe.get("hook_dur", seg["dur"] + 3.0)
            lines.append(f"Dialogue: 1,{ass_time(t0)},{ass_time(t0 + hd)},Hook,,0,0,0,,"
                         + "{\\fad(0,200)}" + recipe["hook"].replace("\n", "\\N"))
        for c in seg.get("callouts", []):
            style = c.get("style", "Callout")
            px, py = c.get("x", W // 2), c.get("y", 380)
            anim = ("{\\pos(%d,%d)\\fad(80,150)\\fscx60\\fscy60\\t(0,140,\\fscx108\\fscy108)"
                    "\\t(140,220,\\fscx100\\fscy100)}" % (px, py))
            lines.append(f"Dialogue: 2,{ass_time(t0 + c['at'])},{ass_time(t0 + c['at'] + c['dur'])},"
                         f"{style},,0,0,0,,{anim}" + c["text"].replace("\n", "\\N"))
        if seg.get("text") == "end":
            lines.append(f"Dialogue: 1,{ass_time(t0)},{ass_time(t0 + seg['dur'])},End,,0,0,0,,"
                         "{\\fad(250,0)}" + recipe["end_text"].replace("\n", "\\N"))
        if seg.get("captions", True) is False:
            continue
        fid = con.execute("SELECT id FROM files WHERE filename=?", (seg["file"],)).fetchone()[0]
        words = []
        # per-segment fixes win over recipe-wide ones (a mis-heard word in one clip only)
        sfix = {**fixes, **{k.lower(): v for k, v in seg.get("fixes", {}).items()}}
        for s, e, w in con.execute("SELECT start, end, word FROM words WHERE file_id=? AND start>=? AND end<=? "
                                   "ORDER BY start", (fid, seg["in"] - 0.05, seg["out"] + 0.05)):
            raw = w.strip()
            core = raw.strip(".,?!").lower()
            text = raw.replace(raw.strip(".,?!"), sfix.get(core, raw.strip(".,?!"))) if core in sfix else raw
            if not text.strip():
                continue  # a fix of "" drops the word
            words.append({"start": max(0.0, s - seg["in"]) + t0, "end": min(e, seg["out"]) - seg["in"] + t0,
                          "text": text})
        if words:
            words[0]["text"] = words[0]["text"][:1].upper() + words[0]["text"][1:]
        for s, e, text in chunk_words(words):
            e = min(e, t0 + seg["dur"])
            styled = " ".join(f"{gold}{w}{white}" if w.strip(".,?!").lower() in emph else w
                              for w in text.split(" "))
            lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{pop}{styled}")
    return header + "\n".join(lines) + "\n"


def srt_from_ass(ass_text: str) -> str:
    """Caption lines (style Cap) as SRT, for importing into an editor."""
    def srt_t(a: str) -> str:
        h, m, s = a.split(":")
        sec = float(s)
        return f"{int(h):02d}:{int(m):02d}:{int(sec):02d},{int(round((sec % 1) * 1000)):03d}"
    out, n = [], 0
    for line in ass_text.splitlines():
        if line.startswith("Dialogue: 0,"):
            _, start, end, style, *_rest = line.split(",", 9)
            text = re.sub(r"\{[^}]*\}", "", line.split(",", 9)[9])
            n += 1
            out.append(f"{n}\n{srt_t(start)} --> {srt_t(end)}\n{text}\n")
    return "\n".join(out)


def fcpxml(recipe: dict, timeline: list[dict]) -> str:
    """Cuts-only timeline (FCPXML 1.9) pointing at the 4K originals, for DaVinci Resolve.
    Order and in/out points carry over; the vertical crop, captions and text do not
    (captions come as a separate .srt)."""
    fr = (1001, 30000)  # 29.97 fps frame duration

    def rt(seconds: float) -> str:
        frames = round(seconds * fr[1] / fr[0])
        return f"{frames * fr[0]}/{fr[1]}s"

    files = sorted({s["file"] for s in timeline})
    assets = []
    for i, f in enumerate(files, 1):
        uri = (RAW / f).as_uri()
        assets.append(f'    <asset id="r{i + 1}" name="{f}" start="0s" hasVideo="1" hasAudio="1" '
                      f'format="r1" audioSources="1" audioChannels="2">\n'
                      f'      <media-rep kind="original-media" src="{uri}"/>\n    </asset>')
    ref = {f: f"r{i + 1}" for i, f in enumerate(files, 1)}
    clips = "\n".join(
        f'            <asset-clip ref="{ref[s["file"]]}" name="{s.get("note", s["file"])}" '
        f'offset="{rt(s["t0"])}" start="{rt(s["in"])}" duration="{rt(s["dur"])}" format="r1"/>'
        for s in timeline)
    total = rt(sum(s["dur"] for s in timeline))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
  <resources>
    <format id="r1" frameDuration="{fr[0]}/{fr[1]}s" width="3840" height="2160"/>
{chr(10).join(assets)}
  </resources>
  <library>
    <event name="Rough cuts">
      <project name="{recipe['title']}">
        <sequence format="r1" duration="{total}" tcStart="0s">
          <spine>
{clips}
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
"""


def run(recipe_path: str) -> Path:
    recipe = json.loads(Path(recipe_path).read_text(encoding="utf-8"))
    work = cache_dir("roughcuts", Path(recipe_path).stem)
    con = db.connect()

    timeline, t = [], 0.0
    for i, seg in enumerate(recipe["segments"]):
        out = safe_output(work / f"seg_{i:02d}.mp4")
        print(f"  segment {i + 1}/{len(recipe['segments'])}: {seg['file']} {seg['in']}-{seg['out']}s "
              f"({seg['layout']}) {seg.get('note', '')}")
        render_segment(seg, out)
        dur = seg["out"] - seg["in"]
        timeline.append(dict(seg, t0=t, dur=dur, path=out))
        t += dur

    lst = safe_output(work / "list.txt")
    lst.write_text("".join(f"file '{s['path'].name}'\n" for s in timeline), encoding="utf-8")
    joined = safe_output(work / "joined.mp4")
    ff(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)])

    ass = safe_output(work / "captions.ass")
    ass.write_text(build_ass(recipe, timeline, con), encoding="utf-8")

    final = safe_output(CUTS / recipe["output"])
    # subtitles filter path: run from the work dir so the filename needs no escaping
    args = [shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", joined.name, "-vf", "subtitles=captions.ass",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000",
            "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-b:v", "0",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final)]
    res = subprocess.run(args, cwd=work, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr[-1500:])
    stem = final.with_suffix("")
    safe_output(stem.with_suffix(".srt")).write_text(srt_from_ass(ass.read_text(encoding="utf-8")),
                                                     encoding="utf-8")
    safe_output(stem.with_suffix(".fcpxml")).write_text(fcpxml(recipe, timeline), encoding="utf-8")
    print(f"  rough cut: {final} ({t:.1f}s)\n  editable: {stem.name}.fcpxml + {stem.name}.srt")
    return final


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run(sys.argv[1] if len(sys.argv) > 1 else str(REPO / "recipes" / "example.json"))
