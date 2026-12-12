"use client";

import type { RefObject } from "react";

type Props = {
  src: string | null;
  videoRef: RefObject<HTMLVideoElement | null>;
};

/**
 * Plain HTML5 video. The sample footage is portrait (720x1280), so the element is
 * height-constrained with an automatic width: that keeps the real aspect ratio and
 * letterboxes inside the dark frame instead of stretching to fill it.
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
          className="h-full w-auto max-w-full rounded-lg object-contain"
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
