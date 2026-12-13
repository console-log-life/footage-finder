// Is this file sound only, or does it have pictures?
//
// The answer decides whether the player mounts <audio> or <video>, and that is
// the only difference the UI cares about: both are HTMLMediaElement, so
// click-to-seek, currentTime and play() are identical on either one.
//
// Decided from the extension rather than asked of the server. The browser plays
// the local file the user picked, so by the time this matters there is a filename
// in hand and no round trip is justified for it. The lists mirror
// VIDEO_SUFFIXES / AUDIO_SUFFIXES in backend/app/main.py.

const AUDIO_EXTENSIONS = ["wav", "mp3", "m4a"];

export function isAudioFilename(filename: string | null | undefined): boolean {
  if (!filename) return false;
  const extension = filename.split(".").pop()?.toLowerCase() ?? "";
  return AUDIO_EXTENSIONS.includes(extension);
}
