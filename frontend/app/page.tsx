"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import FilePicker from "@/components/FilePicker";
import ResultList from "@/components/ResultList";
import SearchBar from "@/components/SearchBar";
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
import { isAudioFilename } from "@/lib/media";
import { displayTitle } from "@/lib/titles";

type Status = "idle" | "indexing" | "ready" | "error";

// Shown as chips under the search field. Phrased as questions rather than
// keywords, because that is the thing this tool does that Ctrl+F does not.
const EXAMPLE_QUERIES = [
  "how does the laser measure distance",
  "why study an asteroid instead of meteorites",
  "why bring the sample back to Earth",
];

export default function Home() {
  // HTMLMediaElement rather than HTMLVideoElement: a call recording is played by
  // an <audio> element and an interview by a <video> one, and this ref points at
  // whichever is currently mounted.
  const videoRef = useRef<HTMLMediaElement>(null);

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

  // Where to jump to once the right element is mounted and knows its duration.
  //
  // The seek cannot be attached to whatever element is on screen when a result is
  // clicked: choosing a result from a different file swaps the src, and choosing
  // one from a call when a video is loaded REPLACES the element (<video> becomes
  // <audio>), so any listener on the old one dies with it. Recording the seek as
  // pending state lets an effect run it against the element that actually ends up
  // mounted, after React has reassigned the ref.
  const [pendingSeek, setPendingSeek] = useState<number | null>(null);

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
      // video_id is the filename without its extension, which is what the title
      // map is keyed by. Derived here so status messages can name the video the
      // way the rest of the UI does, instead of printing a filename.
      const title = displayTitle(file.name.replace(/\.[^.]+$/, ""), file.name);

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
      const known = videos.some(
        (v) => v.filename === file.name && v.size_bytes === file.size,
      );
      if (known) {
        setStatus("ready");
        setMessage(
          `${title} is already indexed. Loaded for playback — nothing was uploaded.`,
        );
        return;
      }

      setStatus("indexing");
      setMessage(
        `Transcribing ${title} on your machine. This takes a few minutes.`,
      );

      try {
        const info = await uploadVideo(file);
        setStatus("ready");
        setMessage(
          `Indexed ${title} — ${Math.round(info.duration_seconds)}s of video, ` +
            `transcribed in ${Math.round(info.transcribed_in_seconds)}s.`,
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

  /** Load the result's file if it is not already playing, then jump to the moment. */
  const handleSelect = useCallback(
    (result: SearchResult) => {
      const url = objectUrls.get(result.filename);
      if (!url) {
        // Indexed but not playable in this session: the index lives on the server
        // and survives reloads, object URLs do not. Say which file is needed.
        setActiveRank(result.rank);
        setPlaybackNote(
          `Choose ${displayTitle(result.video_id, result.filename)} to play this result.`,
        );
        return;
      }

      setActiveRank(result.rank);
      setPlaybackNote(null);
      if (activeFilename !== result.filename) setActiveFilename(result.filename);
      setPendingSeek(result.start);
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
  const activeVideo = videos.find((v) => v.filename === activeFilename);
  const activeTitle = activeFilename
    ? displayTitle(activeVideo?.video_id ?? activeFilename, activeFilename)
    : null;

  // Carry out whatever seek is pending, against the element now on screen.
  //
  // Setting currentTime before the browser has read the file's metadata silently
  // does nothing, which is why readyState is checked and loadedmetadata waited
  // for. Re-running whenever activeSrc changes is what makes a cross-file jump
  // work: by then the new element exists and is loading the new source.
  useEffect(() => {
    if (pendingSeek === null) return;
    const media = videoRef.current;
    if (!media) return;

    const seek = () => {
      media.currentTime = pendingSeek;
      setPendingSeek(null);
      void media.play().catch(() => {
        // Autoplay can be blocked; the seek still happened, so this is fine.
      });
    };

    if (media.readyState >= 1) {
      seek();
      return;
    }
    media.addEventListener("loadedmetadata", seek, { once: true });
    return () => media.removeEventListener("loadedmetadata", seek);
    // activeSrc is a dependency because a new src means a new element to seek.
  }, [pendingSeek, activeSrc]);

  const notices = [searchError, clipError, playbackNote, message].filter(Boolean);
  // Before the first search there is nothing to put beside the player, so the
  // two-column grid would just leave a large hole on the left.
  const hasResults = results.length > 0;

  return (
    <main className="mx-auto w-full max-w-6xl px-5 pb-16 pt-10 sm:pt-14">
      <header className="mx-auto max-w-2xl text-center">
        <h1 className="text-4xl font-bold tracking-tight text-mist-50">
          Footage Finder
        </h1>
        <p className="mt-1.5 text-sm text-mist-400">
          Search across your footage by meaning, then jump straight to the moment.
        </p>
      </header>

      <section className="mx-auto mt-7 max-w-2xl">
        <SearchBar
          disabled={status === "indexing"}
          searching={searching}
          examples={EXAMPLE_QUERIES}
          onSearch={handleSearch}
        />
      </section>

      <section className="mx-auto mt-5 max-w-2xl space-y-2">
        <VideoList videos={videos} loadedFilenames={loadedFilenames}>
          <FilePicker
            label="Add video"
            variant="quiet"
            disabled={status === "indexing"}
            onFileSelected={handleFileSelected}
          />
        </VideoList>

        {/* One quiet strip for everything the app has to say, rather than a
            different coloured box per state. */}
        {notices.map((notice) => (
          <p
            key={notice}
            className={`px-1 text-xs leading-relaxed ${
              status === "error" && notice === message
                ? "text-red-400"
                : searchError === notice || clipError === notice
                  ? "text-red-400"
                  : "text-mist-400"
            }`}
          >
            {notice}
          </p>
        ))}
      </section>

      <div
        className={
          hasResults
            ? "mt-8 grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]"
            : "mx-auto mt-8 max-w-2xl"
        }
      >
        <section className="flex min-w-0 flex-col gap-3">
          {searchedFor && !searching && results.length === 0 && !searchError && (
            <p className="text-sm text-mist-400">
              No matches for “{searchedFor}”.
            </p>
          )}

          {results.length > 0 && (
            <>
              <div className="flex items-center justify-between gap-3 px-1">
                <p className="text-xs text-mist-600">
                  {results.length} moments — click one to jump
                </p>
                {/* A GET endpoint, so a plain download link is enough: no fetch,
                    no blob, and the filename comes from the server. */}
                {searchedFor && (
                  <a
                    href={momentsExportUrl(searchedFor, "csv", 20)}
                    download
                    data-testid="export-csv"
                    className="shrink-0 rounded-full border border-edge px-3 py-1 text-xs text-mist-400 transition hover:border-accent-400 hover:text-mist-50"
                  >
                    Export CSV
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

        {/* Second in the DOM, so mobile reads search -> results -> player, and
            sticky on desktop so the video stays put while results scroll. */}
        <section
          className={`min-w-0 ${hasResults ? "lg:sticky lg:top-6 lg:self-start" : ""}`}
        >
          <VideoPlayer
            src={activeSrc}
            title={activeTitle}
            videoRef={videoRef}
            isAudio={isAudioFilename(activeFilename)}
            picker={
              <FilePicker
                label="Choose a video"
                disabled={status === "indexing"}
                onFileSelected={handleFileSelected}
              />
            }
          />
        </section>
      </div>
    </main>
  );
}
