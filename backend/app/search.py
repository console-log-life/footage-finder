"""Turn a natural-language query into timestamped results."""

from __future__ import annotations

from dataclasses import dataclass

from . import config
from .store import embed_texts, get_collection, where_clause


@dataclass
class SearchResult:
    rank: int
    start: float
    end: float
    text: str
    score: float  # 1.0 = identical meaning, 0.0 = unrelated
    video_id: str
    # The browser plays local files, not anything this server streams, so the UI
    # needs the original filename to tell which file a result belongs to.
    filename: str = ""
    # "video" or "call"; see store.KINDS.
    kind: str = "video"


def overlap_ratio(a: SearchResult, b: SearchResult) -> float:
    """How much two results cover the same time, as a fraction of the SHORTER one.

    Measuring against the shorter result is deliberate: a 10s chunk sitting entirely
    inside a 40s chunk is the same moment told twice, and dividing by the shorter
    span reports that as 1.0. Dividing by the longer span would call it 0.25 and let
    the duplicate through.
    """
    # Different videos are never duplicates of each other, however similar their
    # timestamps look. Without this check a library of videos would hide real
    # results from one video because another video matched the same clock range.
    if a.video_id != b.video_id:
        return 0.0
    overlap = min(a.end, b.end) - max(a.start, b.start)
    if overlap <= 0:
        return 0.0
    shorter = min(a.end - a.start, b.end - b.start)
    if shorter <= 0:
        return 0.0
    return overlap / shorter


def deduplicate(candidates: list[SearchResult], top_k: int, ratio: float) -> list[SearchResult]:
    """Keep the best-scoring result per moment, then fill up to top_k.

    `candidates` must already be ordered best-first. Walking it in that order and
    rejecting anything that overlaps an already-kept result means the kept one is
    always the higher-scoring of the pair, so no explicit comparison is needed.
    """
    kept: list[SearchResult] = []
    for candidate in candidates:
        if any(overlap_ratio(candidate, k) > ratio for k in kept):
            continue
        kept.append(candidate)
        if len(kept) == top_k:
            break
    # rank is positional and must stay 1..n contiguous after the drops.
    for i, result in enumerate(kept):
        result.rank = i + 1
    return kept


def search(
    query: str,
    top_k: int | None = None,
    video_id: str | None = None,
    kind: str | None = None,
) -> list[SearchResult]:
    """Find the chunks whose meaning is closest to the query.

    With video_id=None this searches the whole library and results can interleave
    videos; pass a video_id to restrict it to one. Note that de-duplication below
    compares time ranges only, so two videos CAN legitimately return overlapping
    timestamps - that is why the overlap check also requires the same video_id.

    kind narrows to one half of the library ("video" or "call"). Left as None the
    whole library is searched, which is what the search page does by default.
    """
    top_k = top_k if top_k is not None else config.TOP_K
    query = query.strip()
    if not query:
        return []

    collection = get_collection()
    available = collection.count()
    if available == 0:
        return []

    # Ask for more than we need, because de-duplication below discards some. Without
    # over-fetching, dropping a duplicate would shrink the result list instead of
    # letting the next distinct moment take its place.
    fetch = min(max(top_k * 4, top_k), available)

    # The query goes through the exact same embedding model as the chunks did.
    # That shared vector space is the entire trick: it is why "how did you avoid
    # double charging" can match a chunk that never uses those words.
    response = collection.query(
        query_embeddings=embed_texts([query]),
        n_results=fetch,
        where=where_clause(video_id, kind),
    )

    # Chroma returns these ordered by ascending distance, i.e. best match first.
    #
    # A deleted video can leave vectors behind in the HNSW segment after its
    # metadata record is gone, so query() can return an id whose metadata is None.
    # Those ghosts have no timestamps and nothing to seek to; skip them rather than
    # fail the whole search, and renumber the ranks around them.
    candidates: list[SearchResult] = []
    ghosts = 0
    for doc, meta, distance in zip(
        response["documents"][0], response["metadatas"][0], response["distances"][0]
    ):
        if not meta or meta.get("start") is None:
            ghosts += 1
            continue
        candidates.append(
            SearchResult(
                rank=len(candidates) + 1,
                start=float(meta["start"]),
                end=float(meta["end"]),
                text=doc,
                # Chroma returns cosine *distance*. Similarity is 1 - distance.
                score=round(1.0 - float(distance), 4),
                video_id=str(meta["video_id"]),
                filename=str(meta.get("filename") or ""),
                kind=str(meta.get("kind") or "video"),
            )
        )

    if ghosts:
        print(
            f"[search] skipped {ghosts} vector(s) with no metadata "
            f"(left over from a deleted video)"
        )

    return deduplicate(candidates, top_k, config.DEDUP_OVERLAP_RATIO)


def format_timestamp(seconds: float) -> str:
    """7.5 -> '0:07'. Used by the CLI and later by the UI."""
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"
