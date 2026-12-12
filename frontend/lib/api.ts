// Typed wrappers around the FastAPI backend. Everything the UI knows about the
// server lives in this file.

export type SearchResult = {
  rank: number;
  start: number;
  end: number;
  text: string;
  score: number;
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

export async function searchVideo(query: string, topK = 5): Promise<SearchResponse> {
  const response = await fetch(`${API_URL}/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, top_k: topK }),
  });
  if (!response.ok) throw new Error(await readError(response));
  return (await response.json()) as SearchResponse;
}

/** 95.4 -> "1:35" */
export function formatTime(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  return `${minutes}:${String(whole % 60).padStart(2, "0")}`;
}
