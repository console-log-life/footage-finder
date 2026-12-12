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
from sentence_transformers import SentenceTransformer

_embedder: SentenceTransformer | None = None


def get_embedder() -> SentenceTransformer:
    """Load the sentence-transformer once per process (~90MB for MiniLM)."""
    global _embedder
    if _embedder is None:
        print(f"[store] loading embedding model '{config.EMBED_MODEL}'...")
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


def index_chunks(video_id: str, chunks: list[Chunk]) -> int:
    """Store chunks for one video. Re-running replaces that video's chunks rather
    than duplicating them, so ingest is safe to repeat."""
    if not chunks:
        return 0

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
            {"video_id": video_id, "chunk_index": c.index, "start": c.start, "end": c.end}
            for c in chunks
        ],
    )
    print(f"[store] indexed {len(chunks)} chunks for '{video_id}'")
    return len(chunks)


def count_chunks(video_id: str | None = None) -> int:
    collection = get_collection()
    if video_id is None:
        return collection.count()
    return len(collection.get(where={"video_id": video_id}, include=[])["ids"])
