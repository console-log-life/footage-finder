"""Cut a moment out of the original media file (video, or audio-only).

There is no ffmpeg binary on this machine, so this uses PyAV, which bundles the
same FFmpeg libraries in its wheel.

Two strategies, and the choice is about honesty of the cut:

  stream copy  Fast, no quality loss, but it can only start on a keyframe. If the
               nearest keyframe is seconds before the requested start, the clip
               silently contains footage nobody asked for and is longer than it
               claims to be.
  re-encode    Slower, but starts exactly where asked.

So the keyframe distance decides. Copy when the keyframe is effectively at the
cut point, re-encode when it is not, and report which one happened rather than
leaving the caller to wonder why a 45s request produced a 52s file.
"""

from __future__ import annotations

import time
from fractions import Fraction
from pathlib import Path

import av

# How far before the requested start a keyframe may sit and still allow a stream
# copy. Beyond this the leading extra footage is noticeable, so re-encode.
KEYFRAME_TOLERANCE_SECONDS = 0.25


def _probe(source: Path) -> tuple[float, bool]:
    """Return (duration_seconds, has_audio)."""
    with av.open(str(source)) as container:
        duration = (container.duration or 0) / av.time_base
        has_audio = bool(container.streams.audio)
        return duration, has_audio


def media_kind(source: Path) -> str:
    """"video" if the file carries pictures, "audio" if it is sound only.

    The caller needs this BEFORE cutting, because it decides the container and
    the media type of the result, and those are part of the filename it hands to
    the browser. Decided by what the file actually contains rather than by its
    extension: an .mp4 holding only an AAC track is audio, whatever it is called.
    """
    with av.open(str(source)) as container:
        return "video" if container.streams.video else "audio"


def _keyframe_before(source: Path, target: float) -> float:
    """Timestamp of the last video keyframe at or before `target`."""
    with av.open(str(source)) as container:
        stream = container.streams.video[0]
        container.seek(int(target / stream.time_base), stream=stream, backward=True)
        for packet in container.demux(stream):
            if packet.pts is None:
                continue
            if packet.is_keyframe:
                return float(packet.pts * packet.time_base)
        return 0.0


def _aac_layout(in_a) -> str:
    """A channel layout name the AAC encoder will actually accept.

    A .wav written by the Windows TTS voices carries no channel mask, so FFmpeg
    reports its layout as the unspecified "1 channels" rather than "mono". That
    name round-trips through PyAV without complaint and then fails at the first
    encode with avcodec_open2(aac) / EINVAL, because the encoder cannot open
    against a layout it does not recognise. Mapping the channel COUNT onto a named
    layout is what fixes it.

    Anything above two channels keeps the source's own name: those layouts are
    specific (5.1 is not "six channels") and guessing would silently remix them.
    """
    layout = in_a.codec_context.layout
    if layout.nb_channels == 1:
        return "mono"
    if layout.nb_channels == 2:
        return "stereo"
    return layout.name


def _stream_copy(source: Path, dest: Path, start: float, end: float) -> None:
    with av.open(str(source)) as inp, av.open(str(dest), "w") as out:
        in_v = inp.streams.video[0]
        in_a = inp.streams.audio[0] if inp.streams.audio else None

        out_v = out.add_stream_from_template(in_v)
        out_a = out.add_stream_from_template(in_a) if in_a else None
        mapping = {in_v: out_v}
        if in_a and out_a:
            mapping[in_a] = out_a

        inp.seek(int(start / in_v.time_base), stream=in_v, backward=True)

        # Every packet from the keyframe onwards is muxed, including the ones
        # just before the cut point: dropping those would break decoding of the
        # frames that were actually asked for.
        #
        # Timestamps must be rebased so the clip starts at zero; copying the
        # originals would produce a file that claims to begin minutes in.
        offsets: dict = {}
        for packet in inp.demux(list(mapping)):
            if packet.pts is None or packet.dts is None:
                continue
            seconds = float(packet.pts * packet.time_base)
            if seconds > end:
                if packet.stream is in_v:
                    break
                continue
            base = offsets.setdefault(packet.stream, packet.pts)
            packet.pts -= base
            packet.dts = (packet.dts - base) if packet.dts is not None else None
            packet.stream = mapping[packet.stream]
            out.mux(packet)


