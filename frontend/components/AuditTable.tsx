"use client";

import { formatTime, type AuditMoment, type AuditResponse } from "@/lib/api";
import { displayTitle } from "@/lib/titles";

type Props = {
  audit: AuditResponse;
  /** "<itemId>:<videoId>" of the cell currently playing, so it can be marked. */
  activeCell: string | null;
  /** Filenames the user has picked in THIS session, so we hold an object URL. */
  loadedFilenames: Set<string>;
  /** itemId identifies the ROW, so the caller can mark the right cell active. */
  onSelect: (itemId: string, moment: AuditMoment) => void;
};

/**
 * Checklist items down the side, calls across the top, the best-matching moment
 * in each cell.
 *
 * The score is shown as a number and NOT as a tick, a cross or a traffic light.
 * That is the whole argument of this view: 0.51 on "agent warned the customer
 * not to share an OTP" means "the closest thing in this call to that sentence is
 * here", and the only way to know whether it really is that is to click it and
 * listen. A green tick would claim something the search cannot support.
 *
 * The table scrolls inside its own box rather than widening the page, because a
 * row of five calls does not fit a phone and squeezing the timestamps until they
 * wrap would make them harder to read than scrolling is.
 */
export default function AuditTable({
  audit,
  activeCell,
  loadedFilenames,
  onSelect,
}: Props) {
  return (
    <div className="overflow-hidden rounded-2xl border border-edge bg-ink-900">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[46rem] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-edge">
              <th
                scope="col"
                className="sticky left-0 z-10 bg-ink-900 px-4 py-3 text-xs font-medium uppercase tracking-wide text-mist-600"
              >
                Checklist item
              </th>
              {audit.videos.map((video) => {
                const playable = loadedFilenames.has(video.filename);
                return (
                  <th
                    key={video.video_id}
                    scope="col"
                    className="px-3 py-3 align-bottom text-xs font-medium text-mist-400"
                  >
                    <span className="flex items-center gap-1.5">
                      <span
                        title={
                          playable ? "Loaded in this tab" : "Choose this file to play it"
                        }
                        className={`size-1.5 shrink-0 rounded-full ${
                          playable ? "bg-accent-400" : "bg-edge-strong"
                        }`}
                      />
                      {displayTitle(video.video_id, video.filename)}
                    </span>
                    <span className="mt-0.5 block pl-3 font-mono text-[11px] text-mist-600">
                      {formatTime(video.duration_seconds)}
                    </span>
                  </th>
                );
              })}
            </tr>
          </thead>

          <tbody>
            {audit.items.map((item) => (
              <tr key={item.id} className="border-b border-edge/60 last:border-0">
                <th
                  scope="row"
                  className="sticky left-0 z-10 bg-ink-900 px-4 py-3 text-left align-top font-normal text-mist-200"
                >
                  {item.label}
                  {/* Shown because the query is what was actually asked. If it
                      ever stops matching the label, that is visible here. */}
                  {item.query !== item.label && (
                    <span className="mt-0.5 block text-[11px] text-mist-600">
                      searched: “{item.query}”
                    </span>
                  )}
                </th>

                {audit.videos.map((video) => {
                  const moment = item.moments[video.video_id];
                  const key = `${item.id}:${video.video_id}`;
                  if (!moment) {
                    return (
                      <td key={key} className="px-3 py-3 align-top text-mist-600">
                        —
                      </td>
                    );
                  }
                  return (
                    <td key={key} className="px-2 py-2 align-top">
                      <button
                        type="button"
                        data-testid="audit-cell"
                        onClick={() => onSelect(item.id, moment)}
                        title={moment.text}
                        aria-label={`${item.label} in ${displayTitle(
                          video.video_id,
                          video.filename,
                        )}, ${formatTime(moment.start)}, score ${moment.score.toFixed(2)}`}
                        className={`w-full rounded-lg border px-2.5 py-2 text-left transition ${
                          activeCell === key
                            ? "border-accent-400 bg-accent-500/10"
                            : "border-transparent hover:border-edge-strong hover:bg-ink-800"
                        }`}
                      >
                        <span className="block font-mono text-xs text-mist-200">
                          {formatTime(moment.start)} – {formatTime(moment.end)}
                        </span>
                        <span className="mt-1.5 flex items-center gap-1.5">
                          <ScoreBar score={moment.score} />
                          <span className="font-mono text-[11px] text-mist-400">
                            {moment.score.toFixed(2)}
                          </span>
                        </span>
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/**
 * Cosine similarity as a bar.
 *
 * Clamped at both ends because the score is 1 - cosine distance and can come
 * back negative for an unrelated chunk, which would otherwise render as a
 * negative width and be dropped silently.
 */
function ScoreBar({ score }: { score: number }) {
  const filled = Math.max(0, Math.min(1, score));
  return (
    <span className="block h-1 w-8 shrink-0 overflow-hidden rounded-full bg-edge">
      <span
        className="block h-full rounded-full bg-accent-400"
        style={{ width: `${filled * 100}%` }}
      />
    </span>
  );
}
