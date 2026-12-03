# Content Engine

Turns your raw camera footage into finished short-form videos, with you in charge of every creative call.

**What it does**
- **Indexes your footage.** Transcribes everything, cuts it into moments, and describes each one, so you get a
  searchable spreadsheet of every usable line and shot.
- **Pitches video ideas** from a shoot day. Each idea teaches something real, and it cites the exact lines you said.
- **Writes a content plan** for the idea you pick: hook, story beats, which clips, which graphics. Nothing is
  edited until you say go.
- **Edits the video**: vertical 9:16 with captions, motion-graphic explainers, b-roll, sound effects and an
  end card, then checks its own work (no text over faces, no clipped words, clean audio).
- **Writes the post**: a caption, hashtags and a cover image.
- **Learns your taste.** Every note you give is saved in plain files (`taste/`), so the next video starts smarter.

It works with any niche. You tell it who you are and who you're talking to during setup.

## What you need

- A Windows PC with 16 GB of RAM. An NVIDIA graphics card makes it a lot faster, but it isn't required.
- [Claude Code](https://claude.com/claude-code). It does the setup with you and runs the engine when you ask.
- An Anthropic API key with some credit. The engine's AI steps cost cents to a few dollars per shoot day
  (`python -m indexer.usage` shows exactly what you've spent).
- Your footage in a folder on your computer. The engine only ever reads it and never changes or deletes it.

## Get started (about 30-60 minutes, once)

1. Copy this page's link from your browser's address bar. You don't need a GitHub account.
2. Open Claude Code. In the Claude desktop app, open the Code tab. Choose a folder like `Documents` and paste this:

   > Clone this repo into my Documents folder and open it: `<paste the link here>`. Then read AGENTS.md and
   > SETUP.md and walk me through first-time setup one step at a time. I'm not a programmer, so explain each
   > step in plain words and ask before installing anything.

3. Answer its questions. It installs what's missing (with your OK), asks about you and your audience, helps you
   add your API key (you paste the key into a file yourself, never into chat), and runs a small test on 2-3 clips.

## Everyday use

Just talk to Claude Code inside this folder:

- "I copied today's footage in. Index it."
- "Pitch me videos from yesterday's shoot."
- "Write the content plan for idea 3."
- "Looks good, render it." / "Make the hook shorter and move the title off my face."
- "Write me a shoot script for a video about ___."

It follows `AGENTS.md`: it always proposes before it renders, it keeps addresses, phone numbers and family out of
your videos, and it never touches your original footage.

## Getting updates

When there's a new version, tell Claude Code: "Pull the latest version of the engine." Your own settings, taste
files and projects stay yours. If an update touches the same file you edited, it will ask how to merge.

## Privacy

- Shoot days start as **local only**: nothing leaves your computer until you mark that day `cloud_ok` in
  `sessions.xlsx`.
- Your API key lives in `.env`, which is never uploaded to GitHub.
- Your footage, database and renders stay on your computer. They are never part of this repo.

## Credits and license

Built by Mark Dorsey with Claude Code. Free to use for your own content; please don't resell or repost it as your own.
Motion graphics use [Remotion](https://www.remotion.dev): free for individuals and companies of up to 3 people,
larger companies need a [Remotion license](https://www.remotion.dev/license).
