# Instructions for any AI agent working in this repo

This file is for every agent: Claude Code, Codex, Grok, Gemini, or anything later.
Read `SPEC.md` first. It is the source of truth. If this file and SPEC.md disagree, SPEC.md wins.

**First time here?** If `.venv` or `.env` does not exist yet, the person is setting up. Follow
`SETUP.md` step by step with them before anything else. Explain each step in plain words; they may not
be a programmer.

## Hard rules

1. **Never modify, move, rename, or delete anything in the raw footage folder** (`paths.raw` in
   `config/settings.yaml`). Read only.
2. Ask the human before installing anything system wide. Python packages go in `.venv` only.
3. Never send frames or transcripts from a `local_only` session to a cloud model.
4. Never commit `.env`, API keys, the database, or cache files.
5. Index once. Do not reprocess a file unless the human asks (`--force`).
6. Nothing is ever deleted from the index. Tiers and retake flags inform; they never hide footage.
7. **Agents are cloud models too.** Do not print or read transcripts, frames, or descriptions
   from `local_only` sessions into your own chat. Work with counts, timings, and ids instead,
   or ask the human to spot-check.
8. **Content privacy** (`indexer/privacy.py`): never put an address, street name, house number, phone
   number, or anything about the creator's family into a video, title, caption, graphic or pitch, and
   never echo them in chat. Client homes or businesses only by a name said on camera, else generic
   ("a client home"). Phone calls only when the conversation is the content, and flagged for the creative
   director's OK. Moments are flagged by describe (`moments.sensitive`); QC checks it.
9. **Propose before you produce.** The AI pitches and writes a content plan; the creative director
   develops the idea; nothing is rendered or posted until they say go. Never chain straight to a render.
   The same goes for revisions: when the creative director gives notes, explain the plan for the changes
   first, then edit and re-render on their yes.
10. **Check before you send a render.** Look at it the way a viewer will:
   - a frame from every beat, and every on-screen card at its start, middle and end: no text over a face,
     nothing in the right ~230 px (Instagram buttons);
   - captions against the transcript: no line clipped mid-word or mid-thought, wrong words fixed;
   - audio section by section (e.g. loudness every 10 s), not just overall, and every joined clip the same
     format (stereo, 48 kHz). A mono clip can break a whole reel's audio;
   - phone preview under 30 MB; post the full-quality file, never the preview.
   Say plainly what you checked and what you couldn't (you can't hear audio; ask the human to listen).
11. **Keep the Cuts folder to finals only.** Once the creative director approves a final, offer to delete its
   drafts and `_phone`/`_preview` copies (they can be rebuilt from `recipes/` or `projects/`). Ask before deleting.
12. **Creative director taste lives in `taste/`.** Read `taste/creative_director.md` and `taste/brand_voice.md`
   before pitching, planning or editing. Who the creator is lives in `config/settings.yaml` -> `creator`.

## How the system is organised

- `config/settings.yaml`: the creator profile (name, niche, audience), folders, thresholds. The only file
  with machine-specific paths.
- `config/providers.yaml`: which AI model does which job. Switching models means editing this file only.
- `taste/`: the creative director's taste, in plain markdown. Any human filling that role edits these.
- `knowledge/`: craft library (storytelling, scripting, editing, toolbox). Never name or quote outside creators
  there. Who-taught-what lives in `research/` (git-ignored). The creative director outranks it.
- `docs/style/`: the visual style guides (`stacked-explainer.md` is the edit system, `clean-editorial.md` the look).
- `brands/<slug>/brand.json`: colours, font, logos per brand. `demo-blue` is the starter.
- `indexer/`: the Python package. Run with `.venv\Scripts\python -m indexer <command>`.
- `motion/`: Remotion project (React) that renders the graphics and the final edit.
- `ingest.ps1`: optional; copies a camera card into the raw folder, then runs the indexer.

## Commands

```
.venv\Scripts\python -m indexer run                       # all steps, everything not yet done
.venv\Scripts\python -m indexer run --new-only            # only files new this run (ingest.ps1 uses this)
.venv\Scripts\python -m indexer run --limit 3             # register 3 new files and run them through
.venv\Scripts\python -m indexer run --steps segment,frames --ids 1,2,3   # chosen steps / files
.venv\Scripts\python -m indexer run --steps describe --dry-run  # write what WOULD be sent, send nothing
.venv\Scripts\python -m indexer status                    # counts per step
.venv\Scripts\python -m tests.test_retakes                # retake logic tests
```

Steps, in order: register, sessions, proxy, transcribe, segment, frames, describe, retakes, export.

New shoot days start as `local_only` (nothing goes to a cloud model). The human switches a day to `cloud_ok`
in `sessions.xlsx` (in the exports folder) so it can be described and pitched.

Token cost (see `python -m indexer.usage [--days 30]`, logged per call to `db/usage.csv`):
- describe sends 20+ waiting moments through the Anthropic Batch API (half price; usually minutes, rarely
  up to 24 h). `run --no-batch` = one call at a time. An interrupted batch is collected on the next run
  (`db/batch_pending.json`). Threshold: `vision.batch_min` in `config/providers.yaml`.
- Fix-up retries pass the correction as `describe_frames(..., fix=...)`, never by gluing it onto the prompt:
  the long prompt is cached, so the retry re-reads it at ~5% of the price.
