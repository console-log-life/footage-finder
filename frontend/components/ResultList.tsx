"use client";

import { formatTime, type SearchResult } from "@/lib/api";

type Props = {
  results: SearchResult[];
  activeRank: number | null;
  /** Filenames with a live object URL, i.e. the ones that can actually be played. */
  loadedFilenames: Set<string>;
  /** Videos whose original file the server still has, so a clip can be cut. */
  clippableVideoIds: Set<string>;
  /** Rank currently being cut, if any. Cutting a clip takes tens of seconds. */
  clippingRank: number | null;
  onSelect: (result: SearchResult) => void;
  onDownloadClip: (result: SearchResult) => void;
};

export default function ResultList({
  results,
  activeRank,
  loadedFilenames,
  clippableVideoIds,
  clippingRank,
  onSelect,
  onDownloadClip,
}: Props) {
  if (results.length === 0) return null;

  return (
    <ul className="space-y-2">
      {results.map((result) => (
        <li key={result.rank}>
          {/* A div, not a button, wrapping both controls: a button inside a button
              is invalid HTML and the nested click would bubble into the seek. */}
          <div
            className={`rounded-xl border transition ${
              activeRank === result.rank
                ? "border-zinc-900 bg-zinc-50"
                : "border-zinc-200 bg-white hover:border-zinc-400"
            }`}
          >
            {/* data-testid: each card now holds two buttons, so the browser
                test needs to name the one it means rather than count buttons. */}
            <button
              type="button"
              data-testid="result"
              onClick={() => onSelect(result)}
              className="w-full p-3 text-left"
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

            {/* Only offered for videos the server can still read. For the rest the
                endpoint would answer 409, which is not something a user can fix
                from here. */}
            {clippableVideoIds.has(result.video_id) && (
              <div className="border-t border-zinc-100 px-3 py-2">
                <button
                  type="button"
                  data-testid="download-clip"
                  onClick={() => onDownloadClip(result)}
                  disabled={clippingRank !== null}
                  className="text-xs font-medium text-zinc-600 underline decoration-zinc-300 underline-offset-2 hover:text-zinc-900 disabled:cursor-not-allowed disabled:text-zinc-300 disabled:no-underline"
                >
                  {clippingRank === result.rank ? "Cutting clip…" : "Download clip"}
                </button>
              </div>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
