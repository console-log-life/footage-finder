# Footage Finder

Search inside a video by **meaning**, not keywords, and click a result to jump the
player to that moment.

Ask *"how did you stop users being billed more than once"* and it finds the part
where the speaker explains storing a payment ID to ignore repeated webhooks —
even though the words "billed" and "more than once" are never spoken.

Everything runs locally. No paid APIs, no API keys.

---

## How it works

```
                        ┌──────────────────────────────────────────┐
   sample.mp4 ─────────►│  faster-whisper  (local, CPU, int8)      │
                        │  speech  ->  27 timestamped segments     │
                        └────────────────────┬─────────────────────┘
                                             │  segments cached as JSON
                                             ▼
                        ┌──────────────────────────────────────────┐
                        │  chunker.py                              │
                        │  ~30s sliding windows, 5s overlap        │
                        │  27 segments  ->  8 chunks               │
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
   "how did you fix the bug?" ──► same embedding model ──► nearest neighbours
                                             │
                                             ▼
   ┌───────────────────────────┐      ┌──────────────────────────────┐
   │  Next.js UI  :3000        │◄────►│  FastAPI  :8000              │
   │  upload / search / player │ JSON │  POST /upload  POST /search  │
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

```powershell
cd "E:\GT LAB\PROJECTS\footage-finder"

py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env

cd frontend
npm install
Copy-Item .env.local.example .env.local
```

Put your video at `sample\sample.mp4`, then build the index once:

```powershell
cd "E:\GT LAB\PROJECTS\footage-finder\backend"
..\.venv\Scripts\python.exe scripts\ingest.py ..\sample\sample.mp4
```

---

## Running it

Two commands, in two terminals.

**Backend**

```powershell
cd "E:\GT LAB\PROJECTS\footage-finder\backend"; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Add `--reload` if you are editing backend code, but note it runs a second watcher
process. On an 8GB machine that extra process is enough to get the server killed
under memory pressure, so it is left off by default.

**Frontend**

```powershell
cd "E:\GT LAB\PROJECTS\footage-finder\frontend"; npm run dev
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

## Evaluation results

Run on the 3-minute sample video (27 segments, 8 chunks), scoring a result as
correct when its window overlaps the expected range:

```
Top-1 accuracy: 7/10 = 70%
Top-3 accuracy: 10/10 = 100%
  paraphrase  top-1 5/8  top-3 8/8
  keyword     top-1 2/2  top-3 2/2
```

8 of the 10 queries are paraphrases that deliberately reuse none of the words
spoken in the video, which is the number that actually matters — it shows the
system is matching meaning rather than text.

**Read these numbers sceptically.** See the limitations below; the top-3 figure in
particular is close to meaningless at this corpus size.

---

## Limitations (honest)

- **Transcript-only. There is no visual understanding at all.** If something is
  shown on screen but never spoken about, it cannot be found. "Find the part with
  the red car" will fail unless someone says "red car".
- **The top-3 number is weak evidence.** The video produces only 8 chunks, so
  returning 3 of them covers 37% of the entire video. Scoring 100% on top-3 here
  is close to what guessing would achieve. Top-1 at 70% is the meaningful figure.
- **`eval.json` is a draft written from the transcript, not from watching the
  video.** It is marked as such in the file. Worse, the queries were written *from
  the same transcript the system indexes*, so they use the vocabulary the index
  already contains. Real users phrase things in ways nobody anticipated, so true
  accuracy will be lower than 70%.
- **The sample video is AI-generated speech read from a script.** Clear, evenly
  paced, no crosstalk, no accents, no background noise. Real footage transcribes
  noticeably worse, and search quality is capped by transcript quality.
- **Transcription errors propagate into search.** The `small` model misheard
  "Razorpay" as "RazerPay", "RAG" as "Regie", and "real features" as "reel
  features". Those words are effectively unsearchable.
- **One video at a time.** A new upload replaces the whole index. There is no
  multi-video library and no way to search across videos.
- **Small scale.** ChromaDB with 8 chunks and a brute-force-ish nearest neighbour
  search. Nothing here is tested at thousands of videos.
- **Reloading the page loses the video.** The browser plays the file from an object
  URL held in memory; the backend never serves the video back. The index survives,
  the playable file does not.
- **Scores are low in absolute terms** (0.2–0.6). MiniLM was trained for symmetric
  sentence-pair similarity, so a short question against a 450-character chunk
  scores low even when correct. Treat the ranking as meaningful and the absolute
  number as not.
- **A tiny trailing chunk pollutes results.** The sliding window leaves a 2-second
  final chunk containing only "Thank you for watching.", and it sometimes ranks
  second or third because very short text embeds unpredictably. Dropping chunks
  below a few seconds would fix it, but that would change the measured accuracy
  above, so it is left in and documented rather than quietly patched.
- **Upload blocks for minutes.** Transcription is synchronous and CPU-bound; a
  3-minute video takes about 3 minutes with the `small` model. There is no job
  queue or progress stream.
- **Memory-tight on an 8GB machine.** Whisper and torch do not comfortably coexist,
  so `sentence_transformers` is imported lazily, thread counts are capped, and
  Whisper is released after transcription. If you see `mkl_malloc` or `OpenBLAS`
  allocation errors, close other applications or set `WHISPER_MODEL=base`.

---

## Project layout

```
footage-finder/
├─ sample/sample.mp4            your video (gitignored)
├─ backend/
│  ├─ app/
│  │  ├─ config.py              all settings, read from .env
│  │  ├─ transcribe.py          video -> timestamped segments (cached JSON)
│  │  ├─ chunker.py             segments -> ~30s overlapping windows
│  │  ├─ store.py               embeddings + ChromaDB
│  │  ├─ search.py              query -> ranked results
│  │  └─ main.py                FastAPI: /upload, /search, /health
│  ├─ scripts/
│  │  ├─ ingest.py              CLI: transcribe + chunk + index
│  │  ├─ search_cli.py          CLI: search
│  │  └─ eval.py                CLI: top-1 / top-3 accuracy
│  ├─ eval.json                 10 queries + expected ranges (DRAFT)
│  └─ data/                     transcripts, chroma, uploads (all gitignored)
└─ frontend/
   ├─ app/page.tsx              the single screen
   ├─ components/               UploadBox, SearchBar, ResultList, VideoPlayer
   └─ lib/api.ts                typed backend client
```

## Pinned dependencies worth knowing about

Three upstream packages declare dependencies with no upper bound and break with
current versions. All three are pinned in `backend/requirements.txt`:

- `av==16.1.0` — `faster-whisper` calls `av.open(metadata_errors=...)`, removed in av 19.
- `requests` — `faster-whisper` imports it without declaring it at all.
- `posthog==3.7.4` — `chromadb` calls `capture()` with a signature posthog 8 changed.
