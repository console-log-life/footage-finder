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


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Footage Finder search.")
    parser.add_argument("--eval-file", default=str(Path(__file__).resolve().parent.parent / "eval.json"))
    parser.add_argument("--top-k", type=int, default=3, help="how many results to consider")
    args = parser.parse_args()

    eval_path = Path(args.eval_file)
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

    top1_hits = 0
    top3_hits = 0
    rows = []

    for item in queries:
        expected_start = float(item["expected_start"])
        expected_end = float(item["expected_end"])
        item_video_id = item.get("video_id", default_video_id)
        results = search(item["query"], top_k=args.top_k, video_id=item_video_id)

        # Rank of the first result that overlaps the expected range, else None.
        correct_rank = next(
            (
                r.rank
                for r in results
                if overlaps(r.start, r.end, expected_start, expected_end)
            ),
            None,
        )

        if correct_rank == 1:
            top1_hits += 1
        if correct_rank is not None and correct_rank <= 3:
            top3_hits += 1

        rows.append(
            {
                "id": item["id"],
                "query": item["query"],
                "type": item.get("type", "?"),
                "video": item_video_id or "(all)",
                "expected": f"{format_timestamp(expected_start)}-{format_timestamp(expected_end)}",
                "got": f"{format_timestamp(results[0].start)}-{format_timestamp(results[0].end)}"
                if results
                else "-",
                "rank": correct_rank,
            }
        )

    total = len(queries)
    print(
        f"{'id':<3} {'type':<11} {'video':<10} {'expected':<12} "
        f"{'top-1 returned':<15} {'rank':<5} query"
    )
    print("-" * 100)
    for row in rows:
        rank = str(row["rank"]) if row["rank"] else "MISS"
        print(
            f"{row['id']:<3} {row['type']:<11} {row['video']:<10} {row['expected']:<12} "
            f"{row['got']:<15} {rank:<5} {row['query']}"
        )

    print("-" * 100)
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
