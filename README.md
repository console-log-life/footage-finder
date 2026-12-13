# Footage Finder
 
Built by Apeksha Jain (LinkedIn: https://www.linkedin.com/in/apeksha-jain-b95169295/)
 
Search a library of videos by **meaning**, not keywords, and click a result to jump
the player straight to that moment.
 
Describe what you half-remember — *"why not just study space rocks that have
already fallen to the ground"* — and it finds the two interviews where scientists
explain why an asteroid sample beats meteorites, even though neither of them says
"space rocks" or "fallen to the ground". Matching is on meaning, not on text, so you
do not have to recall the phrasing.
 
Everything runs locally. No paid APIs, no API keys — and after a one-time model
download, no network at all: measured at **0 DNS lookups and 0 TCP connects**
across transcription, search and clip export. See
[Runs fully offline](#runs-fully-offline).
 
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
 
**Features:** search across a library of videos *and* audio · click a result to
jump there · export a moment as an MP4 or M4A clip · export all matching moments
as CSV · run a checklist over recorded calls · runs offline.

There is a second view, **Call audit**, that points the same engine at recorded
calls: a checklist asks the same questions of every call and shows the best
match for each, as evidence for a human reviewer rather than a verdict. The calls
shipped with it are synthetic. See
[Call audit demo (synthetic)](#call-audit-demo-synthetic).
 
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
 
Only recordings the server still has the original file for can be clipped — in
practice, the ones ingested by path with `scripts/ingest.py`. Anything else gets a
409 explaining why, rather than a broken download. Clips are written to
`backend/data/clips/`, which is gitignored.

An audio-only source comes back as an `.m4a` instead, always re-encoded to AAC:
there is no keyframe question to answer, so the cut can be exact for the price of
a cheap encode, and a stream copy is not an option anyway when the source is PCM
`.wav`, which MP4 cannot carry. Measured: a 22s cut from a call took 0.46s.
 
`GET /moments/export?query=...&format=csv|json` runs the search and returns the hits
as a list — filename, video_id, start, end, score, text — for pasting into a shot
list or a spreadsheet.
 
In the UI, each result has a **Download clip** link, and **Export moments (CSV)**
sits above the result list.
 
---
 
## Call audit demo (synthetic)

Same engine, a different question. Instead of "find me this moment", a checklist
asks the same six questions of every call in the library and shows the best match
for each pair, so a reviewer can click straight to the evidence.

![Call audit](docs/screenshots/audit-1280x800.png)

**Read this before reading the table.** This surfaces **evidence for a human
reviewer**. It is *not* a pass/fail compliance verdict, and no cell in it should
be read as one. A high score means "the closest thing in this call to that
sentence is here". A low score means the search found nothing close, which is
weaker evidence than it looks: the thing may have been said in words the
embedding model does not place nearby, or in a stretch Whisper mis-heard.

**The calls are synthetic, and this is a functional demo, not an accuracy
benchmark.** Five scripts were written for a bank that does not exist, Northwind
Bank, and read aloud by the text-to-speech voices built into Windows. No real
call, customer or company appears anywhere. Two things follow from that, and both
cut against the numbers:

- The same person wrote the scripts *and* the checklist, so the checklist is
  being tested against material written with it in mind. That is the best case,
  not a typical one.
- TTS audio is far cleaner than a real phone line: no codec artefacts, no
  crosstalk, no background noise, no accents, one speaker at a time. Whisper
  transcribes it close to perfectly. Real call-centre audio does not transcribe
  like this.

### Rebuilding it

The scripts are committed under `datasets/synthetic_calls/scripts/`; the audio is
generated locally and gitignored.

```powershell
# 1. Generate the audio (offline, Windows SAPI5 voices via pyttsx3)
.venv\Scripts\python backend\scripts\make_calls.py

# 2. Index them, with windows sized for a 90-second call rather than a 10-minute interview
cd backend
..\.venv\Scripts\python scripts\ingest.py "..\datasets\synthetic_calls\audio\call_1_card_dispute.wav" `
  --kind call --chunk-seconds 15 --overlap 3
```

`make_calls.py` needs two different installed voices and uses no network at all;
run it with `--list-voices` to see what your machine has, and their genders.

**Each speaker's voice matches the gender its name implies.** Declared per
script, next to the name it describes:

```
# voice AGENT = female    -- Priya, the Northwind agent
# voice CUSTOMER = any    -- never named, and no gendered word in the dialogue
```

An earlier version used one fixed voice for every agent, which gave Priya
(call 2) and Meera (call 4) a man's voice. Gendered speakers are now assigned
first, because they have fewer options — letting an unnamed speaker take the only
female voice and *then* discovering Priya needs it is exactly how that bug
happens. A speaker with no implied gender takes a voice of the opposite gender to
the other speaker where it can, so the two are easy to tell apart. If a call ever
needs two voices of one gender and the machine has only one, generation stops and
tells you to install a voice or rename the character — it will not quietly put a
woman's name on a man's voice.

Agent and customer always get different voices, which matters for more than
realism: with one voice the turns run together and Whisper stops breaking
segments on speaker changes, so a result's timestamp lands mid-exchange.

On this machine (David male, Zira female, Hazel female) that resolves to:

| Call | Agent | Voice | Customer voice |
|---|---|---|---|
| 1 · Card dispute | Rohan | David (male) | Zira |
| 2 · Loan EMI reminder | Priya | **Zira (female)** | David |
| 3 · Insurance claim | Aditya | David (male) | Zira |
| 4 · Account closure | Meera | **Zira (female)** | David |
| 5 · KYC update | Sameer | David (male) | Zira |

No customer is named and no script contains *sir*, *ma'am*, *Mr/Ms* or a
gendered pronoun, so no character had to be renamed.

`--chunk-seconds 15 --overlap 3` matters as much. The 30s/5s defaults suit an
interview, where stating one idea takes most of a minute. In a 90-second call a
whole exchange lands in a few seconds, so a 30s window swallows several unrelated
topics into one vector. The defaults for video are untouched; the option is
per-ingest.

### The checklist and the endpoint

`backend/checklists/bfsi_call_audit.json` holds six items. **Each item's query is
its label, word for word** — no query was reworded to improve what came back, and
the file says where a reworded query would be visible if one were ever added.

```powershell
curl.exe -X POST http://127.0.0.1:8000/audit -H "Content-Type: application/json" `
  -d '{\"checklist\":\"bfsi_call_audit\"}'
```

With no `video_ids` it runs over every call in the library; pass a list to audit a
specific set. Each cell comes back with `start`, `end`, `score` and `text`.

### What it actually scored

All six items put their highest score on the right call:

| Checklist item | Best call | Moment | Score |
|---|---|---|---|
| agent disclosed the interest rate | Call 2 · Loan EMI reminder | 0:23–0:44 | 0.40 |
| agent mentioned a late fee or penalty | Call 2 · Loan EMI reminder | 0:55–1:15 | 0.43 |
| agent warned the customer not to share an OTP | Call 5 · KYC update | 0:48–1:04 | 0.51 |
| customer asked for a refund | Call 1 · Card dispute | 0:34–0:53 | 0.42 |
| customer asked to close the account | Call 4 · Account closure | 1:00–1:16 | 0.63 |
| customer expressed frustration | Call 3 · Insurance claim | 1:23–1:37 | 0.24 |

Five of the six also land on genuinely correct evidence text, though one of them
starts just after the phrase it matched - see below. The sixth lands on the wrong
text outright: **"customer expressed frustration" picks the right call but the
wrong moment in it.** It scores 0.243 on the polite closing exchange, against
0.205 on the chunk that actually contains *"this is exactly what frustrates me"*.
Affect is what MiniLM handles worst, and both scores sit so low that the ordering
between them carries almost no signal. That one row is the clearest argument for
the whole framing: a reviewer clicking the cell finds the wrong moment in seconds,
where a green tick would have hidden it.

### What a check of all five found

Every call was then checked three ways: the audio against the scripts it was read
from, the transcripts against the audio, and each cell of the table above against
the moment it points at.

The voices are right. All 63 turns across the five calls are byte-identical to a
fresh render in the voice the script assigns, with every 0.35s gap intact, so no
voice drifts mid-call and no name sits on the wrong gender. Four other things are
worth knowing before reading the table.

**`base` mis-hears three of the five agent names.** The audio says them
correctly; the transcript does not.

| Script | Transcript | Call |
|---|---|---|
| Aditya | **Auditya** | 3 |
| Meera | **Mira** | 4 |
| Sameer | **Samir** | 5 |
| Rohan, Priya | correct | 1, 2 |

"Northwind bank" also comes out as one word, *Northwindbank*, once in call 2, and
elsewhere `lapsed` becomes "laps", `fraud` becomes "fraught", `routed` becomes
"rooted" and `noted` becomes "no did". Searching these calls for a name, or for
"fraud", will therefore miss. A vocabulary prompt would fix some of it and cause
its own errors - see [The vocabulary prompt is
opt-in](#the-vocabulary-prompt-is-opt-in).

**Speaker turns run together.** 0.35s of silence between turns is not long enough
for Whisper's voice-activity detection to decide a turn has ended, so a good
fraction of every call's segments contain both speakers:

| Call | Segments mixing both speakers |
|---|---|
| 1 · Card dispute | 9 of 23 |
| 2 · Loan EMI reminder | 11 of 26 |
| 3 · Insurance claim | 11 of 25 |
| 4 · Account closure | 7 of 25 |
| 5 · KYC update | 7 of 16 |

From call 5: `5.60-11.20  "Am I speaking with the account holder? Yes, speaking.
What is this about?"` - agent and customer in one segment. Nothing in the pipeline
labels speakers, so this breaks nothing downstream, but it is why a result's text
sometimes starts in the middle of the other person's sentence. A longer gap
(`make_calls.py --gap 0.8`) is the first thing to try if these are ever rebuilt.
They were deliberately left alone: regenerating moves every timestamp in the table
above, and the point of publishing measured numbers is that they stay the ones
that were measured.

**The late-fee cell starts just after the phrase it matched.** The words "late
payment fee of 500 Rupees" end at 55.92s and the winning chunk begins at 55.9s, so
clicking that cell starts playback at *"plus taxes, and the overdue amount
attracts an additional penal interest of 2% per month"*. That is still a penalty
disclosure in the right call, but the literal phrase sits in the chunk before it.
A 15s window with 3s of overlap will do this sometimes; overlap lowers the odds,
it does not remove them.

**The frustration row is a known weak spot, and the reason generalises.** The
chunk at 1:23 wins *every* behaviour-style phrasing tried against call 3 -
"customer is angry and losing patience" at 0.37, "customer complains about being
frustrated and ignored" at 0.25, and even "agent greeted the customer politely" at
0.23, where the greeting is plainly at 0:00. Only the literal sentence "this is
exactly what frustrates me" retrieves the right chunk, and only by 0.092 to 0.090.

The four items that work share vocabulary with what is actually said aloud:
*refund*, *close the account*, *OTP*, *interest rate* are words someone speaks.
Frustration is shown in behaviour and never named, so there is no shared
vocabulary for the embedding to match, and an abstract third-person description
lands on whichever chunk sounds most like a generic call-centre exchange.
Rewording the item did not fix it, so it was left exactly as it is: **items about
conduct rather than content are where this approach is weakest**, and that row is
more useful visible than quietly rephrased into one that happens to work.

### Footage and calls in one index

Every chunk is tagged `kind=video` or `kind=call`, and search takes an optional
`kind`. The search page defaults to **Everything**, so the two compete on equal
terms.

The tag exists because of a measured collision, not in anticipation of one. With
the calls indexed, no call chunk appears in the top 5 for *any* of the 25 existing
eval queries on the NASA side — but a whole-library search for the sample video's
own question, *"how did you stop users being billed more than once"*, returns a
card-dispute call at rank 1, above the walkthrough the question was written for.
The two really are about the same thing, so that is not a ranking bug to fix. With
`kind=video` the sample takes ranks 1–3 again.

An index built before the tag existed needs `python scripts/backfill_kind.py`
once. It rewrites metadata only, leaving the vectors and the HNSW graph alone, so
the eval numbers stay comparable.

---

## Runs fully offline

Nothing here calls a paid API, and after the models are cached nothing calls the
network at all. That is checked rather than claimed.

### Setting it up

```powershell
# once: fetch faster-whisper and the sentence-transformer into the local cache
cd backend
..\.venv\Scripts\python scripts\prefetch_models.py

# from then on, in every shell that runs the backend or the CLIs
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Those two variables do not merely express a preference: they turn an attempted
download into an immediate error. Verified by pointing `HF_HOME` at an empty
folder with both set — loading the embedding model fails with
*"We couldn't connect to 'https://huggingface.co' … couldn't find it in the
cached files"* rather than quietly downloading. So when the real cache is in
place and everything works, that is proof the files came from disk.

### What was verified offline

With both variables set, against the live backend: **ingest** (uploading a 12s
audio file, transcribed and indexed in 4.4s), **search**, **clip export**
(audio, 24.1s out), and the **call audit** (6 items × 5 calls) all returned 200
and correct results. `tests/browser_test.py` was also run end to end against the
offline backend.

Network activity was measured at the socket layer — every DNS lookup and TCP
connect the process attempts — across transcription, search and clip export in
one run:

| | external DNS + TCP attempts | elapsed |
|---|---|---|
| with `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` | **0** | 29.5s |
| without them | 2 (`huggingface.co`, then a TCP connect to it) | 42.5s |

The flags are worth setting even on a connected machine: **the unflagged run was
13 seconds slower**, waiting on a round trip to re-check files it already had.
Watching `requests` instead of sockets is misleading here — `Session.request`
is still called in offline mode and raises inside an adapter, so it looks like
traffic that never happens.

**ChromaDB telemetry is off.** `store.py` constructs the client with
`anonymized_telemetry=False`; confirmed at runtime that the setting is `False`
and that `posthog.disabled` is `True`, so the capture calls Chroma makes
short-circuit without sending.

### Measured on this laptop

12th Gen Intel Core i5-1235U, 10 cores / 12 threads, **7.7 GB RAM, CPU only** (no
CUDA), Windows 11, Python 3.12. Whisper `base`, `int8`, 4 threads. Reproduce with
`python scripts/bench.py all`.

| | Measured |
|---|---|
| Peak RAM, transcription | **409 MB** (180s video) · 357 MB (97s call) |
| Peak RAM, search | **434 MB** (model + 114-chunk index + 20 queries) |
| Peak RAM, clip export | 222 MB |
| Transcription, `base` | **15.6–17.2s per minute of audio**, three runs on a busy laptop (180s video, 34 segments every run) · 17.6s/min (97s call) |
| Transcription, `small` | *not measured, not enough free RAM* (911 MB free at the time; the bench refuses under 2 GB) |
| Search latency, warm | **median 31 ms** over 20 queries (min 22 ms, max 54 ms) |
| Search, first query | 7.9s — one-time embedding-model load, paid once per process |
| Clip export, stream copy | **0.09s** for a 16.0s cut (24.6 MB) |
| Clip export, re-encode | **52.4s** for a 36.1s cut (13.4 MB) |
| Clip export, audio | 0.64s for a 24.1s cut (0.21 MB) |
| Disk, models | **239 MB** (whisper `base` 148 MB + all-MiniLM-L6-v2 92 MB) |
| Disk, index | **4.5 MB** ChromaDB + 0.1 MB cached transcripts, for 9 recordings / 114 chunks |

Transcription is the one figure here that moves. An earlier set of runs on an
idle machine measured 9.3s per minute; the runs above were taken with Chrome
open and the CPU at ~74%, and the same file took nearly twice as long. The
vocabulary prompt accounts for about 12% of that gap (46.6s prompted against
52.4s and 54.6s unprompted, back to back in one process); the rest is simply what
else the laptop was doing. Treat it as "roughly a sixth of realtime on a quiet
machine, a third on a busy one", not as a constant. Everything else in the table
was stable across runs.

Two more are worth reading twice. **Re-encoding a clip costs 52s where a
stream copy costs 0.09s** — a factor of roughly 580 — which is why the clipper
only re-encodes when the nearest keyframe is more than 0.25s from the cut, and
reports in `X-Clip-Method` which one it did. And **search is 31 ms while the
first query is 7.9s**: essentially all of that is loading the embedding model, so
the cost is per process, not per query.

The peak RAM figures also explain a design decision that otherwise looks odd.
Transcription peaks at 409 MB and search at 434 MB; on a machine that routinely
has under 1 GB free, holding both at once is what used to produce `mkl_malloc`
failures. That is why `sentence_transformers` is imported lazily inside
`get_embedder()` and why Whisper is released before the embedding model loads.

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
 
### The vocabulary prompt is opt-in

Whisper takes an `initial_prompt`, a few words that bias the decoder toward
spellings it would otherwise mangle. This project has such a list — PayLite,
Razorpay, idempotent, ChromaDB — and it measurably helps **on the one video that
contains those words**.

It is **off by default**, because the bias applies to whatever you ingest next.
Measured on a 12-second excerpt of a banking call, same audio, same model, the
only difference being the prompt:

| | transcript |
|---|---|
| default, no prompt | "Remind me what **rate** I am actually paying on this loan." |
| `--vocab-prompt` | "Remind me what **RAG** I am actually paying on this loan." |

It also collapses segmentation, which is the effect described above and matters
more than it sounds. The same 3-minute sample, same model, three runs each:
**34 segments without the prompt, 23 with it.** Fewer segments means longer
spans, which means a result's timestamp lands further from the thing you asked
for — and jumping to the right moment is the entire product.

So a hint is chosen per recording:

```powershell
python scripts\ingest.py ..\sample\sample.mp4 --force --vocab-prompt
```

Set `WHISPER_INITIAL_PROMPT` in `backend/.env` only if you want a hint of your
own applied to every recording, including ones you have not thought about yet.

**The sample video's indexed transcript was made with the prompt on**, back when
that was the default, and nothing was re-transcribed when the default changed —
so the eval numbers on this page still describe the transcript they were measured
against. Re-ingest with `--force --vocab-prompt` to reproduce it.
 
---
 
## Real-footage test (NASA interviews)
 
The numbers above come from a video made for this project. This one does not.
 
A 15-query test over about 28 minutes of real interview footage — three
OSIRIS-REx clips, 69 chunks of the 114 in the index.
 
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
  the red car" will fail unless someone says "red car". The same limit applies to
  calls: tone of voice is not heard, only the words the transcript captured.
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
  features". Those words are effectively unsearchable. A vocabulary prompt fixes
  some of that and causes its own errors elsewhere, which is why it is opt-in -
  see [The vocabulary prompt is opt-in](#the-vocabulary-prompt-is-opt-in).
- **The library has no owner, no auth and no quotas.** Anyone who can reach the
  API can add to it or delete from it. `DELETE /videos/{id}` removes a video's
  chunks, its uploaded copy and its cached transcript, with no undo and no
  confirmation step.
- **A video can be indexed but not playable.** The index lives on the server; the
  browser plays local files through object URLs, which die on reload. After a
  refresh, search still works but results point at files the page can no longer
  open until you pick them again. The UI says which file it needs.
- **Small scale.** Tested with 9 recordings and 114 chunks in ChromaDB. Nothing
  here is tested at hundreds of videos or thousands of hours.
- **The call audit is a demo, not a benchmark, and it finds evidence rather than
  reaching a verdict.** The calls are synthetic text-to-speech read from scripts
  the same person wrote the checklist for, and TTS audio is far cleaner than a
  real phone line. A check of all five found three things worth knowing: `base`
  mis-hears three of the five agent names (Aditya becomes "Auditya"), the 0.35s
  gap between turns is too short for Whisper to split speakers so many segments
  contain both, and items about conduct rather than content are the weak spot -
  "customer expressed frustration" picks the right call but the wrong moment,
  because frustration is shown in behaviour rather than said in words the
  embedding can match. See [What a check of all five
  found](#what-a-check-of-all-five-found).
- **Audio-only files are supported, and clips cut from them are re-encoded.** A
  clip from a video can often be stream-copied; an audio clip is always
  re-encoded to AAC in an .m4a, because the source may be PCM .wav, which MP4
  cannot carry. It is cheap - well under a second for a 20s cut - but it is not
  lossless.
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
├─ datasets/
│  ├─ README.md                 record of what footage was used and its licence
│  └─ synthetic_calls/
│     ├─ scripts/               five fictional call scripts (committed)
│     └─ audio/                 their TTS audio (gitignored, regenerate it)
├─ docs/
│  ├─ transcript_for_review.md  every chunk, for checking eval ranges by hand
│  └─ screenshots/
├─ tests/browser_test.py        Playwright: seek, downloads, audit, layout
├─ backend/
│  ├─ app/
│  │  ├─ config.py              all settings, read from .env
│  │  ├─ transcribe.py          media -> timestamped segments (cached JSON)
│  │  ├─ chunker.py             segments -> overlapping windows
│  │  ├─ store.py               embeddings + ChromaDB, and the video/call tag
│  │  ├─ search.py              query -> ranked results
│  │  ├─ clipper.py             cut one moment out of the original file (PyAV)
│  │  └─ main.py                FastAPI: /upload /search /videos /clip
│  │                             /moments/export /audit /health
│  ├─ checklists/
│  │  └─ bfsi_call_audit.json   six things to look for in a call
│  ├─ scripts/
│  │  ├─ ingest.py              CLI: transcribe + chunk + index
│  │  ├─ make_calls.py          CLI: scripts -> call audio, offline TTS
│  │  ├─ prefetch_models.py     CLI: cache the models for offline running
│  │  ├─ bench.py               CLI: RAM, speed and disk on this machine
│  │  ├─ backfill_kind.py       CLI: one-time video/call tag migration
│  │  ├─ search_cli.py          CLI: search
│  │  ├─ eval.py                CLI: top-1 / top-3 accuracy
│  │  └─ make_review_doc.py     CLI: regenerate the review doc
│  ├─ eval.json                 10 queries + expected ranges (sample video)
│  ├─ evals/TEMPLATE.json       starting point for your own eval files
│  └─ data/                     transcripts, chroma, uploads, clips (all gitignored)
└─ frontend/
   ├─ app/
   │  ├─ page.tsx               the single screen, with both views
   │  └─ globals.css            the dark theme's colour tokens
   ├─ components/               SearchBar, ResultList, VideoList, VideoPlayer,
   │                             FilePicker, AuditTable, SegmentedControl
   └─ lib/
      ├─ api.ts                 typed backend client
      ├─ media.ts               is this file sound only?
      └─ titles.ts              filenames -> readable titles
```
 
## Pinned dependencies worth knowing about
 
Three upstream packages declare dependencies with no upper bound and break with
current versions. All three are pinned in `backend/requirements.txt`:
 
- `av==16.1.0` — `faster-whisper` calls `av.open(metadata_errors=...)`, removed in av 19.
- `requests` — `faster-whisper` imports it without declaring it at all.
- `posthog==3.7.4` — `chromadb` calls `capture()` with a signature posthog 8 changed.
 
