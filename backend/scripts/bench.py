"""Measure what this machine actually does: memory, speed, disk.

Every number in the README's "Runs fully offline" table comes from here. Nothing
is estimated or scaled from someone else's benchmark.

Each measurement runs in its own process, which is not fussiness: peak working
set only ever goes up within a process, so transcription and search have to be
measured separately or the second one inherits the first one's peak. `all` runs
the others as subprocesses for exactly that reason.

Usage, from the backend/ folder:
    python scripts/bench.py all
    python scripts/bench.py transcribe --media ../sample/sample.mp4
    python scripts/bench.py search --queries 20
    python scripts/bench.py clip
    python scripts/bench.py disk
"""

import argparse
import ctypes
import statistics
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402


# --- peak memory -----------------------------------------------------------
#
# Asked of Windows rather than sampled on a timer. A sampler can miss the peak
# between two samples; PeakWorkingSetSize is the real high-water mark the OS
# recorded, so a short allocation spike cannot hide from it.
class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def peak_rss_mb() -> float:
    if sys.platform != "win32":
        import resource  # noqa: PLC0415

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    # argtypes is not optional here. Without it ctypes passes the process handle
    # as a 32-bit int, GetCurrentProcess() returns the pseudo-handle -1, and the
    # call fails silently and reports 0 MB rather than raising.
    get_info = ctypes.windll.psapi.GetProcessMemoryInfo
    get_info.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    get_info.restype = wintypes.BOOL

    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = wintypes.HANDLE

    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    if not get_info(current(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return counters.PeakWorkingSetSize / 1e6


def free_ram_mb() -> float:
    """Physical memory the OS currently reports as available."""
    if sys.platform != "win32":
        return float("nan")

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.ullAvailPhys / 1e6


def folder_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total / 1e6


# --- measurements ----------------------------------------------------------


def bench_transcribe(media: Path, model_size: str | None) -> None:
    import os

    if model_size:
        os.environ["WHISPER_MODEL"] = model_size
        config.WHISPER_MODEL = model_size

    free_before = free_ram_mb()
    print(f"[bench] transcribe {media.name} with whisper '{config.WHISPER_MODEL}'")
    print(f"[bench]   free RAM before: {free_before:.0f} MB")

    # "small" is noticeably more accurate but roughly doubles the footprint, and
    # this machine has been seen failing the load with mkl_malloc errors when it
    # is tight. Refusing to start is better than a crash halfway through.
    if config.WHISPER_MODEL == "small" and free_before < 2000:
        print("[bench]   SKIPPED: not measured, not enough free RAM (need > 2 GB free)")
        return

    from app import transcribe

    began = time.perf_counter()
    model = transcribe.get_model()
    loaded = time.perf_counter()
    segments, info = model.transcribe(
        str(media),
        language=config.VIDEO_LANGUAGE,
        initial_prompt=config.WHISPER_INITIAL_PROMPT,
        condition_on_previous_text=config.WHISPER_CONDITION_ON_PREVIOUS,
        vad_filter=True,
        beam_size=5,
    )
    count = sum(1 for _ in segments)  # the generator is where the work happens
    done = time.perf_counter()

    audio_minutes = info.duration / 60
    print(f"[bench]   model load:    {loaded - began:.1f}s")
    print(f"[bench]   {count} segments from {info.duration:.0f}s of audio")
    print(f"[bench]   transcription: {done - loaded:.1f}s")
    print(f"[bench]   per minute of audio: {(done - loaded) / audio_minutes:.1f}s")
    print(f"[bench]   realtime factor: {(done - loaded) / info.duration:.2f}x")
    print(f"[bench]   PEAK RAM: {peak_rss_mb():.0f} MB")


def bench_search(count: int) -> None:
    from app.search import search

    queries = [
        "why bring the sample back to Earth",
        "how does the laser measure distance",
        "why study an asteroid instead of meteorites",
        "what happens to the material after it lands",
        "how did you stop users being billed more than once",
        "the agent states the interest rate",
        "customer asked to close the account",
        "warning about sharing a one time password",
        "how is the spacecraft steered near the asteroid",
        "what can carbon chemistry tell us about life",
    ]
    queries = (queries * ((count // len(queries)) + 1))[:count]

    began = time.perf_counter()
    first = search(queries[0], top_k=5)
    cold = time.perf_counter() - began
    print(f"[bench] search: first query {cold:.2f}s (includes loading the model)")
    print(f"[bench]   it returned {len(first)} results")

    timings = []
    for query in queries:
        started = time.perf_counter()
        search(query, top_k=5)
        timings.append((time.perf_counter() - started) * 1000)

    print(f"[bench]   {len(timings)} warm queries")
    print(f"[bench]   median {statistics.median(timings):.0f} ms")
    print(f"[bench]   min {min(timings):.0f} ms, max {max(timings):.0f} ms")
    print(f"[bench]   PEAK RAM: {peak_rss_mb():.0f} MB")


def bench_clip() -> None:
    """Both cut strategies, on the same file, so the pair is comparable.

    The copy path needs a start that lands ON a keyframe, which is why the
    keyframe is looked up first rather than a round number being picked: asking
    for 199.0s would re-encode and measure the wrong thing twice.
    """
    from app.clipper import KEYFRAME_TOLERANCE_SECONDS, _keyframe_before, cut_clip

    source = config.PROJECT_ROOT / "datasets" / "nasa" / "OSIRIS-REx_Interview_Tim_Haltigin.mp4"
    if not source.exists():
        print(f"[bench] clip: SKIPPED, no file at {source}")
        return

    destination = config.CLIPS_DIR / "bench_clip.mp4"
    keyframe = _keyframe_before(source, 200.0)
    print(f"[bench] clip from {source.name}")
    print(f"[bench]   nearest keyframe before 200s: {keyframe:.3f}s")

    # Start exactly on the keyframe, zero padding, so the gap is 0 and the
    # copy path is taken.
    info = cut_clip(source, destination, keyframe, keyframe + 16.0, padding_seconds=0)
    print(
        f"[bench]   STREAM COPY: {info['took_seconds']}s for {info['actual_duration']}s "
        f"({info['size_bytes'] / 1e6:.1f} MB, gap {info['keyframe_gap']}s"
        f", tolerance {KEYFRAME_TOLERANCE_SECONDS}s)"
    )
    destination.unlink(missing_ok=True)

    info = cut_clip(source, destination, 199.54, 231.59, padding_seconds=2)
    print(
        f"[bench]   RE-ENCODE:   {info['took_seconds']}s for {info['actual_duration']}s "
        f"({info['size_bytes'] / 1e6:.1f} MB, gap {info['keyframe_gap']}s)"
    )
    destination.unlink(missing_ok=True)

    call = config.PROJECT_ROOT / "datasets" / "synthetic_calls" / "audio"
    first_call = next(iter(sorted(call.glob("*.wav"))), None)
    if first_call:
        audio_dest = config.CLIPS_DIR / "bench_clip.m4a"
        info = cut_clip(first_call, audio_dest, 45.0, 65.0, padding_seconds=2)
        print(
            f"[bench]   AUDIO (always re-encoded): {info['took_seconds']}s for "
            f"{info['actual_duration']}s ({info['size_bytes'] / 1e6:.2f} MB)"
        )
        audio_dest.unlink(missing_ok=True)

    print(f"[bench]   PEAK RAM: {peak_rss_mb():.0f} MB")


def bench_disk() -> None:
    from huggingface_hub import constants

    cache = Path(constants.HF_HUB_CACHE)
    whisper = cache / f"models--Systran--faster-whisper-{config.WHISPER_MODEL}"
    embed = cache / ("models--" + config.EMBED_MODEL.replace("/", "--"))

    print("[bench] disk")
    print(f"[bench]   whisper '{config.WHISPER_MODEL}': {folder_size_mb(whisper):.0f} MB")
    print(f"[bench]   embedding model:    {folder_size_mb(embed):.0f} MB")
    print(f"[bench]   models total:       {folder_size_mb(whisper) + folder_size_mb(embed):.0f} MB")
    print(f"[bench]   chroma index:       {folder_size_mb(config.CHROMA_DIR):.1f} MB")
    print(f"[bench]   cached transcripts: {folder_size_mb(config.TRANSCRIPTS_DIR):.1f} MB")

    from app.store import count_chunks, list_videos

    videos = list_videos()
    print(f"[bench]   holding {len(videos)} recordings, {count_chunks()} chunks")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "what", choices=("all", "transcribe", "search", "clip", "disk")
    )
    parser.add_argument("--media", default="../sample/sample.mp4")
    parser.add_argument("--whisper", default=None, help="override WHISPER_MODEL")
    parser.add_argument("--queries", type=int, default=20)
    args = parser.parse_args()

    print(f"[bench] free RAM now: {free_ram_mb():.0f} MB\n")

    if args.what == "all":
        # Subprocesses, so each measurement reports its OWN peak working set.
        for step in ("transcribe", "search", "clip", "disk"):
            command = [sys.executable, __file__, step]
            if step == "transcribe":
                command += ["--media", args.media]
            print("=" * 64, flush=True)
            subprocess.run(command, check=False)
            print(flush=True)
        return 0

    if args.what == "transcribe":
        bench_transcribe(Path(args.media).resolve(), args.whisper)
    elif args.what == "search":
        bench_search(args.queries)
    elif args.what == "clip":
        bench_clip()
    else:
        bench_disk()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
