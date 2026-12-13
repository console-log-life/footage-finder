"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import AuditTable from "@/components/AuditTable";
import FilePicker from "@/components/FilePicker";
import ResultList from "@/components/ResultList";
import SearchBar from "@/components/SearchBar";
import SegmentedControl from "@/components/SegmentedControl";
import VideoList from "@/components/VideoList";
import VideoPlayer from "@/components/VideoPlayer";
import {
  downloadClip,
  listVideos,
  momentsExportUrl,
  runAudit,
  searchVideo,
  uploadVideo,
  type AuditMoment,
  type AuditResponse,
  type SearchResult,
  type VideoInfo,
} from "@/lib/api";
import { isAudioFilename } from "@/lib/media";
import { displayTitle } from "@/lib/titles";

type Status = "idle" | "indexing" | "ready" | "error";
type View = "search" | "audit";
// "all" is not a kind the backend knows; it means "send no kind at all".
type KindFilter = "all" | "video" | "call";

/** Anything the player can be asked to jump to, from a result or an audit cell. */
type PlayableMoment = {
  video_id: string;
  filename: string;
  start: number;
};

/**
 * One line in the strip under the library.
 *
 * The playback note carries which recording it is about, not just its text. The
 * text names the recording by its friendly title, and that title is decided in
 * lib/titles.ts, so anything checking the note - a test, or a later feature -
 * would otherwise have to duplicate that mapping to know what it refers to.
 */
