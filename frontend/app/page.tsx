"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import ResultList from "@/components/ResultList";
import SearchBar from "@/components/SearchBar";
import UploadBox from "@/components/UploadBox";
import VideoPlayer from "@/components/VideoPlayer";
import { searchVideo, uploadVideo, type SearchResult } from "@/lib/api";

type Status = "idle" | "indexing" | "ready" | "error";

export default function Home() {
  const videoRef = useRef<HTMLVideoElement>(null);

  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [fileName, setFileName] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState<string | null>(null);

  const [results, setResults] = useState<SearchResult[]>([]);
  const [activeRank, setActiveRank] = useState<number | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchedFor, setSearchedFor] = useState<string | null>(null);

  // Object URLs stay alive until revoked, so release the previous one on change
  // and on unmount to avoid leaking the whole video in memory.
  useEffect(() => {
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [objectUrl]);

  const handleFileSelected = useCallback(async (file: File) => {
    // Show the video immediately. The browser plays the local file directly, so
    // playback never waits on the backend.
    setObjectUrl((previous) => {
      if (previous) URL.revokeObjectURL(previous);
      return URL.createObjectURL(file);
    });
    setFileName(file.name);
    setResults([]);
    setActiveRank(null);
    setSearchError(null);
    setSearchedFor(null);

    setStatus("indexing");
    setMessage("Transcribing and indexing on your machine. This takes a few minutes.");

    try {
      const info = await uploadVideo(file);
      setStatus("ready");
      setMessage(
        `Indexed ${info.chunk_count} chunks from ${info.segment_count} segments ` +
          `(${Math.round(info.duration_seconds)}s of video, transcribed in ` +
          `${Math.round(info.transcribed_in_seconds)}s). Search below.`,
      );
    } catch (error) {
      setStatus("error");
      setMessage(
        error instanceof Error
          ? `Indexing failed: ${error.message}`
          : "Indexing failed for an unknown reason.",
      );
    }
  }, []);

  const handleSearch = useCallback(async (query: string) => {
    setSearching(true);
    setSearchError(null);
    setActiveRank(null);
    try {
      const response = await searchVideo(query, 5);
      setResults(response.results);
      setSearchedFor(query);
    } catch (error) {
      setResults([]);
      setSearchError(error instanceof Error ? error.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  }, []);

  /** Jump the player to a result's start time. */
  const handleSelect = useCallback((result: SearchResult) => {
    const video = videoRef.current;
    if (!video) return;
    setActiveRank(result.rank);

    const seek = () => {
      video.currentTime = result.start;
      void video.play().catch(() => {
        // Autoplay can be blocked; the seek still happened, so this is fine.
      });
    };

    // Setting currentTime before metadata has loaded silently does nothing,
    // so wait for it the first time if necessary.
    if (video.readyState >= 1) seek();
    else video.addEventListener("loadedmetadata", seek, { once: true });
  }, []);

  return (
    <main className="mx-auto max-w-5xl px-5 py-10">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">
          Footage Finder
        </h1>
        <p className="mt-1 text-sm text-zinc-500">
          Search inside a video by meaning, then jump straight to the moment.
        </p>
      </header>

      <div className="mb-6">
        <UploadBox
          fileName={fileName}
          status={status}
          message={message}
          onFileSelected={handleFileSelected}
        />
      </div>

      <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <VideoPlayer src={objectUrl} videoRef={videoRef} />

        <section className="flex min-w-0 flex-col gap-4">
          <SearchBar
            disabled={status === "indexing"}
            searching={searching}
            onSearch={handleSearch}
          />

          {searchError && <p className="text-sm text-red-600">{searchError}</p>}

          {searchedFor && !searching && results.length === 0 && !searchError && (
            <p className="text-sm text-zinc-500">
              No matches for “{searchedFor}”.
            </p>
          )}

          {results.length > 0 && (
            <>
              <p className="text-xs uppercase tracking-wide text-zinc-400">
                {results.length} results — click one to jump
              </p>
              <ResultList
                results={results}
                activeRank={activeRank}
                onSelect={handleSelect}
              />
            </>
          )}
        </section>
      </div>
    </main>
  );
}
