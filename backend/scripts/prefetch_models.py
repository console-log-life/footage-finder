"""Download the models once, so every later run can be fully offline.

Two models are needed and both come from Hugging Face:

  faster-whisper      speech -> timestamped text (config.WHISPER_MODEL)
  sentence-transformers  text -> vectors        (config.EMBED_MODEL)

Nothing else in this project touches the network. Once these are in the local
cache the backend runs with HF_HUB_OFFLINE=1 and TRANSFORMERS_OFFLINE=1 set, and
those two variables turn an attempted download into an immediate error rather
than a request - which is what makes "it runs offline" a thing you can prove
instead of a thing you hope.

That matters because sentence-transformers DOES reach out when it is allowed to:
loading the embedding model sends a HEAD request for modules.json on every start
and only falls back to the cache when that fails. Offline, it never asks.

Usage, from the backend/ folder:
    python scripts/prefetch_models.py
    python scripts/prefetch_models.py --whisper small   # also fetch small
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402


def folder_size(path: Path) -> int:
    """Bytes on disk under `path`, following the symlinks the HF cache uses."""
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            # A broken symlink in the blob store is not worth failing over.
            continue
    return total


def human(size: int) -> str:
    return f"{size / 1e6:.0f} MB" if size else "not found"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--whisper",
        action="append",
        default=None,
        help=f"whisper size to fetch, repeatable (default: {config.WHISPER_MODEL})",
    )
    args = parser.parse_args()
    sizes = args.whisper or [config.WHISPER_MODEL]

    from huggingface_hub import constants

    cache = Path(constants.HF_HUB_CACHE)
    print(f"[prefetch] hugging face cache: {cache}")

    # download_model fetches the files WITHOUT loading the model into memory,
    # which matters on a machine where whisper and torch do not comfortably
    # coexist. Constructing a WhisperModel here would do both.
    from faster_whisper.utils import download_model

    for size in sizes:
        print(f"[prefetch] whisper '{size}' ...", flush=True)
        path = download_model(size)
        print(f"[prefetch]   -> {path}")
        print(f"[prefetch]   {human(folder_size(Path(path)))}")

    # The embedding model IS loaded, on purpose: SentenceTransformer assembles a
    # model from several files plus a config, and the only honest check that the
    # cache holds everything it needs is to have it build one.
    print(f"[prefetch] embedding model '{config.EMBED_MODEL}' ...", flush=True)
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(config.EMBED_MODEL)
    vector = model.encode(["warm up"], normalize_embeddings=True)
    print(f"[prefetch]   loaded, {vector.shape[1]} dimensions")

    repo = "models--" + config.EMBED_MODEL.replace("/", "--")
    print(f"[prefetch]   {human(folder_size(cache / repo))}")

    print("\n[prefetch] done. Now run everything offline:")
    print('  $env:HF_HUB_OFFLINE = "1"; $env:TRANSFORMERS_OFFLINE = "1"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
