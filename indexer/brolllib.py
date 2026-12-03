"""B-roll library you can SEE: every visual shot (b-roll, details, establishing, walkthroughs) as a thumbnail
with its id, day, length, whether anyone talks over it, and what it shows. Searchable.

    .venv\\Scripts\\python -m indexer.brolllib            -> <Content Engine folder>\\B-roll library\\index.html

Ids (m123) are the same ids the script step uses ("picture: broll, m123"), so the creative director can
say "use m412 over the steam oven line". Private moments (address, phone number, family) are left out.
Silent shots (b-roll, no talking) are marked so they can be used as overlays over any voice.
Rebuild after new footage is indexed.
"""
from __future__ import annotations

import html
import json
import shutil
import sys
from pathlib import Path

from . import db
from .config import CONCEPTS, safe_output
from .privacy import BLOCK

OUT = CONCEPTS.parent / "B-roll library"
TYPES = ("b_roll", "detail", "establishing", "walkthrough")


def build() -> Path:
    con = db.connect()
    rows = con.execute(
        f"SELECT m.id, m.file_id, f.filename, m.start, m.end, m.type, m.tier, m.special_moment, m.description, "
        f"m.sensitive, m.frame_paths, s.id, s.start_time, COALESCE(s.label, s.proposed_label, '') "
        f"FROM moments m JOIN files f ON f.id=m.file_id LEFT JOIN sessions s ON s.id=m.session_id "
        f"WHERE m.type IN ({','.join('?' * len(TYPES))}) AND m.tier != 'skip' AND m.frame_paths IS NOT NULL "
        f"ORDER BY s.start_time, f.capture_time, m.start", TYPES).fetchall()
    thumbs = OUT / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)
    cards, days, kept = [], {}, 0
    for mid, fid, fn, a, b, typ, tier, special, desc, sens, frames, sid, start, label in rows:
        if set(json.loads(sens or "[]")) & BLOCK:
            continue
        fr = json.loads(frames or "[]")
        if not fr:
            continue
        src = Path(fr[len(fr) // 2])
        dst = thumbs / f"m{mid}.jpg"
        if src.exists() and not dst.exists():
            shutil.copy2(src, safe_output(dst))
        words = con.execute("SELECT COUNT(*) FROM words WHERE file_id=? AND start>=? AND start<?", (fid, a, b)).fetchone()[0]
        silent = words <= max(2, int((b - a) * 0.3))  # a stray word or two still counts as silent
        day = f"Day {sid} - {start[:10]}" + (f" - {label}" if label else "")
        days[day] = days.get(day, 0) + 1
        kept += 1
        tags = " ".join(x for x in [typ.replace("_", "-"), "silent" if silent else "talking", tier,
                                    "special" if special else ""] if x)
        cards.append(
            f'<figure data-day="{html.escape(day)}" data-text="{html.escape((desc or "").lower() + " " + tags + " m" + str(mid))}">'
            f'<img loading="lazy" src="thumbs/m{mid}.jpg" alt="">'
            f'<figcaption><b>m{mid}</b> · {b - a:.0f}s · {html.escape(tags)}<br>{html.escape(desc or "")}'
            f'<small>{html.escape(fn)} {a:.1f}-{b:.1f}s · {html.escape(day)}</small></figcaption></figure>')
    opts = "".join(f'<option value="{html.escape(d)}">{html.escape(d)} ({n})</option>' for d, n in days.items())
    page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>B-roll library</title><style>
:root{{--bg:#f6f3ec;--fg:#23241f;--muted:#6b6a60;--card:#fff;--line:#ddd8cc;--accent:#5b6236}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1c1d19;--fg:#eeeae0;--muted:#a3a092;--card:#272822;--line:#3a3b33}}}}
body{{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,sans-serif}}
h1{{font-size:20px;margin:0 0 4px}} p{{color:var(--muted);margin:0 0 12px}}
.bar{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;position:sticky;top:0;background:var(--bg);padding:8px 0}}
input,select{{font:inherit;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);min-width:0;flex:1}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}}
figure{{margin:0;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}}
img{{width:100%;aspect-ratio:16/9;object-fit:cover;display:block;background:#000}}
figcaption{{padding:8px;font-size:13px}} small{{display:block;color:var(--muted);margin-top:4px}}
</style></head><body>
<h1>B-roll library</h1><p>{kept} shots. Say the id (e.g. "use m412 over the steam oven line"). "silent" = nobody talking, good as an overlay over any voice.</p>
<div class="bar"><input id="q" placeholder="Search: tile, beam, drone, sunset, silent..."><select id="d"><option value="">All days</option>{opts}</select>
<select id="s"><option value="">Silent + talking</option><option value="silent">Silent only</option></select></div>
<div class="grid" id="g">{''.join(cards)}</div>
<script>
const q=document.getElementById('q'),d=document.getElementById('d'),s=document.getElementById('s');
function f(){{const t=q.value.toLowerCase().split(/\\s+/).filter(Boolean);
for(const el of document.querySelectorAll('figure')){{const x=el.dataset.text;
el.style.display=(t.every(w=>x.includes(w))&&(!d.value||el.dataset.day===d.value)&&(!s.value||x.includes(' silent')))?'':'none';}}}}
q.oninput=d.onchange=s.onchange=f;
</script></body></html>"""
    path = safe_output(OUT / "index.html")
    path.write_text(page, encoding="utf-8")
    print(f"  {kept} shots across {len(days)} days -> {path}")
    return path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    build()
