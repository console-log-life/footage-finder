"use client";

import { useState } from "react";

import { formatTime, type VideoInfo } from "@/lib/api";
import { displayTitle } from "@/lib/titles";

type Props = {
  videos: VideoInfo[];
  /** Filenames the user has picked in THIS browser session, so we hold an object URL. */
  loadedFilenames: Set<string>;
  /** Rendered in the header row, next to the collapse control. */
  children?: React.ReactNode;
};

/**
 * The indexed library, collapsed by default.
 *
 * "Indexed" and "playable" are two different things here, and the dot shows which
 * is which. The backend indexes a video permanently, but the browser can only play
 * a file the user picked in this session: object URLs die with the page. So a video
 * can be searchable while being unplayable until its file is chosen again - worth
 * surfacing, but quietly, which is why it is a dot and a tooltip rather than a
 * warning in the middle of the page.
 */
export default function VideoList({ videos, loadedFilenames, children }: Props) {
  const [open, setOpen] = useState(false);

  if (videos.length === 0) return null;

  return (
    <div className="overflow-hidden rounded-2xl border border-edge bg-ink-900">
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <button
          type="button"
          onClick={() => setOpen((previous) => !previous)}
          aria-expanded={open}
          className="flex items-center gap-2 text-sm text-mist-400 transition hover:text-mist-50"
        >
          <Chevron open={open} />
          <span>
            Library <span className="text-mist-600">({videos.length})</span>
          </span>
        </button>
        {children}
      </div>

      {open && (
        <ul className="border-t border-edge">
          {videos.map((video) => {
            const playable = loadedFilenames.has(video.filename);
            return (
              <li
                key={video.video_id}
                className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm"
              >
                <span className="flex min-w-0 items-center gap-2.5">
                  <span
                    title={
                      playable
                        ? "Loaded in this tab"
                        : "Choose this file to play it"
                    }
                    className={`size-1.5 shrink-0 rounded-full ${
                      playable ? "bg-accent-400" : "bg-edge-strong"
                    }`}
                  />
                  <span className="truncate text-mist-200">
                    {displayTitle(video.video_id, video.filename)}
                  </span>
                </span>
                <span className="shrink-0 font-mono text-xs text-mist-600">
                  {formatTime(video.duration_seconds)}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`size-3.5 transition-transform ${open ? "rotate-90" : ""}`}
    >
      <path d="m9 6 6 6-6 6" />
    </svg>
  );
}
