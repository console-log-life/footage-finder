"""FastAPI app: upload one video, then search inside it by meaning.

Two endpoints do the real work:
    POST /upload  - save a video, transcribe it, index it (replaces any previous video)
    POST /search  - natural-language query -> top-k chunks with timestamps

The video itself is never streamed from here. The browser plays the file the user
picked via an object URL, so there is no need for a video endpoint.
"""

from __future__ import annotations

import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import config
from .chunker import chunk_segments
from .search import search as run_search
from .store import clear_index, count_chunks, index_chunks
from .transcribe import release_model, transcribe_video

ALLOWED_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Deliberately NOT preloading the embedding model here. On an 8GB machine,
    # holding torch's allocator open makes the later Whisper load fail with
    # mkl_malloc errors. The first search pays a few seconds instead.
    print(f"[api] ready. {count_chunks()} chunks currently indexed.")
    yield


app = FastAPI(title="Footage Finder API", version="1.0.0", lifespan=lifespan)

# The Next.js dev server is the only browser origin allowed to call this.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# --- Request / response shapes (Pydantic validates these for us) ---


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=config.TOP_K, ge=1, le=20)


class ResultOut(BaseModel):
    rank: int
    start: float
    end: float
    text: str
    score: float


class SearchResponse(BaseModel):
    query: str
    count: int
    results: list[ResultOut]


class UploadResponse(BaseModel):
    video_id: str
    filename: str
    duration_seconds: float
    segment_count: int
    chunk_count: int
    transcribed_in_seconds: float


def safe_video_id(filename: str) -> str:
    """Turn an uploaded filename into something safe to use as a file/id stem."""
    stem = Path(filename).stem
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
    return (cleaned or "video")[:60]


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "chunks_indexed": count_chunks(),
        "whisper_model": config.WHISPER_MODEL,
        "whisper_device": config.WHISPER_DEVICE,
        "embed_model": config.EMBED_MODEL,
        "chunk_seconds": config.CHUNK_SECONDS,
        "chunk_overlap_seconds": config.CHUNK_OVERLAP_SECONDS,
    }


# Defined with `def`, not `async def`, on purpose: transcription blocks the CPU for
# minutes. FastAPI runs sync endpoints in a worker thread, so the event loop stays
# responsive. An `async def` here would freeze the whole server while Whisper ran.
@app.post("/upload", response_model=UploadResponse)
def upload(file: UploadFile = File(...)) -> UploadResponse:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: {sorted(ALLOWED_SUFFIXES)}",
        )

    video_id = safe_video_id(file.filename or "video")
    destination = config.UPLOADS_DIR / f"{video_id}{suffix}"

    with destination.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    if destination.stat().st_size == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file was empty.")

    # Transcribe FIRST, then replace the index. Doing it the other way round means a
    # failed transcription leaves the user with no index at all instead of the old one.
    transcript = transcribe_video(destination, video_id)

    # Free Whisper before loading the embedding model; on this machine they do not
    # comfortably fit in RAM at the same time.
    release_model()

    # One video at a time: the new upload replaces whatever was indexed before.
    removed = clear_index()
    if removed:
        print(f"[api] replaced previous index ({removed} chunks)")

    chunks = chunk_segments(transcript["segments"])
    index_chunks(video_id, chunks)

    return UploadResponse(
        video_id=video_id,
        filename=destination.name,
        duration_seconds=transcript["duration_seconds"],
        segment_count=transcript["segment_count"],
        chunk_count=len(chunks),
        transcribed_in_seconds=transcript["transcribed_in_seconds"],
    )


@app.post("/search", response_model=SearchResponse)
def search(request: SearchRequest) -> SearchResponse:
    if count_chunks() == 0:
        raise HTTPException(status_code=409, detail="Nothing indexed yet. Upload a video first.")

    hits = run_search(request.query, top_k=request.top_k)
    return SearchResponse(
        query=request.query,
        count=len(hits),
        results=[
            ResultOut(rank=h.rank, start=h.start, end=h.end, text=h.text, score=h.score)
            for h in hits
        ],
    )
