"""CLI: turn a video or audio file into a searchable index.

Pipeline: media -> transcript (slow, cached) -> ~30s chunks -> embeddings -> ChromaDB

Audio-only files work exactly like video: Whisper decodes both through PyAV, and
nothing downstream can tell the difference.

Usage, from the backend/ folder:
    python scripts/ingest.py ../sample/sample.mp4
    python scripts/ingest.py ../sample/sample.mp4 --force        # re-transcribe
    python scripts/ingest.py ../sample/sample.mp4 --reindex-only # skip transcription

    # Bias the decoder toward this project's jargon (PayLite, Razorpay, ...):
    python scripts/ingest.py ../sample/sample.mp4 --force --vocab-prompt

    # Short windows, for short recordings such as the synthetic calls:
    python scripts/ingest.py ../datasets/synthetic_calls/audio/call_1.wav \
        --kind call --chunk-seconds 15 --overlap 3
"""

import argparse
import sys
from pathlib import Path

# Make "app" importable no matter which folder you run this from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, transcribe  # noqa: E402
from app.chunker import chunk_segments  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Index a video for Footage Finder.")
    parser.add_argument("video", help="path to the video or audio file")
    parser.add_argument(
        "--video-id",
        help="name for the transcript + index entries (default: filename without extension)",
    )
    parser.add_argument(
        "--force", action="store_true", help="re-transcribe even if a transcript exists"
    )
    parser.add_argument(
        "--reindex-only",
        action="store_true",
        help="reuse the existing transcript, just rebuild chunks and embeddings",
    )
    # Per-ingest chunking. The 30s/5s defaults in config.py suit a talking-head
    # interview, where one idea takes most of a minute to state. A 90-second phone
    # call is different: a whole exchange ("the rate is 14.5%", "that is the late
    # fee") lands in a few seconds, so a 30s window swallows several unrelated
    # topics into one vector and the timestamp it returns points at the start of
    # the window rather than at the thing being asked about. Overriding per ingest
    # rather than in config.py keeps the video defaults untouched: one index holds
    # both kinds of material, chunked the way each one deserves.
    parser.add_argument(
        "--chunk-seconds",
        type=float,
        default=None,
        help=f"window length in seconds (default: {config.CHUNK_SECONDS:g}, from config)",
    )
    parser.add_argument(
        "--overlap",
        type=float,
        default=None,
        help=f"overlap between windows in seconds (default: {config.CHUNK_OVERLAP_SECONDS:g})",
    )
    # One index holds footage and recorded calls together. They are genuinely
    # different material and some queries belong to one kind only, so each chunk
    # records which it came from and a search can be narrowed to either.
    parser.add_argument(
        "--kind",
        choices=("video", "call"),
        default="video",
        help="what this recording is, for filtering searches (default: video)",
    )
    # Off by default. The list in config.VOCAB_PROMPT is the vocabulary of ONE
    # video, and biasing the decoder toward those words on anything else does
    # real damage: on a banking call it turned "what rate am I paying" into
    # "what RAG am I paying". A hint helps only where the words belong.
    parser.add_argument(
        "--vocab-prompt",
        action="store_true",
        help=(
            "bias the decoder toward the project vocabulary in config.VOCAB_PROMPT "
            "(PayLite, Razorpay, idempotent...). Only use this on material that "
            "actually contains those words."
        ),
    )
    args = parser.parse_args()

    if args.chunk_seconds is not None and args.chunk_seconds <= 0:
        print("ERROR: --chunk-seconds must be positive", file=sys.stderr)
        return 1
    if args.overlap is not None and args.chunk_seconds is not None and args.overlap >= args.chunk_seconds:
        print("ERROR: --overlap must be smaller than --chunk-seconds", file=sys.stderr)
        return 1

    video_path = Path(args.video).expanduser().resolve()
    video_id = args.video_id or video_path.stem

    # --- Step 1: transcript (the slow part, so never redo it by accident) ---
    has_transcript = transcribe.transcript_path(video_id).exists()

    if args.reindex_only:
        if not has_transcript:
            print(f"ERROR: --reindex-only needs an existing transcript for '{video_id}'", file=sys.stderr)
            return 1
        data = transcribe.load_transcript(video_id)
        print(f"[ingest] reusing transcript: {data['segment_count']} segments")
    elif has_transcript and not args.force:
        data = transcribe.load_transcript(video_id)
        print(
            f"[ingest] transcript exists ({data['segment_count']} segments). "
            "Use --force to re-transcribe."
        )
    else:
        if not video_path.exists():
            print(f"ERROR: no file at {video_path}", file=sys.stderr)
            return 1
        prompt = config.VOCAB_PROMPT if args.vocab_prompt else config.WHISPER_INITIAL_PROMPT
        if prompt:
            print(f"[ingest] vocabulary prompt: {prompt[:60]}...")
        data = transcribe.transcribe_video(video_path, video_id, initial_prompt=prompt)

    # --- Step 2 + 3: chunk, then embed into ChromaDB ---
    # Imported here, not at the top, so --help stays instant instead of
    # waiting for torch to load.
    from app.store import count_chunks, index_chunks

    window = args.chunk_seconds if args.chunk_seconds is not None else config.CHUNK_SECONDS
    overlap = args.overlap if args.overlap is not None else config.CHUNK_OVERLAP_SECONDS
    chunks = chunk_segments(data["segments"], window_seconds=window, overlap_seconds=overlap)
    print(
        f"[ingest] {data['segment_count']} segments -> {len(chunks)} chunks "
        f"({window:g}s windows, {overlap:g}s overlap)"
    )
    # filename and duration ride along on the chunks so GET /videos can describe
    # this video too, not just ones added through the API.
    index_chunks(
        video_id,
        chunks,
        filename=video_path.name,
        duration_seconds=data.get("duration_seconds"),
        # Ingesting by path deliberately does NOT copy the file. Recording the
        # resolved path is what lets clip export reach the original later.
        source_path=str(video_path.resolve()),
        size_bytes=video_path.stat().st_size if video_path.exists() else None,
        kind=args.kind,
    )

    print(
        f"\n[ingest] done. '{video_id}' is searchable "
        f"({count_chunks(video_id)} chunks, {count_chunks()} in the index overall)."
    )
    print('[ingest] try:  python scripts/search_cli.py "your question here"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
