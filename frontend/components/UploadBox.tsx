"use client";

import { useRef } from "react";

type Props = {
  fileName: string | null;
  status: "idle" | "indexing" | "ready" | "error";
  message: string | null;
  onFileSelected: (file: File) => void;
};

export default function UploadBox({ fileName, status, message, onFileSelected }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);

  return (
    <div className="rounded-xl border border-zinc-200 bg-white p-4">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={status === "indexing"}
          className="rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-zinc-700 disabled:cursor-not-allowed disabled:bg-zinc-300"
        >
          {fileName ? "Choose another video" : "Choose a video"}
        </button>

        {fileName && (
          <span className="truncate text-sm text-zinc-600" title={fileName}>
            {fileName}
          </span>
        )}

        <input
          ref={inputRef}
          type="file"
          accept="video/mp4,video/quicktime,video/x-matroska,video/webm"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onFileSelected(file);
            // Reset so picking the same file twice still fires onChange.
            event.target.value = "";
          }}
        />
      </div>

      {message && (
        <p
          className={`mt-3 text-sm ${
            status === "error"
              ? "text-red-600"
              : status === "ready"
                ? "text-emerald-700"
                : "text-zinc-600"
          }`}
        >
          {status === "indexing" && (
            <span className="mr-2 inline-block h-3 w-3 animate-spin rounded-full border-2 border-zinc-400 border-t-transparent align-middle" />
          )}
          {message}
        </p>
      )}
    </div>
  );
}
