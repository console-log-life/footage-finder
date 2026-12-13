"""FastAPI app: build a library of videos, then search across them by meaning.

    POST   /upload          - save a recording, transcribe it, add it to the library
    POST   /search          - natural-language query -> top-k chunks, across the library
    GET    /videos          - what is currently indexed
    DELETE /videos/{id}     - remove one recording
    POST   /clip            - cut one moment out of the original file
    GET    /moments/export  - a search as CSV or JSON
    POST   /audit           - best moment per checklist item, per call

The video itself is never streamed from here. The browser plays the file the user
picked via an object URL, so there is no need for a video endpoint.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import config
from .chunker import chunk_segments
from .clipper import cut_clip, media_kind
from .search import search as run_search
from .store import (
    count_chunks,
    delete_video,
    get_video,
    index_chunks,
    list_videos,
)
from .transcribe import release_model, transcript_path, transcribe_video

# Whisper decodes through PyAV, which handles audio-only files exactly like video
# ones, so supporting calls and podcasts costs nothing downstream: the transcript,
# the chunks and the embeddings are identical in shape either way. The split
# matters in two places only -- the browser needs <audio> rather than <video>, and
# a clip cut from an audio-only file has to come out in an audio container.
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a"}
ALLOWED_SUFFIXES = VIDEO_SUFFIXES | AUDIO_SUFFIXES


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
    # The browser cannot read Content-Disposition on a cross-origin response
    # unless it is explicitly exposed, and that header carries the filename for
    # clip and CSV downloads.
    expose_headers=["Content-Disposition"],
)


# --- Request / response shapes (Pydantic validates these for us) ---


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=config.TOP_K, ge=1, le=20)
    # Omitted means "search the whole library".
    video_id: str | None = Field(default=None, max_length=60)
    # "video" or "call". Omitted means both, which is what the search page sends.
    kind: str | None = Field(default=None, pattern="^(video|call)$")


class ResultOut(BaseModel):
    rank: int
    start: float
    end: float
    text: str
    score: float
    video_id: str
    filename: str
    kind: str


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
    # "video" or "call", so the UI can show calls in the audit tab and footage in
    # the library without hardcoding anything about either.
    kind: str


class VideoListResponse(BaseModel):
    count: int
    videos: list[VideoOut]


class DeleteResponse(BaseModel):
    video_id: str
    chunks_removed: int
    file_removed: bool
    transcript_removed: bool


class ClipRequest(BaseModel):
    video_id: str = Field(min_length=1, max_length=120)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    # A chunk boundary is where the chunker split the transcript, not where the
    # sentence started, so a little room either side is usually wanted.
    padding_seconds: float = Field(default=2.0, ge=0, le=30)


class AuditRequest(BaseModel):
    # A name, never a path. Resolved against backend/checklists/ below, and the
    # pattern is what stops "../../etc/passwd" from being a checklist name.
    checklist: str = Field(default="bfsi_call_audit", pattern=r"^[A-Za-z0-9_-]{1,60}$")
    # Omitted means "every call in the library", which is the whole point of the
    # audit view. Pass ids to audit a specific set, including footage if you want.
    video_ids: list[str] | None = Field(default=None, max_length=25)


class AuditMoment(BaseModel):
    """The single best match for one checklist item inside one recording."""

    video_id: str
    filename: str
    start: float
    end: float
    score: float
    text: str


class AuditItemOut(BaseModel):
    id: str
    label: str
    # The text actually searched for. Returned so the UI can show it and nobody
    # has to take on trust that it matches the label.
    query: str
    # video_id -> best moment, or None where the search came back empty for that
    # recording. A dict rather than a list because the UI renders a grid and
    # needs to look a cell up by column.
    moments: dict[str, AuditMoment | None]


class AuditVideoOut(BaseModel):
    video_id: str
    filename: str
    duration_seconds: float
    kind: str


class AuditResponse(BaseModel):
    checklist: str
    title: str
    # Carried in the response, not just the README, so the UI cannot show the
    # table without the caveat that goes with it.
    disclaimer: str
    videos: list[AuditVideoOut]
    items: list[AuditItemOut]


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

    hits = run_search(
        request.query,
        top_k=request.top_k,
        video_id=request.video_id,
        kind=request.kind,
    )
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
                kind=h.kind,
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
                # Checked against the filesystem, not just the recorded path: a
                # video ingested months ago may have been moved since, and the UI
                # uses this to decide whether to offer a clip at all.
                has_source=bool(v["source_path"]) and Path(v["source_path"]).exists(),
                kind=v["kind"],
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


# Sync def: cutting a clip re-encodes video and blocks for tens of seconds.
# FastAPI runs sync endpoints in a worker thread, keeping the event loop free.
@app.post("/clip")
def clip(request: ClipRequest) -> FileResponse:
    """Cut one moment out of the original file and return it as MP4 or M4A."""
    if request.end <= request.start:
        raise HTTPException(status_code=422, detail="end must be after start.")

    video = get_video(request.video_id)
    if video is None:
        raise HTTPException(status_code=404, detail=f"No video '{request.video_id}'.")

    # Only videos ingested by path can be clipped. Browser uploads are copied
    # into data/uploads, but the big datasets deliberately are not copied at all,
    # so "we have chunks for it" does not imply "we have the file".
    source = Path(video["source_path"]) if video["source_path"] else None
    if source is None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"'{request.video_id}' has no original file on this machine. Only "
                "videos ingested by path (scripts/ingest.py) can be clipped."
            ),
        )
    if not source.exists():
        raise HTTPException(
            status_code=410,
            detail=f"The original file for '{request.video_id}' has moved or been deleted.",
        )

    # An audio-only source cannot go into an .mp4 that a browser will treat as
    # playable sound, so the container follows the source rather than the endpoint
    # being video-shaped. Decided from the file's streams, not its extension.
    kind = media_kind(source)
    suffix, media_type = (".m4a", "audio/mp4") if kind == "audio" else (".mp4", "video/mp4")

    stem = f"{request.video_id}_{int(request.start)}-{int(request.end)}"
    destination = config.CLIPS_DIR / f"{stem}{suffix}"
    try:
        info = cut_clip(
            source, destination, request.start, request.end, request.padding_seconds
        )
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    print(
        f"[api] clip {stem}: {info['method']}, "
        f"{info['actual_duration']}s in {info['took_seconds']}s"
    )
    return FileResponse(
        path=destination,
        media_type=media_type,
        filename=f"{stem}{suffix}",
        headers={
            # Surfaced so a caller can tell an exact cut from a keyframe-aligned one.
            "X-Clip-Method": info["method"],
            "X-Clip-Duration": str(info["actual_duration"]),
        },
    )


@app.get("/moments/export")
def export_moments(
    query: str = Query(min_length=1, max_length=500),
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    top_k: int = Query(default=20, ge=1, le=100),
    video_id: str | None = Query(default=None, max_length=120),
    kind: str | None = Query(default=None, pattern="^(video|call)$"),
) -> Response:
    """Run a search and return the moments as a list an editor can work from."""
    hits = run_search(query, top_k=top_k, video_id=video_id, kind=kind)
    rows = [
        {
            "filename": h.filename,
            "video_id": h.video_id,
            "start": round(h.start, 2),
            "end": round(h.end, 2),
            "score": h.score,
            "text": h.text.strip(),
        }
        for h in hits
    ]

    slug = re.sub(r"[^A-Za-z0-9]+", "_", query).strip("_").lower()[:40] or "moments"

    if format == "json":
        return Response(
            content=json.dumps({"query": query, "count": len(rows), "moments": rows}, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{slug}.json"'},
        )

    # csv.writer with newline="" into a StringIO: quoting is the whole point here,
    # since transcript text is full of commas and quotation marks.
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["filename", "video_id", "start_seconds", "end_seconds", "score", "text"])
    for row in rows:
        writer.writerow(
            [row["filename"], row["video_id"], row["start"], row["end"], row["score"], row["text"]]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug}.csv"'},
    )


def load_checklist(name: str) -> dict:
    """Read one checklist out of backend/checklists/.

    The filename is built from a name validated by AuditRequest's pattern, so it
    cannot escape the folder. The resolved path is checked against the folder
    anyway: a second lock on a door that matters, and the one that keeps working
    if that pattern is ever loosened.
    """
    path = (config.CHECKLISTS_DIR / f"{name}.json").resolve()
    if config.CHECKLISTS_DIR.resolve() not in path.parents:
        raise HTTPException(status_code=400, detail="Invalid checklist name.")
    if not path.exists():
        available = sorted(p.stem for p in config.CHECKLISTS_DIR.glob("*.json"))
        raise HTTPException(
            status_code=404,
            detail=f"No checklist '{name}'. Available: {available}",
        )

    data = json.loads(path.read_text(encoding="utf-8"))
    if not data.get("items"):
        raise HTTPException(status_code=500, detail=f"Checklist '{name}' has no items.")
    return data


# Sync def: this runs one vector search per item per recording (30 for the six
# items across five calls) and embeds each query, so it blocks for a second or
# two. FastAPI runs sync endpoints in a worker thread, keeping the event loop free.
@app.post("/audit", response_model=AuditResponse)
def audit(request: AuditRequest) -> AuditResponse:
    """For each checklist item, the best-matching moment in each call.

    This surfaces evidence for a human reviewer. It is NOT a pass/fail verdict:
    a high score says "the closest thing in this call to that sentence is here",
    and a low score says the search found nothing close, which is weaker evidence
    than it looks - the thing may have been said in words the embedding model
    does not place nearby, or in a stretch Whisper mis-heard.
    """
    checklist = load_checklist(request.checklist)

    library = {v["video_id"]: v for v in list_videos()}
    if request.video_ids is None:
        # Default to the calls. Running a call checklist against a NASA interview
        # is meaningless, and this is the view's whole purpose.
        chosen = [v for v in library.values() if v["kind"] == "call"]
        if not chosen:
            raise HTTPException(
                status_code=409,
                detail=(
                    "No calls are indexed. Add some with: python scripts/ingest.py "
                    "<file> --kind call --chunk-seconds 15 --overlap 3"
                ),
            )
    else:
        missing = [vid for vid in request.video_ids if vid not in library]
        if missing:
            raise HTTPException(status_code=404, detail=f"Not indexed: {missing}")
        chosen = [library[vid] for vid in request.video_ids]

    items: list[AuditItemOut] = []
    for raw in checklist["items"]:
        # The query defaults to the label, so what is searched for is what is
        # shown on screen unless the checklist deliberately says otherwise.
        query = raw.get("query") or raw["label"]

        moments: dict[str, AuditMoment | None] = {}
        for video in chosen:
            hits = run_search(query, top_k=1, video_id=video["video_id"])
            if not hits:
                moments[video["video_id"]] = None
                continue
            hit = hits[0]
            moments[video["video_id"]] = AuditMoment(
                video_id=hit.video_id,
                filename=hit.filename,
                start=hit.start,
                end=hit.end,
                score=hit.score,
                text=hit.text.strip(),
            )

        items.append(
            AuditItemOut(
                id=raw.get("id") or raw["label"],
                label=raw["label"],
                query=query,
                moments=moments,
            )
        )

    print(f"[api] audit '{request.checklist}': {len(items)} items x {len(chosen)} recordings")
    return AuditResponse(
        checklist=checklist.get("name", request.checklist),
        title=checklist.get("title", request.checklist),
        disclaimer=checklist.get("_what_this_is_not", ""),
        videos=[
            AuditVideoOut(
                video_id=v["video_id"],
                filename=v["filename"],
                duration_seconds=v["duration_seconds"],
                kind=v["kind"],
            )
            for v in chosen
        ],
        items=items,
    )
