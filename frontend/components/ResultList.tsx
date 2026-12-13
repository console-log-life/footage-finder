"use client";

import { formatTime, type SearchResult } from "@/lib/api";
import { displayTitle } from "@/lib/titles";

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
      {results.map((result) => {
        const active = activeRank === result.rank;
        const title = displayTitle(result.video_id, result.filename);
        const cutting = clippingRank === result.rank;

        return (
          <li key={result.rank}>
            {/* A div, not a button, wrapping both controls: a button inside a
                button is invalid HTML and the inner click would bubble out. */}
            <div
              className={`rounded-2xl border transition ${
                active
                  ? "border-accent-500 bg-ink-800"
                  : "border-edge bg-ink-900 hover:border-edge-strong hover:bg-ink-800"
              }`}
            >
              {/* data-testid: each card holds two buttons, so the browser test
                  needs to name the one it means rather than count buttons. */}
              <button
                type="button"
                data-testid="result"
                onClick={() => onSelect(result)}
                className="w-full px-4 pt-3.5 pb-3 text-left"
              >
                <div className="flex items-center gap-3">
                  <span
                    className={`rounded-full px-2.5 py-1 font-mono text-xs tabular-nums transition ${
                      active
                        ? "bg-accent-500 text-white"
                        : "bg-ink-800 text-mist-200 group-hover:text-mist-50"
                    }`}
                  >
                    {formatTime(result.start)} – {formatTime(result.end)}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-xs text-mist-400">
                    {title}
                  </span>
                  {/* The absolute number means little to a viewer; the ordering
                      and rough strength do. Kept in the tooltip for anyone who
                      does want it. */}
                  <span
                    title={`match ${result.score.toFixed(2)}`}
                    aria-label={`match ${result.score.toFixed(2)}`}
                    className="h-1 w-10 shrink-0 overflow-hidden rounded-full bg-ink-800"
                  >
                    <span
                      className="block h-full rounded-full bg-accent-400"
                      style={{
                        width: `${Math.round(Math.min(1, Math.max(0, result.score)) * 100)}%`,
                      }}
                    />
                  </span>
                </div>

                <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-mist-200">
                  {result.text}
                </p>

                {/* A result can be perfectly valid and still unplayable: the
                    backend indexed it, but this browser session has no object URL
                    for that file. Say so on the card rather than failing on click. */}
                {!loadedFilenames.has(result.filename) && (
                  <p
                    data-testid="needs-file"
                    className="mt-2 text-xs text-mist-600"
                  >
                    Choose {title} to play this result
                  </p>
                )}
              </button>

              {/* Only offered for videos the server can still read. For the rest
                  the endpoint would answer 409, which a user cannot fix here. */}
              {clippableVideoIds.has(result.video_id) && (
                <div className="flex justify-end border-t border-edge px-3 py-1.5">
                  <button
                    type="button"
                    data-testid="download-clip"
                    onClick={() => onDownloadClip(result)}
                    disabled={clippingRank !== null}
                    title="Download this moment as an MP4"
                    className="flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs text-mist-400 transition hover:bg-ink-800 hover:text-mist-50 disabled:cursor-not-allowed disabled:text-mist-600 disabled:hover:bg-transparent"
                  >
                    {cutting ? (
                      <>
                        <Spinner className="size-3.5" />
                        Cutting clip…
                      </>
                    ) : (
                      <>
                        <DownloadIcon className="size-3.5" />
                        {/* Label kept at every size: an icon alone has only a
                            tooltip to explain it, and touch devices have no
                            hover to show one. */}
                        <span>Download clip</span>
                      </>
                    )}
                  </button>
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function DownloadIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <path d="M12 4v11m0 0 4-4m-4 4-4-4" />
      <path d="M4 18h16" />
    </svg>
  );
}

function Spinner({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={`animate-spin ${className}`}>
      <circle
        cx="12"
        cy="12"
        r="9"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
        opacity="0.25"
      />
      <path
        d="M21 12a9 9 0 0 0-9-9"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  );
}
