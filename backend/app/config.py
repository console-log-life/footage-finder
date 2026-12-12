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
SAMPLE_DIR = PROJECT_ROOT / "sample"

# --- Transcription ---
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

# This laptop has 8GB RAM. CTranslate2 allocates working buffers per thread, so
# letting it use all 12 logical CPUs exhausts memory before it can load the model.
WHISPER_CPU_THREADS = int(os.getenv("WHISPER_CPU_THREADS", "4"))
TORCH_THREADS = int(os.getenv("TORCH_THREADS", "4"))

# Blank means "auto-detect", which faster-whisper expresses as None.
VIDEO_LANGUAGE = os.getenv("VIDEO_LANGUAGE", "en").strip() or None

# --- Chunking (used in Phase B) ---
CHUNK_SECONDS = float(os.getenv("CHUNK_SECONDS", "30"))
CHUNK_OVERLAP_SECONDS = float(os.getenv("CHUNK_OVERLAP_SECONDS", "5"))

# --- Search (used in Phase B) ---
EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "footage")
TOP_K = int(os.getenv("TOP_K", "5"))

# Create the data folders on import so no other module has to worry about it.
for _d in (UPLOADS_DIR, TRANSCRIPTS_DIR, CHROMA_DIR):
    _d.mkdir(parents=True, exist_ok=True)
