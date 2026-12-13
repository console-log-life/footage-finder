"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import ResultList from "@/components/ResultList";
import SearchBar from "@/components/SearchBar";
import UploadBox from "@/components/UploadBox";
import VideoList from "@/components/VideoList";
import VideoPlayer from "@/components/VideoPlayer";
import {
  downloadClip,
  listVideos,
  momentsExportUrl,
  searchVideo,
  uploadVideo,
  type SearchResult,
  type VideoInfo,
} from "@/lib/api";

type Status = "idle" | "indexing" | "ready" | "error";

export default function Home() {
  const videoRef = useRef<HTMLVideoElement>(null);

  // filename -> object URL, for every file picked in this session.
  //
  // The index lives on the server and survives reloads; object URLs do not. So the
  // library can contain videos this browser cannot play, and the two have to be
  // tracked separately rather than assumed to match.
  const [objectUrls, setObjectUrls] = useState<Map<string, string>>(new Map());
  const [activeFilename, setActiveFilename] = useState<string | null>(null);

  const [videos, setVideos] = useState<VideoInfo[]>([]);
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState<string | null>(null);

  const [results, setResults] = useState<SearchResult[]>([]);
  const [activeRank, setActiveRank] = useState<number | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchedFor, setSearchedFor] = useState<string | null>(null);
  const [playbackNote, setPlaybackNote] = useState<string | null>(null);

  // Cutting a clip re-encodes video and takes tens of seconds, so the rank being
  // cut is tracked to disable the controls and show progress on that card.
  const [clippingRank, setClippingRank] = useState<number | null>(null);
  const [clipError, setClipError] = useState<string | null>(null);

  // Cleanup needs every URL ever created, but the unmount effect must not re-run
  // each time the map changes or it would revoke URLs that are still in use.
  // A ref mirrors the current map so an unmount-only effect can read it. The
  // mirroring happens in an effect, not during render: writing to a ref while
  // rendering is a side effect in the render path.
  const urlsRef = useRef(objectUrls);
  useEffect(() => {
    urlsRef.current = objectUrls;
  }, [objectUrls]);

  useEffect(() => {
    return () => {
      for (const url of urlsRef.current.values()) URL.revokeObjectURL(url);
    };
  }, []);

  const refreshVideos = useCallback(async () => {
    try {
      const response = await listVideos();
      setVideos(response.videos);
    } catch {
      // The library panel is informational; a failure here must not break search.
    }
  }, []);

  // Load the library once on mount. setVideos is called from the promise callback
  // rather than synchronously in the effect body, and `cancelled` stops a slow
  // response from setting state on an unmounted component.
  useEffect(() => {
    let cancelled = false;
    listVideos()
      .then((response) => {
        if (!cancelled) setVideos(response.videos);
      })
      .catch(() => {
        // Informational panel only; a failure here must not break search.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleFileSelected = useCallback(
    async (file: File) => {
      // Show it straight away: playback is local and never waits on the backend.
      setObjectUrls((previous) => {
        const next = new Map(previous);
        const stale = next.get(file.name);
        // Same name picked again: release the old URL, keep everything else.
        if (stale) URL.revokeObjectURL(stale);
        next.set(file.name, URL.createObjectURL(file));
        return next;
      });
      setActiveFilename(file.name);
      setPlaybackNote(null);

      // Already indexed? Then picking the file was only ever about getting an
      // object URL to play it with. Re-uploading would re-send the whole file
      // and re-transcribe content the server already has - several minutes and,
      // for the NASA interviews, the better part of a gigabyte each. Name plus
      // exact byte count is a good enough identity check for local files.
      const known = videos.find(
        (v) => v.filename === file.name && v.size_bytes === file.size,
      );
      if (known) {
        setStatus("ready");
        setMessage(
          `${file.name} is already indexed (${known.chunk_count} chunks). ` +
            `Loaded for playback without re-uploading.`,
        );
        return;
      }

      setStatus("indexing");
      setMessage(
        `Transcribing and indexing ${file.name} on your machine. This takes a few minutes.`,
      );

      try {
        const info = await uploadVideo(file);
        setStatus("ready");
        setMessage(
          `Indexed ${info.chunk_count} chunks from ${info.segment_count} segments ` +
            `(${Math.round(info.duration_seconds)}s of video, transcribed in ` +
            `${Math.round(info.transcribed_in_seconds)}s). Added to the library.`,
        );
        await refreshVideos();
      } catch (error) {
        setStatus("error");
        setMessage(
          error instanceof Error
            ? `Indexing failed: ${error.message}`
            : "Indexing failed for an unknown reason.",
        );
      }
    },
    [refreshVideos, videos],
  );

  const handleSearch = useCallback(async (query: string) => {
    setSearching(true);
    setSearchError(null);
    setClipError(null);
    setActiveRank(null);
    setPlaybackNote(null);
    try {
      // No video_id: search the whole library.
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

  /** Load the result's video if it is not already playing, then jump to the moment. */
  const handleSelect = useCallback(
    (result: SearchResult) => {
      const video = videoRef.current;
      if (!video) return;

      const url = objectUrls.get(result.filename);
      if (!url) {
        // Indexed but not playable in this session. Say which file is needed.
        setActiveRank(result.rank);
        setPlaybackNote(`Choose ${result.filename} to play this result.`);
        return;
      }

      setActiveRank(result.rank);
      setPlaybackNote(null);

      const seek = () => {
        video.currentTime = result.start;
        void video.play().catch(() => {
          // Autoplay can be blocked; the seek still happened, so this is fine.
        });
      };

      if (activeFilename !== result.filename) {
        // Switching files. The <video> element stays mounted and only its src
        // changes, so seek on the NEXT loadedmetadata. Seeking now would move the
        // playhead of the outgoing video and then be discarded by the load.
        setActiveFilename(result.filename);
        video.addEventListener("loadedmetadata", seek, { once: true });
        return;
      }

      // Same file: seek directly, unless metadata has not arrived yet. Setting
      // currentTime before that silently does nothing.
      if (video.readyState >= 1) seek();
      else video.addEventListener("loadedmetadata", seek, { once: true });
    },
    [objectUrls, activeFilename],
  );

  /** Cut the moment out of the original file and download it as an MP4. */
  const handleDownloadClip = useCallback(async (result: SearchResult) => {
    setClippingRank(result.rank);
    setClipError(null);
    try {
      await downloadClip(result, 2);
    } catch (error) {
      setClipError(
        error instanceof Error ? `Clip failed: ${error.message}` : "Clip failed.",
      );
    } finally {
      setClippingRank(null);
    }
  }, []);

  const loadedFilenames = new Set(objectUrls.keys());
  // Clips are cut server-side from the original file, so only videos the server
  // still has a path for can be exported.
  const clippableVideoIds = new Set(
    videos.filter((v) => v.has_source).map((v) => v.video_id),
  );
  const activeSrc = activeFilename ? objectUrls.get(activeFilename) ?? null : null;

  return (
    <main className="mx-auto max-w-5xl px-5 py-10">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">
          Footage Finder
        </h1>
        <p className="mt-1 text-sm text-zinc-500">
          Search across your videos by meaning, then jump straight to the moment.
        </p>
      </header>

      <div className="mb-6 space-y-3">
        <UploadBox
          fileName={activeFilename}
          status={status}
          message={message}
          onFileSelected={handleFileSelected}
        />
        <VideoList videos={videos} loadedFilenames={loadedFilenames} />
      </div>

      <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <VideoPlayer src={activeSrc} videoRef={videoRef} />

        <section className="flex min-w-0 flex-col gap-4">
          <SearchBar
            disabled={status === "indexing"}
            searching={searching}
            onSearch={handleSearch}
          />

          {searchError && <p className="text-sm text-red-600">{searchError}</p>}
          {clipError && <p className="text-sm text-red-600">{clipError}</p>}
          {playbackNote && <p className="text-sm text-amber-700">{playbackNote}</p>}

          {searchedFor && !searching && results.length === 0 && !searchError && (
            <p className="text-sm text-zinc-500">
              No matches for “{searchedFor}”.
            </p>
          )}

          {results.length > 0 && (
            <>
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-xs uppercase tracking-wide text-zinc-400">
                  {results.length} results — click one to jump
                </p>
                {/* A GET endpoint, so a plain download link is enough: no fetch,
                    no blob, and the filename comes from the server. */}
                {searchedFor && (
                  <a
                    href={momentsExportUrl(searchedFor, "csv", 20)}
                    download
                    data-testid="export-csv"
                    className="shrink-0 text-xs font-medium text-zinc-600 underline decoration-zinc-300 underline-offset-2 hover:text-zinc-900"
                  >
                    Export moments (CSV)
                  </a>
                )}
              </div>
              <ResultList
                results={results}
                activeRank={activeRank}
                loadedFilenames={loadedFilenames}
                clippableVideoIds={clippableVideoIds}
                clippingRank={clippingRank}
                onSelect={handleSelect}
                onDownloadClip={handleDownloadClip}
              />
            </>
          )}
        </section>
      </div>
    </main>
  );
}
