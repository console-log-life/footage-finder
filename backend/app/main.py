"""FastAPI app: build a library of videos, then search across them by meaning.

    POST   /upload       - save a video, transcribe it, add it to the library
    POST   /search       - natural-language query -> top-k chunks, across all videos
    GET    /videos       - what is currently indexed
    DELETE /videos/{id}  - remove one video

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
from .store import count_chunks, delete_video, index_chunks, list_videos
from .transcribe import release_model, transcript_path, transcribe_video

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
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


# --- Request / response shapes (Pydantic validates these for us) ---


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=config.TOP_K, ge=1, le=20)
    # Omitted means "search the whole library".
    video_id: str | None = Field(default=None, max_length=60)


class ResultOut(BaseModel):
    rank: int
    start: float
    end: float
    text: str
    score: float
    video_id: str
    filename: str


class SearchResponse(BaseModel):
    query: str
    count: int
    results: list[ResultOut]


class VideoOut(BaseModel):
    video_id: str
    filename: str
    duration_seconds: float
    chunk_count: int
    # Lets the browser recognise a file the user re-picks: same name and same
    # byte count means it is already indexed, so the upload can be skipped
    # instead of re-sending hundreds of MB to re-transcribe known content.
    size_bytes: int
    # Whether the server still knows where the original file is. Reported as a
    # flag rather than the path itself: the browser has no use for a server-side
    # filesystem path, and publishing one invites trouble.
    has_source: bool


class VideoListResponse(BaseModel):
    count: int
    videos: list[VideoOut]


class DeleteResponse(BaseModel):
    video_id: str
    chunks_removed: int
    file_removed: bool
    transcript_removed: bool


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

    # Transcribe FIRST, then touch the index. Doing it the other way round means a
    # failed transcription leaves the user with less than they started with.
    transcript = transcribe_video(destination, video_id)

    # Free Whisper before loading the embedding model; on this machine they do not
    # comfortably fit in RAM at the same time.
    release_model()

    # The library is additive. index_chunks clears only THIS video_id, so uploading
    # a second video keeps the first, and re-uploading the same filename replaces
    # just that video's chunks.
    chunks = chunk_segments(transcript["segments"])
    index_chunks(
        video_id,
        chunks,
        filename=destination.name,
        duration_seconds=transcript["duration_seconds"],
    )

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

    hits = run_search(request.query, top_k=request.top_k, video_id=request.video_id)
    return SearchResponse(
        query=request.query,
        count=len(hits),
        results=[
            ResultOut(
                rank=h.rank,
                start=h.start,
                end=h.end,
                text=h.text,
                score=h.score,
                video_id=h.video_id,
                filename=h.filename,
            )
            for h in hits
        ],
    )


@app.get("/videos", response_model=VideoListResponse)
def videos() -> VideoListResponse:
    """What is in the library right now."""
    found = list_videos()
    return VideoListResponse(
        count=len(found),
        videos=[
            VideoOut(
                video_id=v["video_id"],
                filename=v["filename"],
                duration_seconds=v["duration_seconds"],
                chunk_count=v["chunk_count"],
                size_bytes=v["size_bytes"],
                has_source=bool(v["source_path"]),
            )
            for v in found
        ],
    )


@app.delete("/videos/{video_id}", response_model=DeleteResponse)
def remove_video(video_id: str) -> DeleteResponse:
    """Remove one video: its chunks, its uploaded copy and its cached transcript.

    The transcript goes too. Leaving it behind would be a trap, because a later
    re-upload of the same name would look instant while actually serving a
    transcript made with whatever settings were in force last time.
    """
    chunks_removed = delete_video(video_id)

    file_removed = False
    for candidate in config.UPLOADS_DIR.glob(f"{video_id}.*"):
        if candidate.suffix.lower() in ALLOWED_SUFFIXES:
            candidate.unlink(missing_ok=True)
            file_removed = True

    transcript = transcript_path(video_id)
    transcript_removed = transcript.exists()
    transcript.unlink(missing_ok=True)

    if not (chunks_removed or file_removed or transcript_removed):
        raise HTTPException(status_code=404, detail=f"No video '{video_id}'.")

    return DeleteResponse(
        video_id=video_id,
        chunks_removed=chunks_removed,
        file_removed=file_removed,
        transcript_removed=transcript_removed,
    )
