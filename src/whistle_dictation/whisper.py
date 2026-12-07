"""Pinned, fully local Whisper Turbo provisioning and CPU INT8 inference."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .runtime import configure_environment

TURBO_REPOSITORY = "dropbox-dash/faster-whisper-large-v3-turbo"
TURBO_REVISION = "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
TURBO_MODEL_SHA256 = "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"
TURBO_FILES = ("config.json", "model.bin", "preprocessor_config.json",
               "tokenizer.json", "vocabulary.json")


def turbo_directory(root: Path) -> Path:
    return root / "models" / "whisper-large-v3-turbo"


def verify_turbo(root: Path) -> Path:
    directory = turbo_directory(root)
    missing = [name for name in TURBO_FILES if not (directory / name).is_file()]
    if missing:
        raise RuntimeError("Whisper Turbo is not installed. Run Setup.ps1 to download its model.")
    digest = hashlib.sha256()
    with (directory / "model.bin").open("rb") as model_file:
        for block in iter(lambda: model_file.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != TURBO_MODEL_SHA256:
        raise RuntimeError("Whisper Turbo model checksum mismatch. Run Setup.ps1 again.")
    return directory


def download_turbo(root: Path) -> dict:
    """Fetch only the fixed, checksummed MIT model snapshot during explicit setup."""
    previous_offline = os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    from huggingface_hub import snapshot_download

    directory = turbo_directory(root)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        snapshot_download(
            repo_id=TURBO_REPOSITORY,
            revision=TURBO_REVISION,
            local_dir=str(directory),
            allow_patterns=list(TURBO_FILES),
            max_workers=2,
        )
    finally:
        if previous_offline is not None:
            os.environ["HF_HUB_OFFLINE"] = previous_offline
    verify_turbo(root)
    return {"repository": TURBO_REPOSITORY, "revision": TURBO_REVISION,
            "model_sha256": TURBO_MODEL_SHA256, "directory": str(directory)}


class TurboRecognizer:
    def __init__(self, root: Path):
        configure_environment(root)
        directory = verify_turbo(root)
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            str(directory), device="cpu", compute_type="int8",
            cpu_threads=max(1, min(8, os.cpu_count() or 1)), num_workers=1,
        )

    def transcribe(self, samples, *, language: str | None, keywords: list[str]) -> dict[str, str]:
        options = {"language": language, "beam_size": 5, "vad_filter": True,
                   "condition_on_previous_text": True}
        if keywords:
            # Whisper accepts a short text prompt; cap it to avoid displacing the audio.
            options["initial_prompt"] = ("Vocabulary: " + ", ".join(keywords))[:240]
        segments, _ = self.model.transcribe(samples, **options)
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        return {"text": text}


def load_turbo_model(root: Path) -> TurboRecognizer:
    return TurboRecognizer(root)
