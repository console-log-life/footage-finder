"""Turn a video file into timestamped transcript segments.

This is the only part of the project that touches audio. Everything downstream
(chunking, embedding, search) works purely on the JSON this module writes.
"""

from __future__ import annotations

import gc
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

# config is imported first on purpose: it sets HF_HUB_DISABLE_SYMLINKS_WARNING,
# which huggingface_hub only reads at import time.
from . import config
from faster_whisper import WhisperModel


@dataclass
class Segment:
    """One short run of speech. Whisper decides the boundaries, usually a sentence."""

    start: float  # seconds from the start of the video
    end: float
    text: str


# Loading the model reads ~500MB off disk, so we do it once per process.
_model: WhisperModel | None = None


def get_model() -> WhisperModel:
    global _model
    if _model is None:
        print(
            f"[transcribe] loading whisper '{config.WHISPER_MODEL}' "
            f"on {config.WHISPER_DEVICE} ({config.WHISPER_COMPUTE_TYPE})..."
        )
        _model = WhisperModel(
            config.WHISPER_MODEL,
            device=config.WHISPER_DEVICE,
            compute_type=config.WHISPER_COMPUTE_TYPE,
            cpu_threads=config.WHISPER_CPU_THREADS,
        )
    return _model


def release_model() -> None:
    """Drop the Whisper model so its memory goes back to the OS.

    Only worth doing on a low-memory machine: transcription is finished by the time
    the embedding model needs to load, and holding both at once can exhaust RAM.
    """
    global _model
    if _model is not None:
        _model = None
        gc.collect()
        print("[transcribe] released whisper model")


# Distinguishes "caller said nothing about a prompt" from "caller explicitly asked
# for no prompt". Plain None cannot: None IS the no-prompt value, so a default of
# None would make the config setting unreachable through this argument.
_USE_CONFIG = object()


def transcript_path(video_id: str) -> Path:
    return config.TRANSCRIPTS_DIR / f"{video_id}.json"


def transcribe_video(
    video_path: str | Path,
    video_id: str,
    initial_prompt: str | None | object = _USE_CONFIG,
) -> dict:
    """Transcribe a recording and write it to backend/data/transcripts/<video_id>.json.

    initial_prompt is a vocabulary hint for the decoder. Omit it to use whatever
    config says (nothing, unless WHISPER_INITIAL_PROMPT is set in .env); pass a
    string to bias this one recording; pass None to force no prompt at all.

    Returns the same dict that gets written.
    """
    video_path = Path(video_path)
    if not video_path.exists():
        raise FileNotFoundError(f"No video at {video_path}")

    prompt = (
        config.WHISPER_INITIAL_PROMPT if initial_prompt is _USE_CONFIG else initial_prompt
    )

    model = get_model()
    started = time.perf_counter()

    # vad_filter drops silent stretches before decoding. Without it Whisper tends
    # to invent text during long pauses, which would pollute the search index.
    #
    # initial_prompt is normally nothing. A vocabulary hint only helps on material
    # that actually contains those words, and biases the decoder toward them
    # everywhere else, so it is opted into per recording rather than applied to
    # the whole library. See VOCAB_PROMPT in config.py.
    segment_iter, info = model.transcribe(
        str(video_path),
        language=config.VIDEO_LANGUAGE,
        initial_prompt=prompt,
        condition_on_previous_text=config.WHISPER_CONDITION_ON_PREVIOUS,
        vad_filter=True,
        beam_size=5,
    )

    # transcribe() returns a *generator*: no audio is decoded until we iterate.
    # That is why the progress printing below happens here and not above.
    segments: list[Segment] = []
    for s in segment_iter:
        text = s.text.strip()
        if not text:
            continue
        segments.append(Segment(start=round(s.start, 2), end=round(s.end, 2), text=text))
        if len(segments) % 25 == 0:
            print(f"[transcribe] {len(segments)} segments, at {s.end:.0f}s ...", flush=True)

    elapsed = time.perf_counter() - started
    result = {
        "video_id": video_id,
        "source": str(video_path),
        "language": info.language,
        "language_probability": round(info.language_probability, 3),
        "duration_seconds": round(info.duration, 2),
        "whisper_model": config.WHISPER_MODEL,
        # Recorded so you can tell a prompted transcript from an unprompted one
        # without re-running anything.
        "initial_prompt": prompt,
        "transcribed_in_seconds": round(elapsed, 1),
        "segment_count": len(segments),
        "segments": [asdict(s) for s in segments],
    }

    out = transcript_path(video_id)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[transcribe] done: {len(segments)} segments from "
        f"{result['duration_seconds']:.0f}s of video in {elapsed:.0f}s -> {out.name}"
    )
    return result


def load_transcript(video_id: str) -> dict:
    """Read a transcript written by a previous run."""
    path = transcript_path(video_id)
    if not path.exists():
        raise FileNotFoundError(f"No transcript for '{video_id}'. Run the ingest script first.")
    return json.loads(path.read_text(encoding="utf-8"))
