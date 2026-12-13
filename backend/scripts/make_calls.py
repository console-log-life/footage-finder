"""Turn the synthetic call scripts into call audio, entirely offline.

Reads datasets/synthetic_calls/scripts/*.txt and writes one .wav per script into
datasets/synthetic_calls/audio/ (gitignored).

The voices are the SAPI5 voices that ship with Windows, driven through pyttsx3.
Nothing is sent anywhere: there is no network call in this file or under it, which
is the whole reason for using the built-in voices rather than a hosted TTS.

Agent and customer get DIFFERENT voices. That matters for more than realism: with
one voice the two speakers run together into a wall of speech and Whisper's
segment boundaries stop lining up with the turns, so a result's timestamp lands
mid-exchange.

Every turn of every call is queued and then synthesized in one pass; see the
comment in main() for why it cannot be done call by call.

Usage, from the backend/ folder:
    python scripts/make_calls.py                      # all five calls
    python scripts/make_calls.py --only call_1        # one, by filename prefix
    python scripts/make_calls.py --list-voices        # what this machine has
    python scripts/make_calls.py --rate 160 --gap 0.4
"""

import argparse
import os
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402

SCRIPTS_DIR = config.PROJECT_ROOT / "datasets" / "synthetic_calls" / "scripts"
AUDIO_DIR = config.PROJECT_ROOT / "datasets" / "synthetic_calls" / "audio"

# Which installed voice to prefer for each speaker, best first. Matched as a
# substring of the voice name, case-insensitively. Anything not listed still
# works: the fallback below just takes two different voices in the order the
# system reports them, because "two distinct voices" is the real requirement and
# which two they are is cosmetic.
AGENT_VOICE_HINTS = ("david", "mark", "george", "ravi")
CUSTOMER_VOICE_HINTS = ("zira", "hazel", "susan", "heera")

SPEAKERS = ("AGENT", "CUSTOMER")


