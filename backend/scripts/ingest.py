"""CLI: turn a video into a transcript (and, from Phase B on, a search index).

Usage, from the backend/ folder:
    python scripts/ingest.py ../sample/sample.mp4
    python scripts/ingest.py ../sample/sample.mp4 --force
"""

import argparse
import sys
from pathlib import Path

# Make "app" importable no matter which folder you run this from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import transcribe  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcribe a video for Footage Finder.")
    parser.add_argument("video", help="path to the video file")
    parser.add_argument(
        "--video-id",
        help="name used for the transcript file (default: the video's filename without extension)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-transcribe even if a transcript already exists",
    )
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    if not video_path.exists():
        print(f"ERROR: no file at {video_path}", file=sys.stderr)
        return 1

    video_id = args.video_id or video_path.stem

    # Transcribing is the slow step, so never redo it by accident.
    existing = transcribe.transcript_path(video_id)
    if existing.exists() and not args.force:
        data = transcribe.load_transcript(video_id)
        print(
            f"[ingest] transcript already exists: {existing}\n"
            f"[ingest] {data['segment_count']} segments, "
            f"{data['duration_seconds']:.0f}s of video. Use --force to redo it."
        )
        return 0

    data = transcribe.transcribe_video(video_path, video_id)

    print("\n--- first 5 segments ---")
    for s in data["segments"][:5]:
        print(f"  [{s['start']:>7.2f}s -> {s['end']:>7.2f}s]  {s['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
