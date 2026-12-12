"""Turn a natural-language query into timestamped results."""

from __future__ import annotations

from dataclasses import dataclass

from . import config
from .store import embed_texts, get_collection


@dataclass
class SearchResult:
    rank: int
    start: float
    end: float
    text: str
    score: float  # 1.0 = identical meaning, 0.0 = unrelated
    video_id: str


def search(query: str, top_k: int | None = None, video_id: str | None = None) -> list[SearchResult]:
    """Find the chunks whose meaning is closest to the query."""
    top_k = top_k if top_k is not None else config.TOP_K
    query = query.strip()
    if not query:
        return []

    collection = get_collection()
    if collection.count() == 0:
        return []

    # The query goes through the exact same embedding model as the chunks did.
    # That shared vector space is the entire trick: it is why "how did you avoid
    # double charging" can match a chunk that never uses those words.
    response = collection.query(
        query_embeddings=embed_texts([query]),
        n_results=min(top_k, collection.count()),
        where={"video_id": video_id} if video_id else None,
    )

    results: list[SearchResult] = []
    for i, (doc, meta, distance) in enumerate(
        zip(response["documents"][0], response["metadatas"][0], response["distances"][0])
    ):
        results.append(
            SearchResult(
                rank=i + 1,
                start=float(meta["start"]),
                end=float(meta["end"]),
                text=doc,
                # Chroma returns cosine *distance*. Similarity is 1 - distance.
                score=round(1.0 - float(distance), 4),
                video_id=str(meta["video_id"]),
            )
        )
    return results


def format_timestamp(seconds: float) -> str:
    """7.5 -> '0:07'. Used by the CLI and later by the UI."""
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"
