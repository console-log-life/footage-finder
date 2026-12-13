"use client";

import { useState } from "react";

type Props = {
  disabled: boolean;
  searching: boolean;
  /** Shown as chips under the field: one click runs that search. */
  examples: string[];
  onSearch: (query: string) => void;
};

export default function SearchBar({ disabled, searching, examples, onSearch }: Props) {
  const [value, setValue] = useState("");

  const run = (query: string) => {
    const trimmed = query.trim();
    if (!trimmed || disabled) return;
    setValue(trimmed);
    onSearch(trimmed);
  };

  return (
    <div className="w-full">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          run(value);
        }}
        className="group relative flex items-center"
      >
        <SearchIcon className="pointer-events-none absolute left-5 size-5 text-mist-600 transition group-focus-within:text-accent-400" />
        <input
          type="search"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          disabled={disabled}
          placeholder="Describe the moment you're looking for…"
          aria-label="Describe the moment you're looking for"
          className="h-14 w-full rounded-full border border-edge bg-ink-900 pl-13 pr-32 text-base text-mist-50 outline-none transition placeholder:text-mist-600 focus:border-accent-500 disabled:text-mist-600 sm:h-16 sm:text-lg"
        />
        <button
          type="submit"
          disabled={disabled || searching || !value.trim()}
          className="absolute right-2 rounded-full bg-accent-500 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-accent-400 disabled:cursor-not-allowed disabled:bg-edge-strong disabled:text-mist-600 sm:py-3"
        >
          {searching ? "Searching…" : "Search"}
        </button>
      </form>

      {examples.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
          <span className="text-xs text-mist-600">Try</span>
          {examples.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => run(example)}
              disabled={disabled}
              className="rounded-full border border-edge bg-ink-900 px-3 py-1.5 text-xs text-mist-400 transition hover:border-accent-400 hover:text-mist-50 disabled:cursor-not-allowed disabled:text-mist-600"
            >
              {example}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function SearchIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      className={className}
      aria-hidden="true"
    >
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}
