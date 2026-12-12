"""CLI: search inside an indexed video by meaning.

Usage, from the backend/ folder:
    python scripts/search_cli.py "how did you stop double payments"
    python scripts/search_cli.py            # interactive, keeps the model loaded
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402


def show(query: str, top_k: int, video_id: str | None) -> None:
    from app.search import format_timestamp, search

    results = search(query, top_k=top_k, video_id=video_id)
    print(f'\nQuery: "{query}"')
    if not results:
        print("  no results - is anything indexed? run scripts/ingest.py first")
        return
    for r in results:
        bar = "#" * max(1, round(r.score * 20))
        print(
            f"  {r.rank}. [{format_timestamp(r.start)} - {format_timestamp(r.end)}]  "
            f"score {r.score:.3f}  {bar}"
        )
        print(f"     {r.text[:160]}{'...' if len(r.text) > 160 else ''}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Search inside a video by meaning.")
    parser.add_argument("query", nargs="*", help="your question (omit for interactive mode)")
    parser.add_argument("--top-k", type=int, default=config.TOP_K)
    parser.add_argument("--video-id", default=None, help="restrict to one video")
    args = parser.parse_args()

    if args.query:
        show(" ".join(args.query), args.top_k, args.video_id)
        return 0

    # Interactive mode: loading the embedding model costs a few seconds, so it is
    # worth keeping the process alive across several queries.
    print("Footage Finder search. Blank line or Ctrl-C to quit.")
    while True:
        try:
            query = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not query:
            return 0
        show(query, args.top_k, args.video_id)


if __name__ == "__main__":
    raise SystemExit(main())
