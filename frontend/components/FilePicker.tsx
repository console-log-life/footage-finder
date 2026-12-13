"use client";

import { useRef } from "react";

type Props = {
  label: string;
  disabled?: boolean;
  variant?: "primary" | "quiet";
  onFileSelected: (file: File) => void;
};

/**
 * The only way a file enters the app.
 *
 * A bare <input type="file"> cannot be styled, so the real input is hidden and a
 * button clicks it. The button is a real <button>, not a <label>, so it keeps
 * keyboard focus and the disabled state while indexing runs.
 */
export default function FilePicker({
  label,
  disabled = false,
  variant = "primary",
  onFileSelected,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);

  const styles =
    variant === "primary"
      ? "bg-accent-500 text-white hover:bg-accent-400 disabled:bg-edge-strong disabled:text-mist-600"
      : "border border-edge-strong text-mist-200 hover:border-accent-400 hover:text-mist-50 disabled:text-mist-600";

  return (
    <>
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={disabled}
        className={`rounded-full px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed ${styles}`}
      >
        {label}
      </button>
      <input
        ref={inputRef}
        type="file"
        accept="video/mp4,video/quicktime,video/x-matroska,video/webm"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) onFileSelected(file);
          // Cleared so picking the same file twice still fires onChange.
          event.target.value = "";
        }}
      />
    </>
  );
}
