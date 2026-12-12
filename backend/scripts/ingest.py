"""CLI: turn a video into a searchable index.

Pipeline: video -> transcript (slow, cached) -> ~30s chunks -> embeddings -> ChromaDB

Usage, from the backend/ folder:
    python scripts/ingest.py ../sample/sample.mp4
    python scripts/ingest.py ../sample/sample.mp4 --force        # re-transcribe
    python scripts/ingest.py ../sample/sample.mp4 --reindex-only # skip transcription
"""

import argparse
import sys
from pathlib import Path

# Make "app" importable no matter which folder you run this from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import transcribe  # noqa: E402
from app.chunker import chunk_segments  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Index a video for Footage Finder.")
    parser.add_argument("video", help="path to the video file")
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
    args = parser.parse_args()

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
        data = transcribe.transcribe_video(video_path, video_id)

    # --- Step 2 + 3: chunk, then embed into ChromaDB ---
    # Imported here, not at the top, so --help stays instant instead of
    # waiting for torch to load.
    from app.store import count_chunks, index_chunks

    chunks = chunk_segments(data["segments"])
    print(f"[ingest] {data['segment_count']} segments -> {len(chunks)} chunks")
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
    )

    print(
        f"\n[ingest] done. '{video_id}' is searchable "
        f"({count_chunks(video_id)} chunks, {count_chunks()} in the index overall)."
    )
    print('[ingest] try:  python scripts/search_cli.py "your question here"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
