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
};

export type VideoInfo = {
  video_id: string;
  filename: string;
  duration_seconds: number;
  chunk_count: number;
  size_bytes: number;
  /** Server still knows where the original file is, so clips can be cut from it. */
  has_source: boolean;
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
): Promise<SearchResponse> {
  const response = await fetch(`${API_URL}/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // video_id is omitted entirely when not set, which the backend reads as
    // "search the whole library".
    body: JSON.stringify({ query, top_k: topK, ...(videoId ? { video_id: videoId } : {}) }),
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

/** 95.4 -> "1:35" */
export function formatTime(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  return `${minutes}:${String(whole % 60).padStart(2, "0")}`;
}
