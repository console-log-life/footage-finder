"use client";

import { useState } from "react";

type Props = {
  disabled: boolean;
  searching: boolean;
  onSearch: (query: string) => void;
};

export default function SearchBar({ disabled, searching, onSearch }: Props) {
  const [value, setValue] = useState("");

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const query = value.trim();
        if (query) onSearch(query);
      }}
      className="flex gap-2"
    >
      <input
        type="search"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        disabled={disabled}
        placeholder="Describe the moment you want, in your own words"
        className="min-w-0 flex-1 rounded-lg border border-zinc-300 px-3 py-2 text-sm outline-none placeholder:text-zinc-400 focus:border-zinc-900 disabled:bg-zinc-50 disabled:text-zinc-400"
      />
      <button
        type="submit"
        disabled={disabled || searching || !value.trim()}
        className="rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-zinc-700 disabled:cursor-not-allowed disabled:bg-zinc-300"
      >
        {searching ? "Searching..." : "Search"}
      </button>
    </form>
  );
}
