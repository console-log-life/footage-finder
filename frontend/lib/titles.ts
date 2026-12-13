// Display names for the library.
//
// The backend keys everything by video_id, which is the filename without its
// extension: fine as an identifier, ugly on screen. This file is the only place
// that decides what a human sees, so the UI never prints a raw filename.

const DISPLAY_TITLES: Record<string, string> = {
  "OSIRIS-REx_Interviews_Dante_Lauretta": "Dante Lauretta · OSIRIS-REx interview",
  "OSIRIS-REx_Interview_Jason_Dworkin": "Jason Dworkin · OSIRIS-REx interview",
  "OSIRIS-REx_Interview_Tim_Haltigin": "Tim Haltigin · OSIRIS-REx interview",
  sample: "PayLite walkthrough (sample)",
};

/**
 * A readable title for a video.
 *
 * Anything not in the map falls back to a tidied filename, so a video the user
 * adds themselves still reads as words rather than as a path fragment.
 */
export function displayTitle(videoId: string, filename?: string): string {
  const known = DISPLAY_TITLES[videoId];
  if (known) return known;

  const source = filename ?? videoId;
  const withoutExtension = source.replace(/\.[^./\\]+$/, "");
  const spaced = withoutExtension.replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  return spaced || videoId;
}
