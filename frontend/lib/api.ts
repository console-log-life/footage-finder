// Typed wrappers around the FastAPI backend. Everything the UI knows about the
// server lives in this file.

export type SearchResult = {
  rank: number;
  start: number;
  end: number;
  text: string;
  score: number;
  // Which video this moment is in. The browser plays local files, so `filename`
  // is how the UI decides whether it can actually play this result.
  video_id: string;
  filename: string;
  /** "video" or "call". See MediaKind below. */
  kind: string;
};

export type VideoInfo = {
  video_id: string;
  filename: string;
  duration_seconds: number;
  chunk_count: number;
  size_bytes: number;
  /** Server still knows where the original file is, so clips can be cut from it. */
  has_source: boolean;
  /** "video" or "call", so the library and the audit tab can split on it. */
  kind: string;
};

export type VideoListResponse = {
  count: number;
  videos: VideoInfo[];
};

export type SearchResponse = {
  query: string;
  count: number;
  results: SearchResult[];
};

export type UploadResponse = {
  video_id: string;
  filename: string;
  duration_seconds: number;
  segment_count: number;
  chunk_count: number;
  transcribed_in_seconds: number;
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

type FastApiValidationItem = { msg?: string };

/** FastAPI reports errors as {detail: string} or, for validation, {detail: [{msg}]}. */
async function readError(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    const detail = (body as { detail?: unknown })?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return (detail as FastApiValidationItem[])
        .map((item) => item.msg ?? "invalid input")
        .join("; ");
    }
  } catch {
    // fall through to the status line
  }
  return `${response.status} ${response.statusText}`;
}

export async function uploadVideo(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);

  // No timeout on purpose: transcription is CPU-bound and can take minutes.
  const response = await fetch(`${API_URL}/upload`, { method: "POST", body: form });
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as UploadResponse;
}

export async function searchVideo(
  query: string,
  topK = 5,
  videoId?: string,
  kind?: string,
): Promise<SearchResponse> {
  const response = await fetch(`${API_URL}/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // video_id and kind are omitted entirely when not set, which the backend
    // reads as "the whole library" and "both kinds". The search page sends no
    // kind by default, so footage and calls compete on equal terms.
    body: JSON.stringify({
      query,
      top_k: topK,
      ...(videoId ? { video_id: videoId } : {}),
      ...(kind ? { kind } : {}),
    }),
  });
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as SearchResponse;
}

/** Everything currently indexed, however it got there (API upload or CLI ingest). */
export async function listVideos(): Promise<VideoListResponse> {
  const response = await fetch(`${API_URL}/videos`);
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as VideoListResponse;
}

/**
 * Ask the backend to cut one moment out of the original file, then hand the
 * resulting MP4 to the browser's downloader.
 *
 * This has to be a fetch rather than a plain link because /clip is a POST. The
 * response is read into a blob, saved through a temporary anchor, and the object
 * URL is revoked once the click has been dispatched.
 */
export async function downloadClip(
  result: SearchResult,
  paddingSeconds = 2,
): Promise<void> {
  const response = await fetch(`${API_URL}/clip`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      video_id: result.video_id,
      start: result.start,
      end: result.end,
      padding_seconds: paddingSeconds,
    }),
  });
  if (!response.ok) throw new Error(await readError(response));

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = clipFilename(response, result);
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/** Prefer the server's Content-Disposition filename; fall back to a readable one. */
function clipFilename(response: Response, result: SearchResult): string {
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  if (match) return match[1];
  return `${result.video_id}_${Math.floor(result.start)}-${Math.floor(result.end)}.mp4`;
}

/**
 * URL for the moments export. A GET, so it can be a normal download link and the
 * browser takes the filename from the server's Content-Disposition header.
 */
export function momentsExportUrl(
  query: string,
  format: "csv" | "json" = "csv",
  topK = 20,
  kind?: string,
) {
  const params = new URLSearchParams({ query, format, top_k: String(topK) });
  // The export must match what is on screen, so it carries the same filter.
  if (kind) params.set("kind", kind);
  return `${API_URL}/moments/export?${params.toString()}`;
}

/** 95.4 -> "1:35" */
export function formatTime(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  return `${minutes}:${String(whole % 60).padStart(2, "0")}`;
}

// --- Call audit ---------------------------------------------------------
//
// The audit asks one question per checklist item per call and returns the best
// moment for each pair, which is what the table renders. The queries come from
// the checklist on the server, not from here: the UI must not be the place that
// decides what "the agent disclosed the interest rate" means.

/** What a recording is. Calls and footage live in one index but are different material. */
export type MediaKind = "video" | "call";

export type AuditMoment = {
  video_id: string;
  filename: string;
  start: number;
  end: number;
  score: number;
  text: string;
};

export type AuditItem = {
  id: string;
  label: string;
  /** The text actually searched for, so the UI can show it rather than imply it. */
  query: string;
  /** video_id -> best moment, or null where the search came back empty. */
  moments: Record<string, AuditMoment | null>;
};

export type AuditVideo = {
  video_id: string;
  filename: string;
  duration_seconds: number;
  kind: MediaKind;
};

export type AuditResponse = {
  checklist: string;
  title: string;
  /** Why this is evidence and not a verdict. Comes from the checklist file. */
  disclaimer: string;
  videos: AuditVideo[];
  items: AuditItem[];
};

/**
 * Run a checklist over the calls.
 *
 * videoIds omitted means "every call in the library", which is what the audit
 * tab wants: the server decides which recordings are calls, from the kind tag
 * each one was indexed with.
 */
export async function runAudit(
  checklist = "bfsi_call_audit",
  videoIds?: string[],
): Promise<AuditResponse> {
  const response = await fetch(`${API_URL}/audit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ checklist, ...(videoIds ? { video_ids: videoIds } : {}) }),
  });
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as AuditResponse;
}
