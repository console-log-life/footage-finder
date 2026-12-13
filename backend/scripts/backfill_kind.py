"""One-time migration: tag chunks indexed before the kind field existed.

Search can be limited to footage or to calls, which works off a "kind" field on
every chunk's metadata. An index built before that field existed has chunks
without it, and a positive metadata filter ("kind is video") does not match a
chunk that has no kind at all - so those videos would quietly vanish from a
filtered search.

This rewrites metadata only. The vectors and the HNSW graph are untouched, which
is the point: deleting and re-adding the chunks would change their insertion
order, and that shifts the top-1 result on this index by about a rank, so the
documented eval numbers would stop being comparable.

Safe to run twice; already-tagged chunks are skipped.

Usage, from the backend/ folder:
    python scripts/backfill_kind.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    from app.store import DEFAULT_KIND, backfill_kind, list_videos

    tagged = backfill_kind(DEFAULT_KIND)
    if not tagged:
        print("[backfill] nothing to do: every chunk already has a kind")

    for video in list_videos():
        print(f"  {video['kind']:<6} {video['video_id']}  ({video['chunk_count']} chunks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
