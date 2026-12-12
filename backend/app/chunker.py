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

    return chunks


def chunks_to_dicts(chunks: list[Chunk]) -> list[dict]:
    return [asdict(c) for c in chunks]
