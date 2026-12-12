"use client";

import { formatTime, type SearchResult } from "@/lib/api";

type Props = {
  results: SearchResult[];
  activeRank: number | null;
  /** Filenames with a live object URL, i.e. the ones that can actually be played. */
  loadedFilenames: Set<string>;
  onSelect: (result: SearchResult) => void;
};

export default function ResultList({
  results,
  activeRank,
  loadedFilenames,
  onSelect,
}: Props) {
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
            <p className="mt-0.5 truncate text-xs text-zinc-400">{result.filename}</p>
            <p className="mt-1 line-clamp-3 text-sm leading-snug text-zinc-600">
              {result.text}
            </p>
            {/* A result can be perfectly valid and still unplayable: the backend
                indexed it, but this browser session has no object URL for that
                file. Say so on the card rather than failing on click. */}
            {!loadedFilenames.has(result.filename) && (
              <p className="mt-1.5 text-xs text-amber-700">
                Choose {result.filename} to play this result
              </p>
            )}
          </button>
        </li>
      ))}
    </ul>
  );
}
