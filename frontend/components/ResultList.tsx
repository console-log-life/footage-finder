"use client";

import { formatTime, type SearchResult } from "@/lib/api";

type Props = {
  results: SearchResult[];
  activeRank: number | null;
  onSelect: (result: SearchResult) => void;
};

export default function ResultList({ results, activeRank, onSelect }: Props) {
  if (results.length === 0) return null;

  return (
    <ul className="space-y-2">
      {results.map((result) => (
        <li key={result.rank}>
          <button
            type="button"
            onClick={() => onSelect(result)}
            className={`w-full rounded-xl border p-3 text-left transition ${
              activeRank === result.rank
                ? "border-zinc-900 bg-zinc-50"
                : "border-zinc-200 bg-white hover:border-zinc-400"
            }`}
          >
            <div className="flex items-baseline justify-between gap-3">
              <span className="font-mono text-sm font-semibold text-zinc-900">
                {formatTime(result.start)} - {formatTime(result.end)}
              </span>
              {/* Shown as a relative match strength: the absolute number is not
                  meaningful to a user, only the ordering is. */}
              <span className="shrink-0 text-xs text-zinc-400">
                match {result.score.toFixed(2)}
              </span>
            </div>
            <p className="mt-1 line-clamp-3 text-sm leading-snug text-zinc-600">
              {result.text}
            </p>
          </button>
        </li>
      ))}
    </ul>
  );
}
