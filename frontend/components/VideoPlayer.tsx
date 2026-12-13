"use client";

import type { RefObject } from "react";

type Props = {
  src: string | null;
  videoRef: RefObject<HTMLVideoElement | null>;
};

/**
 * Plain HTML5 video, sized to fit the dark frame whatever shape the footage is.
 *
 * The library mixes portrait phone video with 16:9 interviews, so the element is
 * bounded on BOTH axes (max-h/max-w) and given no fixed size. A replaced element
 * under two maximum constraints keeps its intrinsic ratio, so the element's own box
 * matches the video and the letterboxing happens in the frame around it. An earlier
 * version forced `h-full w-auto`, which was right for portrait only: a landscape
 * video hit `max-w-full`, leaving a portrait-shaped element with black bars inside
 * it that no amount of object-fit could reclaim.
 */
export default function VideoPlayer({ src, videoRef }: Props) {
  return (
    <div className="flex h-[65vh] items-center justify-center rounded-xl border border-zinc-200 bg-zinc-950 p-2">
      {src ? (
        <video
          ref={videoRef}
          src={src}
          controls
          playsInline
          preload="metadata"
          className="max-h-full max-w-full rounded-lg object-contain"
        />
      ) : (
        <p className="px-6 text-center text-sm text-zinc-500">
          Choose a video to get started.
          <br />
          It plays here straight away while the transcript is built.
        </p>
      )}
    </div>
  );
}