type Notice = {
  text: string;
  tone: "quiet" | "error";
  testId?: string;
  videoId?: string;
};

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

  const [view, setView] = useState<View>("search");
  const [kindFilter, setKindFilter] = useState<KindFilter>("all");

  const [audit, setAudit] = useState<AuditResponse | null>(null);
  const [auditing, setAuditing] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);
  // "<itemId>:<videoId>" of the audit cell currently playing.
  const [activeCell, setActiveCell] = useState<string | null>(null);

  const [videos, setVideos] = useState<VideoInfo[]>([]);
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState<string | null>(null);

  const [results, setResults] = useState<SearchResult[]>([]);
  const [activeRank, setActiveRank] = useState<number | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchedFor, setSearchedFor] = useState<string | null>(null);
  const [playbackNote, setPlaybackNote] = useState<
    { text: string; videoId: string } | null
  >(null);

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

  const handleSearch = useCallback(
    async (query: string) => {
      setSearching(true);
      setSearchError(null);
      setClipError(null);
      setActiveRank(null);
      setPlaybackNote(null);
      try {
        // No video_id: search the whole library. kindFilter "all" sends no kind,
        // so footage and calls compete on equal terms, which is the default.
        const response = await searchVideo(
          query,
          5,
          undefined,
          kindFilter === "all" ? undefined : kindFilter,
        );
        setResults(response.results);
        setSearchedFor(query);
      } catch (error) {
        setResults([]);
        setSearchError(error instanceof Error ? error.message : "Search failed.");
      } finally {
        setSearching(false);
      }
    },
    [kindFilter],
  );

  /**
   * Load the moment's file if it is not already playing, then jump to it.
   *
   * Shared by the result list and the audit table: a cell in the audit grid and
   * a card in the result list are the same action on the same player, and having
   * one function for both is what stops them behaving differently.
   */
  const playMoment = useCallback(
    (moment: PlayableMoment) => {
      const url = objectUrls.get(moment.filename);
      if (!url) {
        // Indexed but not playable in this session: the index lives on the server
        // and survives reloads, object URLs do not. Say which file is needed.
        setPlaybackNote({
          text: `Choose ${displayTitle(
            moment.video_id,
            moment.filename,
          )} to play this moment.`,
          videoId: moment.video_id,
        });
        return;
      }

      setPlaybackNote(null);
      if (activeFilename !== moment.filename) setActiveFilename(moment.filename);
      setPendingSeek(moment.start);
    },
    [objectUrls, activeFilename],
  );

  const handleSelect = useCallback(
    (result: SearchResult) => {
      setActiveRank(result.rank);
      setActiveCell(null);
      playMoment(result);
    },
    [playMoment],
  );

  const handleAuditSelect = useCallback(
    (itemId: string, moment: AuditMoment) => {
      setActiveCell(`${itemId}:${moment.video_id}`);
      setActiveRank(null);
      playMoment(moment);
    },
    [playMoment],
  );

  /** Run the checklist over every call the server has. */
  const loadAudit = useCallback(async () => {
    setAuditing(true);
    setAuditError(null);
    try {
      setAudit(await runAudit());
    } catch (error) {
      setAudit(null);
      setAuditError(error instanceof Error ? error.message : "Audit failed.");
    } finally {
      setAuditing(false);
    }
  }, []);

  /**
   * Switch view, fetching the audit the first time it is opened.
   *
   * Done here rather than in an effect on `view`. The audit costs a vector
   * search per checklist item per call, so it should not run on page load, and
   * an effect that kicks it off would be setting state synchronously during
   * render-commit for something that is really just a response to a click.
   */
  const handleViewChange = useCallback(
    (next: View) => {
      setView(next);
      if (next === "audit" && !audit && !auditing) void loadAudit();
    },
    [audit, auditing, loadAudit],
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

  // Assembled rather than filtered from a flat list of strings, so each line
  // keeps its colour and its identity instead of being matched back by text.
  const notices: Notice[] = [];
  if (searchError) notices.push({ text: searchError, tone: "error" });
  if (clipError) notices.push({ text: clipError, tone: "error" });
  if (auditError) notices.push({ text: auditError, tone: "error" });
  if (playbackNote) {
    notices.push({
      text: playbackNote.text,
      tone: "quiet",
      testId: "playback-note",
      videoId: playbackNote.videoId,
    });
  }
  if (message) {
    notices.push({ text: message, tone: status === "error" ? "error" : "quiet" });
  }
  // Before the first search there is nothing to put beside the player, so the
  // two-column grid would just leave a large hole on the left.
  const hasResults = results.length > 0;

  // Built once and used by both views, so the two cannot drift apart and there
  // is only ever one media element for videoRef to point at.
  const playerPanel = (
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
  );

  return (
    <main className="mx-auto w-full max-w-6xl px-5 pb-16 pt-10 sm:pt-14">
      <header className="mx-auto max-w-2xl text-center">
        <h1 className="text-4xl font-bold tracking-tight text-mist-50">
          Footage Finder
        </h1>
        <p className="mt-1.5 text-sm text-mist-400">
          Search across your footage by meaning, then jump straight to the moment.
        </p>
        <div className="mt-5 flex justify-center">
          <SegmentedControl
            label="View"
            value={view}
            onChange={handleViewChange}
            options={[
              { value: "search", label: "Search" },
              {
                value: "audit",
                label: "Call audit",
                hint: "Run a checklist over the synthetic call recordings",
              },
            ]}
          />
        </div>
      </header>

      {view === "search" && (
        <section className="mx-auto mt-7 max-w-2xl space-y-3">
          <SearchBar
            disabled={status === "indexing"}
            searching={searching}
            examples={EXAMPLE_QUERIES}
            onSearch={handleSearch}
          />
          {/* Defaults to "all": footage and calls compete on equal terms unless
              you say otherwise. Worth having because the two kinds genuinely
              overlap - the PayLite walkthrough and the card-dispute call are
              both about being charged twice. */}
          <div className="flex items-center justify-center gap-2">
            <span className="text-xs text-mist-600">Search in</span>
            <SegmentedControl
              label="Limit search to"
              size="sm"
              value={kindFilter}
              onChange={setKindFilter}
              options={[
                { value: "all", label: "Everything" },
                { value: "video", label: "Footage" },
                { value: "call", label: "Calls" },
              ]}
            />
          </div>
        </section>
      )}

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
            key={notice.text}
            data-testid={notice.testId}
            data-video-id={notice.videoId}
            className={`px-1 text-xs leading-relaxed ${
              notice.tone === "error" ? "text-red-400" : "text-mist-400"
            }`}
          >
            {notice.text}
          </p>
        ))}
      </section>

      {view === "search" ? (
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
                    href={momentsExportUrl(
                      searchedFor,
                      "csv",
                      20,
                      kindFilter === "all" ? undefined : kindFilter,
                    )}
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
          {playerPanel}
        </section>
      </div>
      ) : (
        <div className="mt-8 space-y-4">
          <div className="rounded-2xl border border-edge bg-ink-900/60 p-4 sm:p-5">
            <h2 className="text-sm font-medium text-mist-50">
              {audit?.title ?? "Call audit"}
            </h2>
            <p className="mt-2 text-xs leading-relaxed text-mist-400">
              This finds <strong className="font-medium text-mist-200">evidence
              for a human reviewer</strong> — the moment in each call that comes
              closest to each checklist line. It is not a pass/fail compliance
              verdict, and no cell here should be read as one. A low score means
              the search found nothing close, which is weaker than it sounds: the
              thing may have been said in words the model does not place nearby,
              or in a stretch the transcript got wrong. Click a cell and listen.
            </p>
            <p className="mt-2 text-xs leading-relaxed text-mist-600">
              The calls are synthetic. They were written as scripts for a bank
              that does not exist and read aloud by Windows&rsquo; built-in
              text-to-speech voices, so this is a functional demo and not an
              accuracy benchmark: the same person wrote the scripts and the
              checklist, and TTS audio is far cleaner than a real phone line —
              no codec artefacts, no crosstalk, no background noise.
            </p>
            {audit && (
              <p className="mt-2 font-mono text-[11px] text-mist-600">
                {audit.items.length} checklist items × {audit.videos.length}{" "}
                calls · each query is the checklist line itself
              </p>
            )}
          </div>

          {auditing && (
            <p className="px-1 text-sm text-mist-400">Running the checklist…</p>
          )}

          {audit && !auditing && (
            <AuditTable
              audit={audit}
              activeCell={activeCell}
              loadedFilenames={loadedFilenames}
              onSelect={handleAuditSelect}
            />
          )}

          <section className="mx-auto max-w-2xl">{playerPanel}</section>
        </div>
      )}
    </main>
  );
}