def parse_script(path: Path) -> list[tuple[str, str]]:
    """Read a script into [(speaker, line), ...].

    Blank lines and # comments are dropped. A line without a recognised
    "SPEAKER:" prefix is an error rather than a silent skip: a typo that made a
    turn vanish would leave a gap in the audio that nothing downstream reports.
    """
    turns: list[tuple[str, str]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        speaker, _, text = line.partition(":")
        speaker = speaker.strip().upper()
        if speaker not in SPEAKERS or not text.strip():
            raise ValueError(
                f"{path.name}:{number}: expected 'AGENT: ...' or 'CUSTOMER: ...', got {raw!r}"
            )
        turns.append((speaker, text.strip()))
    if not turns:
        raise ValueError(f"{path.name}: no turns found")
    return turns


def pick_voices(engine) -> tuple[str, str, str, str]:
    """Choose (agent_id, agent_name, customer_id, customer_name).

    Raises if the machine cannot offer two different voices, which is the one
    thing this script genuinely needs and cannot work around.
    """
    voices = [(v.id, v.name) for v in engine.getProperty("voices")]
    if len(voices) < 2:
        raise RuntimeError(
            f"need two different voices, this machine reports {len(voices)}: "
            f"{[n for _, n in voices]}. Add a voice under Settings > Time & language "
            "> Speech, or run with --list-voices to see what is installed."
        )

    def first_match(hints: tuple[str, ...], taken: str | None) -> tuple[str, str] | None:
        for hint in hints:
            for vid, name in voices:
                if hint in name.lower() and vid != taken:
                    return vid, name
        return None

    agent = first_match(AGENT_VOICE_HINTS, None) or voices[0]
    customer = first_match(CUSTOMER_VOICE_HINTS, agent[0])
    if customer is None:
        customer = next((v for v in voices if v[0] != agent[0]))
    return agent[0], agent[1], customer[0], customer[1]


def queue_turn(engine, voice_id: str, text: str, dest: Path) -> None:
    """Add one turn to the engine's queue. Nothing is synthesized until the drain.

    pyttsx3 is a command QUEUE in front of the driver: setProperty and
    save_to_file are both pushed onto it and only carried out when runAndWait
    drains the loop. That is what makes a per-turn voice change work from a single
    drain - the voice switch is itself queued, in order, between the two
    utterances it separates. Verified by synthesizing one sentence as voice A,
    voice B and voice A again in one drain: the two A files came out
    byte-identical and the B file differed.
    """
    engine.setProperty("voice", voice_id)
    engine.save_to_file(text, str(dest))


def concatenate(parts: list[Path], dest: Path, gap_seconds: float) -> float:
    """Join the per-turn wavs into one, with a pause between turns.

    The pause is doing real work, not just sounding natural: Whisper's VAD uses
    silence to decide where a segment ends, so a gap between turns is what makes
    the transcript break on speaker changes.

    Every part comes from the same engine, so the formats match. It is asserted
    rather than assumed, because a mismatch would not fail here - it would write a
    file that plays at the wrong speed, which is far harder to notice later.
    """
    with wave.open(str(parts[0])) as first:
        params = first.getparams()

    silence = b"\x00" * (
        int(params.framerate * gap_seconds) * params.sampwidth * params.nchannels
    )

    dest.parent.mkdir(parents=True, exist_ok=True)
    frames = 0
    with wave.open(str(dest), "wb") as out:
        out.setnchannels(params.nchannels)
        out.setsampwidth(params.sampwidth)
        out.setframerate(params.framerate)
        for index, part in enumerate(parts):
            with wave.open(str(part)) as src:
                if (src.getnchannels(), src.getsampwidth(), src.getframerate()) != (
                    params.nchannels,
                    params.sampwidth,
                    params.framerate,
                ):
                    raise RuntimeError(
                        f"{part.name} has a different audio format from {parts[0].name}; "
                        "joining them would play at the wrong speed"
                    )
                data = src.readframes(src.getnframes())
            if index:
                out.writeframes(silence)
                frames += len(silence) // (params.sampwidth * params.nchannels)
            out.writeframes(data)
            frames += len(data) // (params.sampwidth * params.nchannels)

    return frames / params.framerate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="only scripts whose filename starts with this")
    parser.add_argument(
        "--rate",
        type=int,
        default=175,
        help="speaking rate in words per minute-ish SAPI units (default: 175)",
    )
    parser.add_argument(
        "--gap",
        type=float,
        default=0.35,
        help="silence between turns, in seconds (default: 0.35)",
    )
    parser.add_argument(
        "--list-voices", action="store_true", help="print the installed voices and exit"
    )
    args = parser.parse_args()

    # Imported here, not at the top, so --help works on a machine without it.
    try:
        import pyttsx3
    except ImportError:
        print(
            "ERROR: pyttsx3 is not installed. It is a dev-only dependency:\n"
            "  .venv\\Scripts\\python -m pip install -r backend/requirements-dev.txt",
            file=sys.stderr,
        )
        return 1

    engine = pyttsx3.init()

    if args.list_voices:
        for voice in engine.getProperty("voices"):
            print(f"{voice.name}\n    {voice.id}")
        return hard_exit(0)

    try:
        agent_id, agent_name, customer_id, customer_name = pick_voices(engine)
    except RuntimeError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return hard_exit(1)

    print(f"[calls] agent voice:    {agent_name}")
    print(f"[calls] customer voice: {customer_name}")
    print(f"[calls] rate {args.rate}, {args.gap}s between turns")

    scripts = sorted(SCRIPTS_DIR.glob("*.txt"))
    if args.only:
        scripts = [s for s in scripts if s.stem.startswith(args.only)]
    if not scripts:
        print(f"ERROR: no scripts matched in {SCRIPTS_DIR}", file=sys.stderr)
        return hard_exit(1)

    engine.setProperty("rate", args.rate)
    voice_for = {"AGENT": agent_id, "CUSTOMER": customer_id}

    # EVERY turn of EVERY call is queued before a single runAndWait, because the
    # engine only survives one drain on this machine: a second runAndWait never
    # returns. That is why synthesis cannot be interleaved with the joining step,
    # and why progress is reported after the fact rather than call by call.
    #
    # One temp dir for the lot, removed even if something fails. The per-turn
    # files are an implementation detail; only the joined calls are kept.
    with tempfile.TemporaryDirectory(prefix="ff_tts_") as temp:
        queued: list[tuple[Path, list[Path]]] = []
        for script in scripts:
            turns = parse_script(script)
            parts = []
            for index, (speaker, text) in enumerate(turns):
                part = Path(temp) / f"{script.stem}_{index:03d}_{speaker.lower()}.wav"
                queue_turn(engine, voice_for[speaker], text, part)
                parts.append(part)
            queued.append((script, parts))
            print(f"[calls] queued {script.name}: {len(turns)} turns", flush=True)

        print(f"[calls] synthesizing {sum(len(p) for _, p in queued)} turns...", flush=True)
        engine.runAndWait()

        for script, parts in queued:
            missing = [p.name for p in parts if not p.exists() or p.stat().st_size == 0]
            if missing:
                print(
                    f"ERROR: the TTS engine produced nothing for {len(missing)} turn(s) "
                    f"of {script.name}: {missing[:3]}",
                    file=sys.stderr,
                )
                return hard_exit(1)

            destination = AUDIO_DIR / f"{script.stem}.wav"
            seconds = concatenate(parts, destination, args.gap)
            size_mb = destination.stat().st_size / 1e6
            print(
                f"[calls] {destination.name}: {seconds:.1f}s, {size_mb:.1f} MB"
                + ("" if 60 <= seconds <= 120 else "  <-- outside the 60-120s target"),
                flush=True,
            )

    print(f"\n[calls] done. Ingest them with short windows, e.g.:")
    print(
        '  python scripts/ingest.py "../datasets/synthetic_calls/audio/'
        f'{scripts[0].stem}.wav" --chunk-seconds 15 --overlap 3'
    )
    return hard_exit(0)


def hard_exit(code: int) -> int:
    """Exit without running interpreter teardown.

    pyttsx3's SAPI5 driver holds a COM event sink that does not come down cleanly
    on this machine: every call is synthesized and written correctly, then the
    process hangs at exit instead of returning. Flushing by hand and calling
    os._exit skips the teardown that hangs. Everything this script produces is
    already closed and on disk by this point - the wav files are written through
    context managers - so there is nothing for an orderly shutdown to finish.
    """
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
