"""Group short transcript segments into ~30s overlapping windows.

Why not embed each segment on its own? A 4-second segment like "Then RazerPay
handles the payment." carries almost no context, so its embedding is noisy and
matches badly. A 30s window carries a whole idea, which is what you actually
want to search for.

Why overlap? Without it, an idea that straddles a window boundary gets split in
half and neither half matches well. 5s of overlap means boundary-straddling
ideas still land intact in at least one window.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from . import config


@dataclass
class Chunk:
    index: int
    start: float  # seconds; this is what the video player seeks to
    end: float
    text: str


def chunk_segments(
    segments: list[dict],
    window_seconds: float | None = None,
    overlap_seconds: float | None = None,
) -> list[Chunk]:
    """Slide a window over the timeline and collect the segments inside each position."""
    window = window_seconds if window_seconds is not None else config.CHUNK_SECONDS
    overlap = overlap_seconds if overlap_seconds is not None else config.CHUNK_OVERLAP_SECONDS

    if not segments:
        return []
    if overlap >= window:
        raise ValueError(f"overlap ({overlap}s) must be smaller than window ({window}s)")

    stride = window - overlap  # how far the window advances each step
    total = segments[-1]["end"]

    chunks: list[Chunk] = []
    seen: set[tuple[float, float]] = set()
    start = 0.0

    while start < total:
        window_end = start + window
        # A segment belongs to this window if the two time ranges overlap at all.
        inside = [s for s in segments if s["start"] < window_end and s["end"] > start]

        if inside:
            # Snap the chunk to real segment boundaries rather than the raw window edges,
            # so the timestamp we store always points at actual speech.
            span = (inside[0]["start"], inside[-1]["end"])
            # Near the end of a video consecutive windows can capture the same segments;
            # storing that twice would just duplicate results.
            if span not in seen:
                seen.add(span)
                chunks.append(
                    Chunk(
                        index=len(chunks),
                        start=inside[0]["start"],
                        end=inside[-1]["end"],
                        text=" ".join(s["text"] for s in inside),
                    )
                )
        start += stride

    return _drop_near_empty(_merge_short_chunks(chunks))


def _merge_short_chunks(
    chunks: list[Chunk], min_seconds: float | None = None
) -> list[Chunk]:
    """Fold chunks shorter than MIN_CHUNK_SECONDS into a neighbour.

    The sample video ends with a 2s "Thank you for watching." Left alone it becomes
    its own chunk: short, generic, and still ranked against real content. Merging it
    backwards keeps its words searchable while making its timestamp point at the
    substantial passage it belongs to.
    """
    minimum = min_seconds if min_seconds is not None else config.MIN_CHUNK_SECONDS
    if not chunks or minimum <= 0:
        return chunks

    merged: list[Chunk] = []
    for chunk in chunks:
        too_short = (chunk.end - chunk.start) < minimum
        # Only merge into a neighbour that is actually adjacent. A short chunk
        # separated from the previous one by a long silence must be left alone:
        # swallowing it would stretch that chunk across the gap and produce a
        # timestamp pointing at silence rather than at speech.
        adjacent = bool(merged) and (chunk.start - merged[-1].end) <= minimum
        if too_short and adjacent:
            previous = merged[-1]
            previous.end = max(previous.end, chunk.end)
            previous.text = f"{previous.text} {chunk.text}".strip()
            continue
        merged.append(chunk)

    # A short FIRST chunk has no previous chunk to merge into, so it is folded
    # forwards into the second one instead.
    if (
        len(merged) > 1
        and (merged[0].end - merged[0].start) < minimum
        and (merged[1].start - merged[0].end) <= minimum
    ):
        first, second = merged[0], merged[1]
        second.start = min(second.start, first.start)
        second.text = f"{first.text} {second.text}".strip()
        merged.pop(0)

    # index is positional, so it has to be rebuilt after any removal.
    for i, chunk in enumerate(merged):
        chunk.index = i
    return merged


def _drop_near_empty(chunks: list[Chunk], min_chars: int | None = None) -> list[Chunk]:
    """Discard chunks with too little text to carry meaning.

    Length in seconds is not the same as content: a 30s window over a video's
    closing "room tone" is long but says nothing. Embedding it anyway produces a
    vector that can out-rank real answers on vague queries, so it is dropped.
    """
    minimum = min_chars if min_chars is not None else config.MIN_CHUNK_CHARS
    if minimum <= 0:
        return chunks

    kept = [c for c in chunks if len(c.text.strip()) >= minimum]
    dropped = len(chunks) - len(kept)
    if dropped:
        print(f"[chunker] dropped {dropped} near-empty chunk(s) (under {minimum} chars)")

    for i, chunk in enumerate(kept):
        chunk.index = i
    return kept


def chunks_to_dicts(chunks: list[Chunk]) -> list[dict]:
    return [asdict(c) for c in chunks]
