"""Embed chunks and keep them in ChromaDB so they survive between runs.

The embedding step is deliberately explicit here rather than handed to Chroma's
built-in embedding function, because the whole point of the project is the
meaning-based lookup and it should be visible in the code.
"""

from __future__ import annotations

from . import config
from .chunker import Chunk

import chromadb
from chromadb.config import Settings

# sentence_transformers is NOT imported at module level on purpose: importing it
# pulls all of torch into the process (hundreds of MB). On an 8GB machine that
# alone is enough to make the later Whisper load fail with mkl_malloc errors.
# It is imported inside get_embedder() instead, so a process that only
# transcribes never pays for it.
_embedder = None


def get_embedder():
    """Load the sentence-transformer once per process (~90MB for MiniLM)."""
    global _embedder
    if _embedder is None:
        print(f"[store] loading embedding model '{config.EMBED_MODEL}'...")
        import torch
        from sentence_transformers import SentenceTransformer

        # Same reason as WHISPER_CPU_THREADS: keep the memory footprint modest.
        torch.set_num_threads(config.TORCH_THREADS)
        _embedder = SentenceTransformer(config.EMBED_MODEL)
    return _embedder


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Turn text into vectors, L2-normalised so cosine distance behaves predictably."""
    model = get_embedder()
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return vectors.tolist()


def get_collection():
    """Open (or create) the persistent collection on disk."""
    # Telemetry off: it phones home, and chromadb 0.5.23 calls the installed posthog
    # with the wrong signature anyway, which floods stdout with errors.
    client = chromadb.PersistentClient(
        path=str(config.CHROMA_DIR),
        settings=Settings(anonymized_telemetry=False),
    )
    # Chroma defaults to squared-L2 distance. Our vectors are normalised, so cosine
    # is the meaningful metric and must be requested explicitly at creation time.
    return client.get_or_create_collection(
        name=config.CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )


# What a recording IS, for filtering. "video" is footage; "call" is a recorded
# phone call. One index holds both, and some queries genuinely belong to one kind
# only: "how did you stop users being billed more than once" asked of the whole
# library returns a card-dispute call above the walkthrough it was written for,
# because the two really are about the same thing. The tag is what lets a search
# say which half of the library it meant.
KINDS = ("video", "call")
DEFAULT_KIND = "video"


def index_chunks(
    video_id: str,
    chunks: list[Chunk],
    filename: str | None = None,
    duration_seconds: float | None = None,
    source_path: str | None = None,
    size_bytes: int | None = None,
    kind: str = DEFAULT_KIND,
) -> int:
    """Store chunks for one video alongside any other videos already indexed.

    Scoped deletion is what makes a library possible: only THIS video's chunks are
    cleared, so re-uploading one video never disturbs the others. ids are
    "<video_id>:<index>", so two videos cannot collide.

    filename and duration are carried on every chunk because Chroma has nowhere
    else to put per-video facts, and GET /videos reconstructs the library by
    grouping chunks on video_id.
    """
    if not chunks:
        return 0
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")

    collection = get_collection()

    # Clear this video's old chunks first; otherwise a re-ingest with different
    # chunk settings would leave stale entries behind alongside the new ones.
    existing = collection.get(where={"video_id": video_id}, include=[])
    if existing["ids"]:
        collection.delete(ids=existing["ids"])
        print(f"[store] removed {len(existing['ids'])} previously indexed chunks for '{video_id}'")

    texts = [c.text for c in chunks]
    collection.add(
        ids=[f"{video_id}:{c.index}" for c in chunks],
        embeddings=embed_texts(texts),
        documents=texts,
        metadatas=[
            {
                "video_id": video_id,
                "chunk_index": c.index,
                "start": c.start,
                "end": c.end,
                # Chroma rejects None, so these always get a concrete value.
                "filename": filename or "",
                "duration_seconds": float(duration_seconds or 0.0),
                # Where the original file lives, when it was ingested by path.
                # Clip export needs it, and an uploaded copy is not good enough:
                # multi-hundred-MB files are deliberately never copied into
                # data/uploads. Empty means "we do not have the original".
                "source_path": source_path or "",
                # Lets the UI recognise a file the user re-picks without
                # re-uploading hundreds of MB to re-transcribe what we already have.
                "size_bytes": int(size_bytes or 0),
                # "video" or "call". See KINDS above.
                "kind": kind,
            }
            for c in chunks
        ],
    )
    print(f"[store] indexed {len(chunks)} chunks for '{video_id}'")
    return len(chunks)


def list_videos() -> list[dict]:
    """Every indexed video, rebuilt by grouping chunks on video_id.

    There is no separate videos table: the chunks ARE the record of what is
    indexed, so this can never disagree with what search can actually return.
    """
    collection = get_collection()
    records = collection.get(include=["metadatas"])

    videos: dict[str, dict] = {}
    for meta in records["metadatas"] or []:
        vid = str(meta.get("video_id", ""))
        if not vid:
            continue
        entry = videos.setdefault(
            vid,
            {
                "video_id": vid,
                "filename": str(meta.get("filename") or ""),
                "duration_seconds": float(meta.get("duration_seconds") or 0.0),
                "source_path": str(meta.get("source_path") or ""),
                "size_bytes": int(meta.get("size_bytes") or 0),
                # Chunks indexed before the tag existed have no kind; they are
                # all footage, which is what DEFAULT_KIND says.
                "kind": str(meta.get("kind") or DEFAULT_KIND),
                "chunk_count": 0,
            },
        )
        entry["chunk_count"] += 1
        # Older chunks were indexed before these fields existed; prefer any
        # non-empty value we find rather than whichever chunk happened to be first.
        if not entry["filename"] and meta.get("filename"):
            entry["filename"] = str(meta["filename"])
        if not entry["duration_seconds"] and meta.get("duration_seconds"):
            entry["duration_seconds"] = float(meta["duration_seconds"])
        if not entry["source_path"] and meta.get("source_path"):
            entry["source_path"] = str(meta["source_path"])
        if not entry["size_bytes"] and meta.get("size_bytes"):
            entry["size_bytes"] = int(meta["size_bytes"])

    return sorted(videos.values(), key=lambda v: v["video_id"])


def where_clause(video_id: str | None = None, kind: str | None = None) -> dict | None:
    """Build Chroma's metadata filter for a video, a kind, both or neither.

    Chroma takes a single {key: value} map for one condition but demands an
    explicit $and once there are two, so this cannot just be a dict literal at
    the call site.
    """
    conditions: list[dict] = []
    if video_id:
        conditions.append({"video_id": video_id})
    if kind:
        conditions.append({"kind": kind})
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


def backfill_kind(kind: str = DEFAULT_KIND) -> int:
    """Give every chunk that predates the kind tag one, without re-embedding.

    collection.update() with metadatas only rewrites metadata: the vectors and
    the HNSW graph are left exactly as they were. That matters more than the few
    seconds it saves. Deleting and re-adding the chunks would change their
    insertion order, which measurably shifts the top-1 result on this index by
    about a rank, and the documented eval numbers would no longer be comparable
    to the ones they are being compared against.

    Idempotent: chunks that already carry a kind are skipped.
    """
    collection = get_collection()
    records = collection.get(include=["metadatas"])

    ids: list[str] = []
    metadatas: list[dict] = []
    for chunk_id, meta in zip(records["ids"], records["metadatas"] or []):
        if meta.get("kind"):
            continue
        ids.append(chunk_id)
        metadatas.append({**meta, "kind": kind})

    if ids:
        collection.update(ids=ids, metadatas=metadatas)
        print(f"[store] tagged {len(ids)} untagged chunk(s) as kind='{kind}'")
    return len(ids)


def get_video(video_id: str) -> dict | None:
    """One video's record, or None if nothing by that id is indexed."""
    return next((v for v in list_videos() if v["video_id"] == video_id), None)


def delete_video(video_id: str) -> int:
    """Remove one video's chunks, leaving every other video untouched."""
    collection = get_collection()
    ids = collection.get(where={"video_id": video_id}, include=[])["ids"]
    if ids:
        collection.delete(ids=ids)
    return len(ids)


def count_chunks(video_id: str | None = None) -> int:
    collection = get_collection()
    if video_id is None:
        return collection.count()
    return len(collection.get(where={"video_id": video_id}, include=[])["ids"])


def clear_index() -> int:
    """Remove every chunk from the index.

    This project searches one video at a time, so a new upload replaces whatever
    was there before rather than adding to it.
    """
    collection = get_collection()
    ids = collection.get(include=[])["ids"]
    if ids:
        collection.delete(ids=ids)
    return len(ids)
