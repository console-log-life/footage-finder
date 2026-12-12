"use client";

import { formatTime, type VideoInfo } from "@/lib/api";

type Props = {
  videos: VideoInfo[];
  /** Filenames the user has picked in THIS browser session, so we hold an object URL. */
  loadedFilenames: Set<string>;
};

/**
 * The indexed library.
 *
 * "Indexed" and "playable" are two different things here, and the list shows both.
 * The backend indexes a video permanently, but the browser can only play a file
 * the user picked in this session: object URLs die with the page. So a video can
 * be searchable while being unplayable until its file is chosen again.
 */
export default function VideoList({ videos, loadedFilenames }: Props) {
  if (videos.length === 0) return null;

  return (
    <div className="rounded-xl border border-zinc-200 bg-white p-3">
      <p className="mb-2 text-xs uppercase tracking-wide text-zinc-400">
        {videos.length} video{videos.length === 1 ? "" : "s"} indexed
      </p>
      <ul className="space-y-1">
        {videos.map((video) => {
          const playable = loadedFilenames.has(video.filename);
          return (
            <li
              key={video.video_id}
              className="flex items-baseline justify-between gap-3 text-sm"
            >
              <span className="min-w-0 truncate text-zinc-800">{video.filename}</span>
              <span className="flex shrink-0 items-baseline gap-3 text-xs text-zinc-400">
                <span>{formatTime(video.duration_seconds)}</span>
                <span>{video.chunk_count} chunks</span>
                <span className={playable ? "text-emerald-600" : "text-amber-600"}>
                  {playable ? "loaded" : "not loaded"}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
