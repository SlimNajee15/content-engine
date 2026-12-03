# First-time setup (for the AI agent to walk a person through)

The person is a creator, not necessarily a programmer. Do one step at a time, say what it does in plain
words, and check it worked before moving on. Ask before installing anything system wide (rule 2 in AGENTS.md).
Never ask the person to paste an API key into chat: they paste it into the `.env` file themselves.

## 1. Check the computer

- Windows 10/11. (macOS/Linux are untested; the Python side should work, `ingest.ps1` and the `.cmd` paths won't.)
- Run `nvidia-smi`. If it prints a graphics card, this machine gets the fast GPU path. If not, plan on
  `transcribe.device: cpu` in step 4 (slower, still works).
- Check `git --version`, `py -3.11 --version` (or `python --version`) and `ffmpeg -version`.
  Missing ones, with the person's OK:
  - Python 3.11: `winget install Python.Python.3.11`
  - ffmpeg: `winget install Gyan.FFmpeg` (then open a new terminal so it is on PATH)
  - Git: `winget install Git.Git`

## 2. Python packages (inside the repo only)

```
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install -r requirements-gpu.txt      # only if nvidia-smi worked
```

## 3. Node.js for the motion graphics (portable, nothing installed)

Download the official zip `https://nodejs.org/dist/v26.13.1/node-v26.13.1-win-x64.zip`, unzip it, and put its
contents in the folder named by `paths.node` in `config/settings.yaml` (so `node.exe` and `npx.cmd` sit directly
in that folder). Then, from `motion/`, with that folder first on PATH: `npm ci`.

## 4. Who you are and where things live (`config/settings.yaml`)

Interview the person, then fill in:
- `creator`: their name (for the end card), one word for who's on camera (`who`), their niche, their audience,
  and words for niche hashtags. Keep it short and in their words.
- `paths`: where their raw footage lives (an existing folder they film into or copy to; it is only ever read),
  a cache folder on a disk with ~50 GB free and NOT inside Dropbox/OneDrive/iCloud, and an exports folder they
  can open easily (Boards, Cuts and Concepts are created next to it).
- `transcribe.device: cpu` if there is no NVIDIA card. `transcribe.language`: their language code, or null.

## 5. API key

Copy `.env.example` to `.env`. Tell the person to get a key at console.anthropic.com (Settings -> API keys,
add a few dollars of credit) and paste it after `ANTHROPIC_API_KEY=` in `.env` themselves, then save.
Check it is set without printing it:
`.venv\Scripts\python -c "import os,dotenv;dotenv.load_dotenv('.env');print('key set' if os.getenv('ANTHROPIC_API_KEY') else 'missing')"`

## 6. Their taste and brand

- Fill `taste/brand_voice.md` by interview: who they are, values, expertise, 3-5 content pillars.
- Read `taste/creative_director.md` with them. It ships with starter rules; keep, change or delete each.
  Fill "Why we make these videos" and "Brand on screen".
- Brand: if they have logo files, `python -m indexer.brand new <slug> --name "..." --logos <folder> [--accent #hex]`,
  review `brands/<slug>/brand.json` with them, and set `paths.brand: <slug>`. Otherwise copy `brands/demo-blue`
  to a new slug and change the name and the accent colour.

## 7. First test (small)

1. Have them put 2-3 short clips (a few minutes total) in the raw folder.
2. `.venv\Scripts\python -m indexer run --limit 3`, then `.venv\Scripts\python -m indexer status`.
   Describe will be skipped: new shoot days are `local_only`.
3. Open `sessions.xlsx` in the exports folder with them. If they're happy for that day to go to the cloud
   model, set privacy to `cloud_ok`, save, then `.venv\Scripts\python -m indexer run`.
4. Open `moments.xlsx` together and check a few moments look right.
5. `.venv\Scripts\python -m indexer.pitch --session 1 --min-words 100` (short test day, so a low word floor) and read the pitches together. That's the engine working.

From here, follow "Making a video, step by step" in AGENTS.md. Propose before producing, always.
