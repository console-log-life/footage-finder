"""Every tunable setting and filesystem path lives here, so nothing else hardcodes them.

Values come from backend/.env when present, otherwise the defaults below are used.
"""

import os
from pathlib import Path

# Windows without Developer Mode cannot make symlinks, and huggingface_hub warns about
# it on every run. Caching still works fine, so quiet the noise before it loads.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from dotenv import load_dotenv

# __file__ is backend/app/config.py, so two .parent hops land on backend/.
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")

# --- Paths ---
DATA_DIR = BACKEND_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
TRANSCRIPTS_DIR = DATA_DIR / "transcripts"
CHROMA_DIR = DATA_DIR / "chroma"
# Exported clips. Never inside the repo tree proper: these are derived media,
# often from footage that is not ours to redistribute.
CLIPS_DIR = DATA_DIR / "clips"
SAMPLE_DIR = PROJECT_ROOT / "sample"
# Audit checklists. Committed content, not generated data, so this is NOT created
# at import time like the folders above: if it is missing, something is wrong with
# the checkout and silently making an empty folder would hide that.
CHECKLISTS_DIR = BACKEND_DIR / "checklists"

# --- Transcription ---
# Default is "base", not "small". This machine has 7.7GB RAM and routinely sits
# under 1GB free; loading "small" inside the API process has failed here with
# mkl_malloc errors. "small" is noticeably more accurate -- set WHISPER_MODEL=small
# in .env if you have the headroom (check free RAM is above ~2GB first).
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

# This laptop has 8GB RAM. CTranslate2 allocates working buffers per thread, so
# letting it use all 12 logical CPUs exhausts memory before it can load the model.
WHISPER_CPU_THREADS = int(os.getenv("WHISPER_CPU_THREADS", "4"))
TORCH_THREADS = int(os.getenv("TORCH_THREADS", "4"))

# Blank means "auto-detect", which faster-whisper expresses as None.
VIDEO_LANGUAGE = os.getenv("VIDEO_LANGUAGE", "en").strip() or None

# Whisper decodes each window conditioned on the text before it. initial_prompt
# seeds that context for the first window, so unusual proper nouns and jargon
# become words the model already "expects" and is therefore likelier to emit.
# It is a bias, not a dictionary: it makes these spellings more probable, it does
# not guarantee them, and it can mis-fire by inserting a listed word that was
# never said. Defined here once so nothing hardcodes vocabulary at a call site.
#
# This list is specific to ONE video, the PayLite walkthrough. That is exactly
# why it is no longer applied by default: a bias toward these words is only
# helpful on material that contains them, and actively harmful everywhere else.
# On a 12-second excerpt of a banking call it produced "Remind me what RAG I am
# actually paying on this loan" in place of "what rate". A vocabulary hint has to
# be chosen per recording, or not used at all.
VOCAB_PROMPT = (
    "Apeksha, ABV-IIITM Gwalior, PayLite, Razorpay, webhook, idempotent, "
    "RAG pipeline, ChromaDB, Footage Finder, Revela AI, Next.js."
)
# Kept under its old name so nothing that imports it breaks.
DEFAULT_WHISPER_PROMPT = VOCAB_PROMPT

# Default: no prompt at all. Opt in per ingest with --vocab-prompt, or set
# WHISPER_INITIAL_PROMPT in .env to apply a prompt of your own to every run.
_prompt_env = os.getenv("WHISPER_INITIAL_PROMPT")
WHISPER_INITIAL_PROMPT = _prompt_env.strip() or None if _prompt_env else None

# Whisper normally conditions each window on the text it just produced. With an
# initial_prompt that carries the prompt forward through the whole video, which
# measurably collapses segmentation on this sample: 27 segments becomes 9, so
# segments run up to 53s and clicking a result lands far before the moment.
# Turning conditioning off keeps segments short (23) at the cost of some of the
# vocabulary fixes, because later windows no longer see the vocabulary.
WHISPER_CONDITION_ON_PREVIOUS = (
    os.getenv("WHISPER_CONDITION_ON_PREVIOUS", "false").strip().lower()
    in ("1", "true", "yes")
)

# --- Chunking (used in Phase B) ---
CHUNK_SECONDS = float(os.getenv("CHUNK_SECONDS", "30"))
CHUNK_OVERLAP_SECONDS = float(os.getenv("CHUNK_OVERLAP_SECONDS", "5"))

# A window at the very end of a video can capture a single short segment, giving a
# degenerate chunk like the 2s "Thank you for watching." Such a chunk is almost
# pure filler, yet it embeds cleanly and so competes for high ranks. Anything
# shorter than this gets merged into its neighbour instead.
MIN_CHUNK_SECONDS = float(os.getenv("MIN_CHUNK_SECONDS", "8"))

# A chunk can be long enough in time and still carry almost no words: trailing
# "room tone", a held silence, or one of Whisper's hallucinated fillers. Such a
# chunk embeds to a vector that matches weak queries surprisingly well, so it is
# dropped rather than indexed. The real defence is vad_filter=True during
# transcription; this is the backstop for when that lets something through.
MIN_CHUNK_CHARS = int(os.getenv("MIN_CHUNK_CHARS", "30"))

# Overlapping windows mean two results can describe nearly the same moment
# (1:11-1:46 and 1:39-2:15). Past this much overlap they are treated as the same
# moment and only the better-scoring one is shown. Measured against the SHORTER
# result, so a short chunk sitting inside a long one counts as fully covered.
DEDUP_OVERLAP_RATIO = float(os.getenv("DEDUP_OVERLAP_RATIO", "0.5"))

# --- Search (used in Phase B) ---
EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "footage")
TOP_K = int(os.getenv("TOP_K", "5"))

# Create the data folders on import so no other module has to worry about it.
for _d in (UPLOADS_DIR, TRANSCRIPTS_DIR, CHROMA_DIR, CLIPS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
