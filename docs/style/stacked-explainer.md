# Style guide: Stacked Explainer

A short-form (9:16) editing style for talking-head footage: **the idea on top, a visual of it in
the middle, the person saying it at the bottom.** Built on common short-form principles
(layout zones, one focus object, restrained palette, snap back to A-roll), but every colour, font and
logo comes from the client's brand profile, so it never looks like a copy of anyone.
Story and editing craft behind it: `knowledge/storytelling.md` and `knowledge/editing.md`.

Any agent (Claude, ChatGPT, Grok, a human editor) can follow this document. It is model-agnostic.

## Workflow (any client, any business)

1. **Index** the footage (`python -m indexer run`). Moments, transcripts, sessions.
2. **Pitch** concepts from the index; a human creative director approves one.
3. **Board:** write the planning board (`indexer.board.make_board`) to
   `<boards folder>\<slug>.xlsx`: one row per spoken sentence. Any AI drafts layout,
   titles, visuals and word-timed beats (`python -m indexer.draft <slug> --ranges ranges.json`);
   the human edits any cell.
4. **Render:** `python -m indexer.plan <slug> --brand <brand-slug>`, which snaps cuts, preps clips,
   builds `projects/<slug>/plan.json`, renders with Remotion (`motion/`, composition `Edit`), levels the
   audio, writes a phone preview, and runs the quality check (`projects/<slug>/qc.txt`).
5. **Review:** creative director notes go to the `feedback` table + `taste/decisions_log.md`.

New client = new folder `brands/<slug>/` with `brand.json` + logo files. Nothing else changes.

## Screen layout (1080 x 1920)

| Zone | y (px) | Content |
|---|---|---|
| Title | ~175-360 | 6-7 words, bold; the key phrase underlined in the accent colour. |
| Visual band | 400-1160 | One template animation (see below). |
| Caption | ~1145 | 1-3 words at a time; the spoken word tinted with the accent. |
| Speaker window | 1240-1802 | Rounded (22 px) 16:9 window of the speaker. |

Bottom ~250 px and the right edge are covered by app UI on Reels/TikTok; keep text out of them.

Layouts per scene: `stacked` (above), `aroll` (speaker full screen, title on top, big captions)
and `card` (no speaker, e.g. end card).

## Rules

- **Propose, then produce.** Pitches and a content plan come first; the creative director develops the idea;
  render only after their go-ahead.
- **Privacy.** No addresses, street names, phone numbers or family on screen or in captions. Client homes by
  their on-camera project name only. Phone calls only with the creative director's OK.

- **Complete thoughts only.** Never cut an explanation short to save time; let it play through.
  Scenes start and end on a finished thought (check the first/last words in `plan.json`).
  Length follows the content; if it gets long, split into two videos rather than truncating.
- **Cold open (punchline first), a creative-director favourite.** Open on the best, most relatable line from
  later in the clip (5-12 s, a finished thought), then a quick bright flash (~0.3 s, warm light-leak
  feel) that reads as "jump back", then play the story from its real start. The punchline lands again
  in context, and that second time it feels earned. Use it when the payoff line is strong but the
  natural start is slow. The cold open is the one allowed exception to "no repeated words".
  Pick the line by the same value test as pitches: a lesson or a laugh, never a teaser with no meaning.
  *How: the script step / pitch suggest it (`knowledge/toolbox.md`); on the board, `cold_open` = yes on the
  first scene. The engine allows the repeat, adds the flash + rewind sound, and `qc` checks it replays later.*
- **Hook = the people, not a graphic.** Open on a strong line, full frame (`twoshot` for two people,
  `aroll` for one), no animation.
- **Graphics land on the word, never before it.** A scene opens on the person full screen and cuts to
  the stacked layout ~0.15 s before the word the graphic shows (`beats`: `visual@beams`). Nothing
  "preloads" and waits. Every time on the board can be a word (`"at": "@beams"`, `@step one`,
  `@15#2` = second time it is said, `@truss+0.3`), so timing survives re-cuts and anyone can direct it.
  Titles arrive with the first graphic (or on their own word, `title_at: @3D`), not at scene start.
- **No idle graphics (automatic).** A graphic appears on its first move, never earlier; if it has nothing new for
  more than ~4 s it cuts back to the person and returns just before its next move (`indexer/plan.py:tighten_beats`).
  Set `"hold": true` in visual_params for a graphic that should stay up once started.
- **Leave a graphic up once it is earning it.** If the animation keeps changing with what is said
  (step 1-2-3 -> step -10 -> 15 off), stay on it. Cut back to full screen (`full@so that`) only when
  the speaker moves on. Full screen holds >= ~1.2 s and a graphic >= ~1.5 s (no strobing).
- **Every second full-screen stretch punches in 8%** (jump-cut feel); a quiet click marks each layout
  change. Whooshes are kept for location changes only.
- **Never repeat a visual idea** in the same video (carrying one diagram on across scenes with `continues` is fine). Each scene gets its own metaphor.
- **Explain the mechanism (audience favourite, keep testing).** The posted reel's most-praised moments were
  diagrams of the real thing (lights vs. trusses, plans overlaid on the floor). When a line explains how
  something works, prefer a diagram that shows it working over an abstract graphic (rings, word lists).