- Simple text jobs (postkit captions, revise notes) use the `light` job (cheaper model, low effort). Heavy
  thinking (pitch, script, draft, select) stays on `board`.

## Machine notes

- Windows Smart App Control can block PyAV's DLLs. `indexer/transcribe.py` works around it by reading the
  WAV itself; do not "fix" this by turning Smart App Control off.
- Proxies try NVIDIA decode + encode first; CPU fallback is automatic. Transcription uses the GPU when
  `transcribe.device: cuda`; set `cpu` on machines without an NVIDIA card.
- Motion graphics: Remotion project in `motion/`. Node.js is a PORTABLE copy (not installed system-wide) at
  `paths.node` in `config/settings.yaml`; put it first on PATH, then
  `npx remotion render src/index.ts <CompositionId> <out.mp4>` from `motion/`. Use the logo files in the
  brand folder; never retype a wordmark in a font.
- End-card sign-off with the creator's name: composition `Name-Signature`. Write
  `{"name": "First Last", "cta": "Follow for more"}` to a JSON file and pass `--props=<that file>`
  (inline JSON props break on Windows).

## Making a video, step by step

- Ideas: `python -m indexer.pitch --session <N>` (or `--all-new`) - AI pitches concepts from a shoot day
  -> `concepts` table + `<Concepts>\<date>_day<N>.md`. Proposals only.
- Proposal: `python -m indexer.make --concept <id> [--seconds 45-80] [--notes "..."]` = steps 0-1 below plus a
  readable content plan (`<Concepts>\<slug>_plan.md`). NO render. The creative director reacts; story notes go back
  through `make --concept <id> --slug <slug> --notes "..."`, look notes through `indexer.revise`.
- Only after the go-ahead: `python -m indexer.make --render <slug>` (render + QC + posting kit).
- Creative-director notes (on the plan or after watching): `python -m indexer.revise <slug> "notes in plain words"`
  (validated board edits, logged; each note is tagged `video` / `template` / `brand`; only `brand` notes come
  back as PROPOSED rules for a human to accept, the others are logged with their scope).
- New brand: `python -m indexer.brand new <slug> --name "..." --logos <folder> [--accent #hex]`, review
  `brands/<slug>/brand.json`, then use `--brand <slug>` (or set `paths.brand` in settings).
- Full edits step by step:
  0. `python -m indexer.select --concept <id>` - AI picks whole spoken sentences -> `projects\<slug>\ranges.json`.
  1. `python -m indexer.draft <slug> --ranges projects\<slug>\ranges.json --concept "..."` - an AI
     (provider set in `config/providers.yaml` -> `board`) fills the planning board from the style guide,
     the decisions log and an approved example board (the newest board in the Boards folder, if any).
     Word triggers are checked against the transcript. `--dry-run` shows the prompt and sends nothing.
     Never for local_only footage on a cloud model.
  2. A human edits the board (`<Boards>\<slug>.xlsx`) if needed.
  3. `python -m indexer.plan <slug> --brand <brand>` renders, levels, writes `<slug>_POST.mp4` (post this),
     a phone preview, and runs QC (technical + taste checks). `python -m indexer.qc <slug>` = taste checks only.
     `python -m indexer.qc <slug> --frames` also LOOKS at the phone preview: frames just before/after every cut
     and graphic entry go to the vision model (faces covered, clipped/overlapping text, flashes, graphic before
     its word) -> WARN/FAIL lines in `projects\<slug>\qc_frames.txt`. Refuses cloud models for local_only
     footage; `--dry-run` grabs frames and shows the prompts without sending.
  4. `python -m indexer.postkit <slug>` - caption + hashtags (`<slug>_POST_caption.txt`) and a cover image.
  New creative-director notes: log them in `taste/decisions_log.md`, add the rule to the style guide,
  and if it can be measured, add a check to `indexer/qc.py:taste`.
  Read `docs/style/stacked-explainer.md` first. Sound effects live in `assets/sfx/`
  (`python -m indexer.sfx` regenerates them).
- Shoot scripts (before filming): `python -m indexer.script --topic "..."` writes talking points and a shot list.
- Rough cuts (simple, no graphics): `python -m indexer.roughcut recipes\<name>.json` writes a vertical MP4,
  `.fcpxml` and `.srt` to the Cuts folder.
- Toolbox: `knowledge/toolbox.md` lists named story/edit/design tools (status approved/candidate/parked). Pitch,
  script and draft read it and name the tools they use. Cold open is built in: board column `cold_open`.
- Studying other creators: `python -m indexer.study [files, folders or links] [--creator name]`. Links
  (YouTube, public Instagram/TikTok) download with yt-dlp for private study only; never repost.
  Writes `research/studies/<creator>_<video>.md` (PRIVATE, git-ignored, may name the creator) and appends generic
  `adopt` techniques to `knowledge/study_candidates.md` - no names, no quotes, each "candidate (not approved)".
  `python -m indexer.study --compare [...]` = side-by-side table with your own `_POST` renders as baseline.
- `sessions.xlsx` in the exports folder is edited by humans (label, project, privacy, notes, confirmed).
  Every export reads those edits back first.

## Human in the loop

Every approve, reject, or redirect from a creative director is saved to the `feedback` table
and appended to `taste/decisions_log.md`, with who decided and why. Propose edits to the
taste files from that log; a human approves before they change.
