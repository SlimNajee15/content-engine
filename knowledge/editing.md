# Editing as six small jobs

Status: `candidate` unless marked. Our own rules in `docs/style/stacked-explainer.md` and
`taste/decisions_log.md` come first.

| Job | What it produces | Where it lives here |
|---|---|---|
| 1. Cut | whole spoken sentences, source timecodes kept, raw never touched | `indexer.select` (word timings from the index; `split_long`) |
| 2. Beat map | each beat: what is said, what is on screen, its role and its job for the viewer | the board (`Boards/<slug>.xlsx`), `indexer.draft` |
| 3. Look | design tokens and templates | `brands/<slug>/brand.json`, `motion/src/edit/templates.tsx` |
| 4. Motion | timing tied to the word | word triggers, `tighten_beats` |
| 5. B-roll, effects, sound | real footage first, SFX tied to graphics, levelled mix | `Showcase`, `indexer/plan.py` cues + loudnorm |
| 6. Check | technical, taste, privacy, and the actual frames | `indexer.qc` |

## Beat purpose
Every beat has a job for the viewer. If you can't name it, cut the beat.
- **Establish:** where we are and what we're looking at.
- **Prove:** show the thing being claimed (real footage beats a graphic of it).
- **Clarify:** a diagram that shows how it works (our audience's favourite, `approved`).
- **Reveal:** the after, the hidden detail, the number.
- **Tension:** the problem, the risk, what goes wrong if you get it wrong.
- **Bridge:** carry the viewer to the next idea.

Don't add a graphic just because a number was said. Add it when seeing it makes the idea click.

## Look before motion
1. Agree on the look with 2-4 references the creative director actually likes. Our own approved reels come
   first, outside examples second. Write down observed features (hierarchy, scale, margins, contrast,
   text density, mobile legibility) separately from guesses about why they work.
2. Show **3 test stills on real footage** before animating anything: a title, the main diagram, the payoff
   frame. Check that no face is covered and no text is clipped.
3. Build **one** motion prototype and get it approved, then apply it everywhere.
4. Stills can't show timing. Keep motion references as short clips with notes: when it enters, how fast it
   settles, how long it holds, how it exits, and which word it lands on.

## Motion rules we already proved (`approved`)
- A graphic appears on its word, never before it. Idle graphics cut back to the person.
- No flash shorter than about 1.2 s.
- One visual idea per video; a diagram can carry on across scenes.

## The check
- Check the **rendered video**, not just the plan: frames around every cut and every graphic entry
  (faces covered, text clipped or overlapping, flashes, a graphic early or late, repeated words).
- Separate passes: timing/graphics, then people/continuity, then facts and privacy.
- Fix only the broken stretch when possible instead of re-rendering everything.
- Test the checker with a planted mistake before trusting it.
- A human listens with headphones before posting. Frames can't judge a mix.

## Real footage first
Search our own indexed footage before anything else. A clip must actually show what it sits under, or be
clearly illustrative. Never use generated footage as if it were a real project, material or client. Keep
natural site sound when it adds meaning.

## Feedback goes to the narrowest layer
When the creative director gives a note, decide its scope before writing a rule:
- **video:** only this edit (a late title on one scene).
- **template:** how one graphic behaves (a FloorPlan label overlap).
- **brand:** every video (graphics never sit idle).
Only brand-scope notes become style-guide rules. A wrong number needs a fact check, not a design change.
