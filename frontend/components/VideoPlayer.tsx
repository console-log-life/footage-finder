"use client";

import type { RefObject } from "react";

type Props = {
  src: string | null;
  title: string | null;
  /**
   * HTMLMediaElement, not HTMLVideoElement: a call recording mounts <audio> and
   * an interview mounts <video>. Everything the page does to it (currentTime,
   * play(), readyState, loadedmetadata) is defined on the shared base class, so
   * the seek logic does not care which one it got.
   */
  videoRef: RefObject<HTMLMediaElement | null>;
  /** True when the loaded file is sound only, so there is nothing to show. */
  isAudio?: boolean;
  /** Shown inside the empty state, so the first action is where the eye already is. */
  picker: React.ReactNode;
};

/**
 * Plain HTML5 playback, sized to fit whatever shape the media is.
 *
 * The library mixes portrait phone video with 16:9 interviews, so the video
 * element is bounded on BOTH axes (max-h/max-w) and given no fixed size. A
 * replaced element under two maximum constraints keeps its intrinsic ratio, so
 * the element's own box matches the video. An earlier version forced
 * `h-full w-auto`, which was right for portrait only: a landscape video hit
 * `max-w-full`, leaving a portrait-shaped element with black bars inside it that
 * no object-fit could reclaim.
 *
 * Audio has no intrinsic shape at all, so it gets its own branch: a fixed panel
 * with the controls across it, rather than a black rectangle pretending to be
 * video.
 */
export default function VideoPlayer({
  src,
  title,
  videoRef,
  isAudio = false,
  picker,
}: Props) {
  if (!src) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 rounded-2xl border border-dashed border-edge-strong bg-ink-900/60 px-6 py-12 text-center">
        <FilmIcon className="size-7 text-mist-600" />
        <div>
          <p className="text-sm font-medium text-mist-200">Nothing loaded yet</p>
          <p className="mt-1 max-w-xs text-xs leading-relaxed text-mist-600">
            Searching works across the whole library. Pick a video or a call
            recording to watch its moments play here — it never leaves your
            machine.
          </p>
        </div>
        {picker}
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {title && (
        <p className="truncate px-1 text-sm font-medium text-mist-200" title={title}>
          {title}
        </p>
      )}

      {isAudio ? (
        <div className="flex flex-col items-center gap-4 rounded-2xl border border-edge bg-ink-900 px-5 py-7">
          <WaveIcon className="size-8 text-accent-400" />
          <p className="text-xs text-mist-600">Audio only — no picture to show</p>
          <audio
            ref={videoRef as RefObject<HTMLAudioElement | null>}
            src={src}
            controls
            preload="metadata"
            className="w-full"
          />
        </div>
      ) : (
        <div className="flex max-h-[60vh] items-center justify-center overflow-hidden rounded-2xl border border-edge bg-black p-1">
          <video
            ref={videoRef as RefObject<HTMLVideoElement | null>}
            src={src}
            controls
            playsInline
            preload="metadata"
            className="max-h-[58vh] max-w-full rounded-xl object-contain"
          />
        </div>
      )}
    </div>
  );
}

function FilmIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <rect x="2.5" y="4" width="19" height="16" rx="2.5" />
      <path d="M7 4v16M17 4v16M2.5 12h19M2.5 8h4.5M2.5 16h4.5M17 8h4.5M17 16h4.5" />
    </svg>
  );
}

function WaveIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      aria-hidden="true"
      className={className}
    >
      <path d="M2 12h2M6 8v8M10 4.5v15M14 7v10M18 9.5v5M22 12h-2" />
    </svg>
  );
}