def _reencode(source: Path, dest: Path, start: float, end: float) -> None:
    with av.open(str(source)) as inp, av.open(str(dest), "w") as out:
        in_v = inp.streams.video[0]
        in_a = inp.streams.audio[0] if inp.streams.audio else None

        out_v = out.add_stream("libx264", rate=in_v.average_rate or 30)
        out_v.width = in_v.codec_context.width
        out_v.height = in_v.codec_context.height
        out_v.pix_fmt = "yuv420p"
        # veryfast keeps a 40s clip to a few seconds of CPU; this is an editor's
        # convenience export, not a mastering step.
        out_v.options = {"preset": "veryfast", "crf": "23"}
        # An output stream has no time_base until encoding starts, so pts has
        # nothing to be expressed in. Fix one up front: 1/90000 is the MPEG
        # standard tick and is fine enough that no frame time gets rounded onto
        # its neighbour.
        video_time_base = Fraction(1, 90000)
        out_v.codec_context.time_base = video_time_base

        out_a = None
        resampler = None
        if in_a:
            out_a = out.add_stream("aac", rate=in_a.codec_context.sample_rate)
            out_a.layout = _aac_layout(in_a)
            resampler = av.AudioResampler(
                format="fltp", layout=out_a.layout.name, rate=out_a.rate
            )

        inp.seek(int(start / in_v.time_base), stream=in_v, backward=True)
        streams = [in_v] + ([in_a] if in_a else [])

        for frame in inp.decode(*streams):
            if frame.time is None:
                continue
            # Decoding begins at the keyframe before `start`, so frames ahead of
            # the cut are decoded and then discarded. That is the price of an
            # exact start.
            if frame.time < start:
                continue
            if frame.time > end:
                break

            elapsed = frame.time - start
            if isinstance(frame, av.VideoFrame):
                frame.pts = int(round(elapsed / video_time_base))
                frame.time_base = video_time_base
                for packet in out_v.encode(frame):
                    out.mux(packet)
            elif out_a is not None and resampler is not None:
                for resampled in resampler.resample(frame):
                    resampled.pts = None  # let the encoder lay them end to end
                    for packet in out_a.encode(resampled):
                        out.mux(packet)

        for packet in out_v.encode():
            out.mux(packet)
        if out_a is not None:
            for packet in out_a.encode():
                out.mux(packet)


def _reencode_audio(source: Path, dest: Path, start: float, end: float) -> None:
    """Cut an audio-only file by re-encoding to AAC.

    No keyframe question arises here, so there is no copy-or-re-encode decision to
    make: every audio frame decodes on its own, which is why the cut can be exact
    for the price of a cheap encode (a 60s call is well under a second).

    A stream copy is not used even though it would be lossless, because the source
    for the call demo is PCM .wav and MP4 cannot carry PCM. Re-encoding to AAC is
    the one path that works for .wav, .mp3 and .m4a alike and produces a file every
    browser will play.
    """
    with av.open(str(source)) as inp, av.open(str(dest), "w") as out:
        in_a = inp.streams.audio[0]
        out_a = out.add_stream("aac", rate=in_a.codec_context.sample_rate)
        out_a.layout = _aac_layout(in_a)
        resampler = av.AudioResampler(
            format="fltp", layout=out_a.layout.name, rate=out_a.rate
        )

        inp.seek(int(start / in_a.time_base), stream=in_a, backward=True)
        for frame in inp.decode(in_a):
            if frame.time is None:
                continue
            if frame.time < start:
                continue
            if frame.time > end:
                break
            for resampled in resampler.resample(frame):
                # pts=None lets the encoder lay the frames end to end, which is
                # what makes the clip start at zero instead of at `start`.
                resampled.pts = None
                for packet in out_a.encode(resampled):
                    out.mux(packet)

        for packet in out_a.encode():
            out.mux(packet)


def cut_clip(
    source: Path,
    dest: Path,
    start: float,
    end: float,
    padding_seconds: float = 2.0,
) -> dict:
    """Cut [start-padding, end+padding] out of `source` into `dest`.

    Padding exists because a chunk boundary is where the chunker split the
    transcript, not where the sentence began. A couple of seconds either side
    usually recovers the run-up to the point being made.
    """
    source = Path(source)
    if not source.exists():
        raise FileNotFoundError(f"Original file is missing: {source}")
    if end <= start:
        raise ValueError(f"end ({end}) must be after start ({start})")

    duration, _ = _probe(source)
    cut_start = max(0.0, start - padding_seconds)
    cut_end = min(duration, end + padding_seconds) if duration else end + padding_seconds

    kind = media_kind(source)
    if kind == "audio":
        # No video track, so there are no keyframes to align to and nothing to
        # report about them.
        keyframe, gap, method = cut_start, 0.0, "reencode"
    else:
        keyframe = _keyframe_before(source, cut_start)
        gap = cut_start - keyframe
        method = "copy" if gap <= KEYFRAME_TOLERANCE_SECONDS else "reencode"

    dest.parent.mkdir(parents=True, exist_ok=True)
    began = time.perf_counter()
    if kind == "audio":
        _reencode_audio(source, dest, cut_start, cut_end)
    elif method == "copy":
        _stream_copy(source, dest, cut_start, cut_end)
    else:
        _reencode(source, dest, cut_start, cut_end)
    took = time.perf_counter() - began

    actual, _ = _probe(dest)
    return {
        "path": dest,
        "kind": kind,
        "method": method,
        "requested_start": round(cut_start, 3),
        "requested_end": round(cut_end, 3),
        "requested_duration": round(cut_end - cut_start, 3),
        "actual_duration": round(actual, 3),
        "keyframe_before_start": round(keyframe, 3),
        "keyframe_gap": round(gap, 3),
        "took_seconds": round(took, 2),
        "size_bytes": dest.stat().st_size,
    }