- **Show, don't number.** Lists of things become images (house phases, word burst), not counters.
- **One idea per scene, one focus object** in the accent colour. The "problem" colour only for conflicts.
- **Alternate themes**: `dark` (warm dark, dot texture, vignette, accent glow at the bottom) and
  `light` (brand light colour, faint grid fading out to the middle). Roughly 1 light per 3 dark.
- **Snap to A-roll** on transitional or emotional lines ("think in 3D", "lessons the hard way").
  Leave the most personal line clean: no graphic.
- **Never cut inside a continuous take** just to add energy. Change the layout instead.
- **Location changes**: default is a straight cut + whoosh (automatic whenever the source clip
  changes; layout changes in the same place only get a quiet click). Only use a cover shot (`broll_intro`) if that place was already shown earlier;
  never a silent walking shot.
- **Pauses**: leave natural pauses inside a take, unless `trim_pauses` is set for the scene; then
  pauses are removed only where a graphic/layout change hides the cut.
- **No repeated words**: scenes cut from the same take never overlap (enforced + checked).
- Shapes: 20-22 px corners, thin strokes, pills for nodes/emphasis, circles for people/dots.
- Titles change when the idea changes (`title_swap`), not on a timer.
- Every cut lands in the quietest 10 ms within ~0.3 s of the planned point, never inside a word.
- Sound: every motion gets a sound (automatic cue sheet from the plan); music is added in-app
  when posting (licensed trending audio).

## Templates (motion/src/edit/templates.tsx)

All times are seconds from the scene's planned start.

| Template | Use it for | Params |
|---|---|---|
| `Pieces` | parts of a whole, complexity, "lots of things" | `labels[]`, `at`, `arrange_at`, `multiply_at`, `caption`, `caption_at` |
| `StackHouse` | sequences/phases, "step 1-2-3", hidden prerequisite | `steps[4]`, `step_times[4]`, `reveal_at`, `reveal_label`, `link_at`, `link_label` |
| `Ceiling` | a specific technical conflict (example of a domain diagram) | `at`, `hit_at`, `cut_at` |
| `Radial` | considerations / factors around one idea; "more X = more Y" | `center`, `nodes[]`, `node_times[]`, `more_at`, `more_count` |
| `EndCard` | close | `dur`, `line1`, `line2`, `size` |
| `Showcase` | real proof: b-roll of details/objects in a rounded frame | `clips[{file,in,dur,at,label,x,zoom}]` |
| `PlanOverlay` | two sources that must agree; conflict, then fix | `a`, `b`, `a_at`, `b_at`, `overlay_at`, `mark_at`, `mark`, `move_at`, `move_label` |
| `WordBurst` | "thousands of things": many items popping on, accelerating | `words[]`, `at`, `end` |
| `Chain` | one decision rippling into later steps | `steps[]`, `at`, `first_at`, `ripple_at` |
| `Compare` | two options, one wins (any business: old way vs new way, DIY vs pro) | `left`, `right`, `left_items[]`, `right_items[]`, `at`, `item_times[]`, `pick` (left/right), `pick_at` |
| `BeforeAfter` | a change or result: the problem state wipes to the fixed state | `before`, `after`, `before_note`, `after_note`, `at`, `flip_at` |
| `Quote` | a strong line worth reading (speaker or client), revealed word by word | `quote`, `who`, `emph`, `at`, `reveal_s` |
| `Stat` | one number that matters, counting up | `value`, `prefix`, `suffix`, `label`, `at`, `count_s`, `decimals` |
| `FloorPlan` | explain a layout change from above: rooms, a wall moving, beams, windows, callouts (audience favourite type: shows the mechanism) | `rooms[{id,label,x,y,w,h}]` in feet, `at`, `changes[{at,room,x,y,w,h,label}]`, `beams[{at,x1,y1,x2,y2,label,count}]`, `windows[{at,room,side (top/bottom/left/right or north/south/east/west; north = up),label}]`, `marks[{at,x,y,text}]`, `continues` |

A scene may reuse the previous scene's diagram with `"continues": true` (same plan, already drawn, adding to it);
that is one visual idea carried on, not a repeat.

`Ceiling` and `PlanOverlay` are construction-specific examples of domain diagrams; the rest work for any business.
All template colours come from the brand (`brand.json` -> theme `pal`), never hard-coded.

`StackHouse` also takes `break_at` / `break_label` (a later step knocked out of place).
Any time param can be a word trigger (`"@word"`). Board columns `beats`, `full` (`aroll` or
`twoshot x=0.45`) and `title_at` control the full screen <-> graphic rhythm.
Layouts: `stacked`, `aroll`, `twoshot` (two people, big 1:1 frame), `card`.

Adding a template: write it in `templates.tsx`, register it in `TEMPLATES`, add its sound cues in
`indexer/plan.py:template_cues`, and document it in this table.

## Quality gate (indexer/qc.py)

Length matches plan; loudness -16..-12 LUFS; true peak <= -0.5 dBFS; no black frames; no frozen
picture > 2.5 s; opening not silent; no cut inside a word. Anything marked WARN is reviewed before
a human sees the cut.
