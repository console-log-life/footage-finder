# Footage Finder
 
Built by Apeksha Jain (LinkedIn: https://www.linkedin.com/in/apeksha-jain-b95169295/)
 
Search a library of videos by **meaning**, not keywords, and click a result to jump
the player straight to that moment.
 
Describe what you half-remember — *"why not just study space rocks that have
already fallen to the ground"* — and it finds the two interviews where scientists
explain why an asteroid sample beats meteorites, even though neither of them says
"space rocks" or "fallen to the ground". Matching is on meaning, not on text, so you
do not have to recall the phrasing.
 
Everything runs locally. No paid APIs, no API keys.
 
![Footage Finder: a search result list beside the video player](docs/screenshots/desktop-1280x800.png)
 
**Demo (2 min):** search across three NASA interviews, jump to a moment, export a clip.
 


https://github.com/user-attachments/assets/45b6d83f-0636-43e0-b1de-342eaefa726a


 
### Results at a glance
 
| Test | Footage | Queries | Top-1 | Top-3 |
|---|---|---|---|---|
| Real footage | 3 public NASA interviews, ~28 min, 69 chunks | 15, written without seeing the transcript | **8/15 (53%)** | 11/15 (73%) |
| Test sample | 1 scripted 3-min video, 7 chunks | 10, drafted from its transcript | 7/10 (70%) | 10/10 (100%) |
 
The NASA test is the honest headline; the sample test is easier and its top-3 is
close to what guessing would score. Details are in [Evaluation results](#evaluation-results)
and [Real-footage test](#real-footage-test-nasa-interviews).
 
**Features:** search across a library of videos · click a result to jump there ·
export a moment as an MP4 clip · export all matching moments as CSV · runs offline.
 
---
 
## Why
 
Finding one moment inside long footage means scrubbing back and forth until you
hit it. That is slow for anyone, and it is a daily cost for editors and content
teams working through interviews, lectures, podcasts and recorded calls.
 
Keyword search does not rescue you, because it only matches words you can still
remember exactly. You rarely can. You remember that someone explained the refund
delay, not that they said "processing window". Searching by meaning lets you
describe the moment loosely and still land on it.
 
---
 
## How it works
 
```
                        ┌──────────────────────────────────────────┐
   your videos ────────►│  faster-whisper  (local, CPU, int8)      │
                        │  speech  ->  timestamped segments        │
                        └────────────────────┬─────────────────────┘
                                             │  segments cached as JSON
                                             ▼
                        ┌──────────────────────────────────────────┐
                        │  chunker.py                              │
                        │  ~30s sliding windows, 5s overlap        │
                        │  e.g. a 10-min interview -> ~23 chunks   │
                        └────────────────────┬─────────────────────┘
                                             ▼
                        ┌──────────────────────────────────────────┐
                        │  sentence-transformers all-MiniLM-L6-v2  │
                        │  each chunk  ->  384-dim vector          │
                        └────────────────────┬─────────────────────┘
                                             ▼
                        ┌──────────────────────────────────────────┐
                        │  ChromaDB (persistent, cosine space)     │
                        │  vector + {start, end, text}             │
                        └────────────────────┬─────────────────────┘
                                             │
   "how does the laser work?" ──► same embedding model ──► nearest neighbours
                                             │
                                             ▼
   ┌───────────────────────────┐      ┌──────────────────────────────┐
   │  Next.js UI  :3000        │◄────►│  FastAPI  :8000              │
   │  library / search / player│ JSON │  /search /videos /clip ...   │
   └───────────────────────────┘      └──────────────────────────────┘
            │
            └─► clicking a result sets video.currentTime = result.start
```
 
The whole trick is that the query and the chunks go through the **same** embedding
model, so they land in the same vector space and can be compared by cosine
distance. There is no keyword index anywhere in this project.
 
---
 
## Setup (once)
 
Requires Python 3.12 and Node 20+. Python 3.15 will **not** work — torch and
ctranslate2 have no wheels for it yet.
 
**Clone to a short path on Windows.** torch ships license files nested deeply
enough that a long clone path pushes them past the 260-character `MAX_PATH` limit.
Installing into a clone at an 87-character path failed partway through with
`OSError: [Errno 2] No such file or directory: ...cudnn_frontend...`, leaving torch
installed and `faster-whisper`, `chromadb` and `sentence-transformers` missing.
`pip check` still reported "No broken requirements found", so the breakage only
showed up on import. `C:\dev\footage-finder` is safe; a path buried under
`AppData\Local\Temp\...` is not.
 
```powershell
git clone https://github.com/console-log-life/footage-finder.git
cd footage-finder
 
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
 
cd frontend
npm install
Copy-Item .env.local.example .env.local
```
 
Index each video once, by path. Indexing by path (rather than uploading through the
UI) also lets the app cut clips from the original file:
 
```powershell
cd backend
..\.venv\Scripts\python.exe scripts\ingest.py path\to\your_video.mp4
```
 
The NASA interviews used for testing are listed, with download links, in
`datasets/README.md`.
 
---
 
## Running it
 
Two commands, in two terminals.
 
**Backend**
 
```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```
 
Add `--reload` if you are editing backend code, but note it runs a second watcher
process. On an 8GB machine that extra process is enough to get the server killed
under memory pressure, so it is left off by default.
 
**Frontend**
 
```powershell
cd frontend
npm run dev
```
 
Open <http://localhost:3000>, choose a video, wait for indexing, then search.
Clicking any result seeks the player to that timestamp.
 
### CLI, without the UI
 
```powershell
..\.venv\Scripts\python.exe scripts\search_cli.py "how did you fix the duplicate payment bug"
..\.venv\Scripts\python.exe scripts\search_cli.py          # interactive
..\.venv\Scripts\python.exe scripts\eval.py                # accuracy numbers
```
 
Useful ingest flags: `--force` re-transcribes, `--reindex-only` rebuilds chunks and
embeddings from the cached transcript (fast — use this after changing chunk sizes).
 
---
 
## Clip export
 
Finding the moment is only half the job for an editor; they then have to get it out
of the file. Two endpoints do that.
 
`POST /clip` cuts one moment from the original video and returns an MP4:
 
```powershell
curl.exe -X POST http://127.0.0.1:8000/clip -H "Content-Type: application/json" `
  -d '{"video_id":"OSIRIS-REx_Interview_Tim_Haltigin","start":199.54,"end":231.59,"padding_seconds":2}' `
  -o clip.mp4
```
 
Cutting is done with [PyAV](https://pyav.org) (no ffmpeg binary needed). A stream
copy is tried first because it is near-instant, but it can only start on a
keyframe; if the nearest keyframe is more than 0.25s before the requested start,
that clip alone is re-encoded so the cut lands where it was asked to. The response
headers `X-Clip-Method` and `X-Clip-Duration` say which happened.
 
Only videos the server still has the original file for can be clipped — in
practice, the ones ingested by path with `scripts/ingest.py`. Anything else gets a
409 explaining why, rather than a broken download. Clips are written to
`backend/data/clips/`, which is gitignored.
 
`GET /moments/export?query=...&format=csv|json` runs the search and returns the hits
as a list — filename, video_id, start, end, score, text — for pasting into a shot
list or a spreadsheet.
 
In the UI, each result has a **Download clip** link, and **Export moments (CSV)**
sits above the result list.
 
---
 
## Test footage
 
Interview footage: NASA's Goddard Space Flight Center (OSIRIS-REx Interview
Clips) — <https://svs.gsfc.nasa.gov/cgi-bin/details.cgi?aid=12347>
 
Three interview clips, about 28 minutes in total, are used to test the system on
real footage rather than on material made for it. **The video files are not
included in this repo**; `datasets/README.md` records what they are and where to
get them.
 
This project was tested on public NASA interview footage. NASA has not reviewed,
approved or endorsed this project.
 
---
 
## Test sample
 
`sample/sample.mp4` is the 3-minute portrait video that `backend/eval.json` (the
first table in [Evaluation results](#evaluation-results)) was measured on. The file is gitignored, so you will need to supply your own.
 
It is AI-generated speech read from a script: a student walks through a UPI-style
payment wallet called "PayLite" and a duplicate-payment bug fixed by making a
webhook handler idempotent. **Both the voice and the story are synthetic test
material, not a record of real work.**
 
It is also what the queries in `backend/eval.json` are written against. Asking
*"how did you stop users being billed more than once"* returns the passage about
storing a payment ID to ignore repeated webhooks, without "billed" or "more than
once" appearing anywhere in the transcript — which is the behaviour the whole
project exists to demonstrate.
 
See `datasets/README.md` for recording what any further footage is and where it
came from.
 
---
 
## Evaluation results
 
`backend/eval.json` holds 10 queries with expected time ranges. A result counts as
correct when its window overlaps the expected range. Run it with:
 
```powershell
.venv\Scripts\python.exe backend\scripts\eval.py
```
 
Measured on the 3-minute sample (27 segments, 7 chunks), `small` transcript:
 
```
Top-1 accuracy: 7/10 = 70%     <- the headline number
Top-3 accuracy: 10/10 = 100%
  paraphrase  top-1 5/8  top-3 8/8
  keyword     top-1 2/2  top-3 2/2
```
 
8 of the 10 queries are paraphrases reusing none of the words spoken in the video.
That is the part worth caring about: it shows matching by meaning, not by text.
 
### What makes these numbers softer than they look
 
**The score moves when you rebuild the index, with nothing else changed.**
ChromaDB's HNSW graph construction is not deterministic. Re-indexing the identical
transcript and re-running the identical eval gives a different top-1 on some
rebuilds: over 6 rebuilds of one configuration, 6/10 five times and 7/10 once. So a
one-point difference between two configurations is noise, not evidence. Every
number here is the value seen on the majority of rebuilds.
 
**The numbers above come from the `small` model, but the default is `base`.**
`WHISPER_MODEL` defaults to `base` because this 7.7GB development machine often has
under 1GB free and `small` has failed to load on it. `base` transcribes worse and
costs about one top-1 point:
 
| configuration | top-1 | top-3 |
|---|---|---|
| `small`, no vocabulary prompt, no merging | 7/10 | 9-10/10 (unstable) |
| `base` + vocabulary prompt + merging + de-dup | 6/10 | 10/10 |
| **`small` + merging + de-dup** (what the table above reports) | **7/10** | **10/10** |
 
If you have the RAM, set `WHISPER_MODEL=small` in `backend/.env` and re-ingest.
`small` *with* the vocabulary prompt has never been measured and is the most likely
configuration to beat all of these.
 
---
 
## Real-footage test (NASA interviews)
 
The numbers above come from a video made for this project. This one does not.
 
A 15-query test over about 28 minutes of real interview footage — three
OSIRIS-REx clips, 69 chunks of the 76 in the index.
 
> **Status of `backend/evals/nasa.json`:** Queries were written without looking at
> the transcript, from NASA's chapter titles. Expected ranges are NASA's
> published chapter markers.
 
```
Top-1 accuracy: 8/15 = 53%     <- the headline number
Top-3 accuracy: 11/15 = 73%
  paraphrase  top-1 6/13  top-3 9/13
  keyword     top-1 2/2   top-3 2/2
```
 
Run it with:
 
```powershell
.venv\Scripts\python.exe backend\scripts\eval.py --eval-file evals\nasa.json
```
 
**This is the more honest number, and it is lower.** Two things make it harder
than the sample-video test, and both are closer to real use:
 
- The queries were written without reading the transcript, so they do not reuse
  the vocabulary the index contains. "Space rocks that have already fallen to the
  ground" has to reach a passage that says *meteorites*.
- Three people discuss the same mission, so a plausible-sounding answer from the
  wrong interview is a real failure mode. Scoring requires the right video **and**
  an overlapping time range.
 
Expected ranges run from one NASA chapter marker to the next, so they are chapter
boundaries rather than tight answer spans. Each range was checked to contain text
that genuinely answers its query; none were adjusted.
 
Of the four queries that miss at top-3, two are found at rank 5 — only 2 of 15
are missed entirely within five results. The two genuine failures are instructive:
one asks how to steer a probe around something with "almost no pull", where the
footage says "the gravity field is incredibly low", and one targets the shortest
accepted range in the set, 19 seconds against a 30-second chunk window.
 
---
 
## Limitations and honesty
 
- **Transcript-only. There is no visual understanding at all.** If something is
  shown on screen but never spoken about, it cannot be found. "Find the part with
  the red car" will fail unless someone says "red car".
- **The sample's top-3 number is weak evidence.** That video produces only 7 chunks, so
  returning 3 of them covers close to half the video. Scoring 100% on top-3 here is
  near what guessing would achieve. Top-1 at 70% is the meaningful figure, and it
  moves by a point between index rebuilds on its own.
- **`eval.json`'s expected ranges were checked against transcript segment
  timestamps and audio pause boundaries, not against the footage frame by frame.**
  More importantly, the queries were written *from the same transcript the system
  indexes*, so they use the vocabulary the index already contains. Real users
  phrase things in ways nobody anticipated, so true accuracy will be lower
  than 70%.
- **The sample video is AI-generated speech read from a script, and its content is
  fictional.** The "duplicate payment bug" story in it was written as test material.
  It is an illustrative example, not an account of a real incident, and nothing in
  it should be read as a record of work actually done. The audio is also unusually
  easy: clear, evenly paced, no crosstalk, no accents, no background noise. Real
  footage transcribes noticeably worse, and search quality is capped by transcript
  quality.
- **Transcription errors propagate into search.** The `small` model misheard
  "Razorpay" as "RazerPay", "RAG" as "Regie", and "real features" as "reel
  features". Those words are effectively unsearchable.
- **The library has no owner, no auth and no quotas.** Anyone who can reach the
  API can add to it or delete from it. `DELETE /videos/{id}` removes a video's
  chunks, its uploaded copy and its cached transcript, with no undo and no
  confirmation step.
- **A video can be indexed but not playable.** The index lives on the server; the
  browser plays local files through object URLs, which die on reload. After a
  refresh, search still works but results point at files the page can no longer
  open until you pick them again. The UI says which file it needs.
- **Small scale.** Tested with 4 videos and 76 chunks in ChromaDB. Nothing here is
  tested at hundreds of videos or thousands of hours.
- **Reloading the page loses the video.** The browser plays the file from an object
  URL held in memory; the backend never serves the video back. The index survives,
  the playable file does not.
- **Scores are low in absolute terms** (0.2–0.6). MiniLM was trained for symmetric
  sentence-pair similarity, so a short question against a 450-character chunk
  scores low even when correct. Treat the ranking as meaningful and the absolute
  number as not.
- **Upload blocks for minutes, and it gets worse with length.** Transcription is
  synchronous and CPU-bound, running `base` on CPU by default. Measured on this
  machine: 180s of video took 31-54s with `base` and 177-243s with `small`. That is
  roughly 1-1.5x realtime for `small`, so a 20-minute video means a 20-minute wait
  with the browser tab blocked. There is no job queue, no progress stream and no
  cancel. The default is `base` for memory reasons, which is the faster and less
  accurate of the two.
- **Memory-tight on an 8GB machine.** Whisper and torch do not comfortably coexist,
  so `sentence_transformers` is imported lazily, thread counts are capped, and
  Whisper is released after transcription. If you see `mkl_malloc` or `OpenBLAS`
  allocation errors, close other applications or set `WHISPER_MODEL=base`.
 
---
 
## Project layout
 
```
footage-finder/
├─ sample/sample.mp4            your video (gitignored)
├─ datasets/README.md           record of what footage was used and its licence
├─ docs/
│  ├─ transcript_for_review.md  every chunk, for checking eval ranges by hand
│  └─ screenshots/
├─ tests/browser_test.py        Playwright: click-to-seek and layout
├─ backend/
│  ├─ app/
│  │  ├─ config.py              all settings, read from .env
│  │  ├─ transcribe.py          video -> timestamped segments (cached JSON)
│  │  ├─ chunker.py             segments -> ~30s overlapping windows
│  │  ├─ store.py               embeddings + ChromaDB
│  │  ├─ search.py              query -> ranked results
│  │  ├─ clipper.py             cut one moment out of the original file (PyAV)
│  │  └─ main.py                FastAPI: /upload /search /videos /clip
│  │                             /moments/export /health
│  ├─ scripts/
│  │  ├─ ingest.py              CLI: transcribe + chunk + index
│  │  ├─ search_cli.py          CLI: search
│  │  ├─ eval.py                CLI: top-1 / top-3 accuracy
│  │  └─ make_review_doc.py     CLI: regenerate the review doc
│  ├─ eval.json                 10 queries + expected ranges (sample video)
│  ├─ evals/TEMPLATE.json       starting point for your own eval files
│  └─ data/                     transcripts, chroma, uploads, clips (all gitignored)
└─ frontend/
   ├─ app/
   │  ├─ page.tsx               the single screen
   │  └─ globals.css            the dark theme's colour tokens
   ├─ components/               SearchBar, ResultList, VideoList, VideoPlayer,
   │                             FilePicker
   └─ lib/
      ├─ api.ts                 typed backend client
      └─ titles.ts              filenames -> readable video titles
```
 
## Pinned dependencies worth knowing about
 
Three upstream packages declare dependencies with no upper bound and break with
current versions. All three are pinned in `backend/requirements.txt`:
 
- `av==16.1.0` — `faster-whisper` calls `av.open(metadata_errors=...)`, removed in av 19.
- `requests` — `faster-whisper` imports it without declaring it at all.
- `posthog==3.7.4` — `chromadb` calls `capture()` with a signature posthog 8 changed.
 
