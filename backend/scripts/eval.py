"""Measure search quality against an eval file.

A result counts as correct when its [start, end] window overlaps the expected
range at all. Overlap rather than exact match is the right test here, because
chunk boundaries are decided by the chunker, not by the person writing the
expected answers.

Each item may carry its own "video_id" to pin it to one video. Otherwise the
file-level "video_id" applies, and if that is absent too the query runs across the
whole library. That is what lets one eval file span a library while the original
single-video eval.json keeps behaving exactly as before.

Usage, from the backend/ folder:
    python scripts/eval.py
    python scripts/eval.py --eval-file evals/TEMPLATE.json --top-k 3
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.search import format_timestamp, search  # noqa: E402


def overlaps(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    """True when two time ranges share any time at all."""
    return a_start < b_end and a_end > b_start


def accepted_ranges(
    item: dict, default_video_id: str | None, aliases: dict[str, str]
) -> list[tuple[str | None, float, float]]:
    """Normalise an item into a list of acceptable (video_id, start, end).

    Two formats are supported. The original one carries a single
    expected_start/expected_end. The newer one carries an "expected" LIST,
    because a question is often answered properly in more than one place, and
    across more than one video: scoring only the first would mark a genuinely
    correct answer wrong.

    Entries may be {"video_id", "start", "end"} or a bare [video_id, start, end].
    """

    def resolve(name: str | None) -> str | None:
        return aliases.get(name, name) if name is not None else None

    raw = item.get("expected")
    if raw:
        out: list[tuple[str | None, float, float]] = []
        for entry in raw:
            if isinstance(entry, dict):
                out.append(
                    (resolve(entry.get("video_id", default_video_id)),
                     float(entry["start"]), float(entry["end"]))
                )
            else:
                vid, start, end = entry
                out.append((resolve(vid), float(start), float(end)))
        return out

    return [(
        resolve(item.get("video_id", default_video_id)),
        float(item["expected_start"]),
        float(item["expected_end"]),
    )]


def is_correct(result, ranges: list[tuple[str | None, float, float]]) -> bool:
    """A result is correct if it matches ANY accepted range.

    Matching means the same video AND overlapping time. The video check is what
    stops a right-sounding answer from the wrong interview counting: three people
    here discuss the same mission, so timestamps alone prove nothing.
    """
    for video_id, start, end in ranges:
        if video_id is not None and result.video_id != video_id:
            continue
        if overlaps(result.start, result.end, start, end):
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Footage Finder search.")
    parser.add_argument("--eval-file", default=str(Path(__file__).resolve().parent.parent / "eval.json"))
    parser.add_argument("--top-k", type=int, default=3, help="how many results to consider")
    args = parser.parse_args()

    eval_path = Path(args.eval_file)
    # Resolve a relative path against backend/, not the shell's current directory,
    # so `--eval-file evals/nasa.json` works from the project root as well.
    if not eval_path.is_absolute():
        eval_path = Path(__file__).resolve().parent.parent / eval_path
    if not eval_path.exists():
        print(f"ERROR: no eval file at {eval_path}", file=sys.stderr)
        return 1

    spec = json.loads(eval_path.read_text(encoding="utf-8"))
    queries = spec.get("queries", [])
    if not queries:
        print("ERROR: eval file has no queries", file=sys.stderr)
        return 1

    status = spec.get("_status")
    if status:
        print(f"!! {status}\n")

    # File-level default; an item's own video_id wins over it.
    default_video_id = spec.get("video_id")
    # Short names like "lauretta" -> the real video_id, so queries stay readable.
    aliases = spec.get("_video_ids", {})

    top1_hits = 0
    top3_hits = 0
    rows = []

    for item in queries:
        ranges = accepted_ranges(item, default_video_id, aliases)

        # An item listing several acceptable videos must be searched across the
        # whole library; filtering to one would decide the answer in advance.
        videos_named = {v for v, _, _ in ranges if v}
        scope = videos_named.pop() if len(videos_named) == 1 and "expected" not in item else None

        results = search(item["query"], top_k=args.top_k, video_id=scope)

        correct_rank = next((r.rank for r in results if is_correct(r, ranges)), None)

        if correct_rank == 1:
            top1_hits += 1
        if correct_rank is not None and correct_rank <= 3:
            top3_hits += 1

        # Display real video_ids back as their short names; the full filenames are
        # far too long to line up in a table and all share a prefix.
        short = {real: name for name, real in aliases.items()}
        shown = ", ".join(
            f"{short.get(v, v or 'any')} {format_timestamp(s)}-{format_timestamp(e)}"
            for v, s, e in ranges
        )
        top = results[0] if results else None
        rows.append(
            {
                "id": item["id"],
                "query": item["query"],
                "type": item.get("type", "?"),
                "expected": shown,
                "got": f"{short.get(top.video_id, top.video_id)[:10]} "
                       f"{format_timestamp(top.start)}-{format_timestamp(top.end)}"
                if top
                else "-",
                "rank": correct_rank,
            }
        )

    total = len(queries)
    print(
        f"{'id':<3} {'type':<11} {'expected (accepted ranges)':<42} "
        f"{'top-1 returned':<22} {'rank':<5} query"
    )
    print("-" * 150)
    for row in rows:
        rank = str(row["rank"]) if row["rank"] else "MISS"
        print(
            f"{row['id']:<3} {row['type']:<11} {row['expected']:<42} "
            f"{row['got']:<22} {rank:<5} {row['query']}"
        )

    print("-" * 150)
    print(f"Top-1 accuracy: {top1_hits}/{total} = {top1_hits / total:.0%}")
    print(f"Top-3 accuracy: {top3_hits}/{total} = {top3_hits / total:.0%}")

    # Break the score down by query type: the paraphrase number is the one that
    # actually says whether meaning-based search is working.
    for kind in ("paraphrase", "keyword"):
        subset = [r for r in rows if r["type"] == kind]
        if subset:
            t1 = sum(1 for r in subset if r["rank"] == 1)
            t3 = sum(1 for r in subset if r["rank"] and r["rank"] <= 3)
            print(
                f"  {kind:<11} top-1 {t1}/{len(subset)}  top-3 {t3}/{len(subset)}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
