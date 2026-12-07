"""Pinned offline speech-model catalog: what can be installed, verified and loaded.

Every downloadable file is pinned to an upstream revision and its SHA256. Large
files use their Git LFS ids; small text files were matched to that revision's Git
blob ids and then hashed. Loading always verifies every file first and never
touches the network.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .runtime import configure_environment, sha256, verify_runtime


@dataclass(frozen=True)
class ModelFile:
    name: str
    sha256: str
    size: int


@dataclass(frozen=True)
class ModelSpec:
    id: str
    label: str
    engine: str  # "whisper" (faster-whisper), "onnx" (onnx-asr) or "whistle" (Cactus Needle)
    folder: str
    summary: str
    languages: str
    license: str
    repository: str = ""
    revision: str = ""
    files: tuple[ModelFile, ...] = ()
    onnx_name: str = ""
    hints: bool = False  # accepts the language and personal-dictionary hints
    translate: bool = False  # can translate speech to English text
    size_mb: int = 0

    @property
    def size_bytes(self) -> int:
        return sum(item.size for item in self.files)


CATALOG: dict[str, ModelSpec] = {spec.id: spec for spec in (
    ModelSpec(
        "turbo", "Whisper large-v3-turbo", "whisper", "whisper-large-v3-turbo",
        "Accurate in many languages; about 5 s per dictation on a CPU.",
        "99 languages", "MIT", "dropbox-dash/faster-whisper-large-v3-turbo",
        "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", (
            ModelFile("config.json", "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e", 2263),
            ModelFile("model.bin", "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da", 1617884929),
            ModelFile("preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711", 340),
            ModelFile("tokenizer.json", "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd", 2710337),
            ModelFile("vocabulary.json", "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1", 1068114),
        ), hints=True, size_mb=1622),
    ModelSpec(
        "parakeet", "Parakeet TDT 0.6B v3", "onnx", "parakeet-tdt-0.6b-v3",
        "Fastest accurate choice on a CPU; detects the language itself.",
        "25 European languages", "CC BY 4.0", "istupakov/parakeet-tdt-0.6b-v3-onnx",
        "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce", (
            ModelFile("config.json", "666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466", 97),
            ModelFile("vocab.txt", "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d", 93939),
            ModelFile("nemo128.onnx", "a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f", 139764),
            ModelFile("encoder-model.int8.onnx", "6139d2fa7e1b086097b277c7149725edbab89cc7c7ae64b23c741be4055aff09", 652183999),
            ModelFile("decoder_joint-model.int8.onnx", "eea7483ee3d1a30375daedc8ed83e3960c91b098812127a0d99d1c8977667a70", 18202004),
        ), onnx_name="nemo-parakeet-tdt-0.6b-v3", size_mb=671),
    ModelSpec(
        "parakeet_en", "Parakeet TDT 0.6B v2 (English)", "onnx", "parakeet-tdt-0.6b-v2",
        "English-only Parakeet; as fast as v3.",
        "English", "CC BY 4.0", "istupakov/parakeet-tdt-0.6b-v2-onnx",
        "0bbb45a3365852604aef28b538a8f066f4ccaa85", (
            ModelFile("config.json", "666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466", 97),
            ModelFile("vocab.txt", "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d", 9384),
            ModelFile("nemo128.onnx", "a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f", 139764),
            ModelFile("encoder-model.int8.onnx", "3e0581fda6ab843888b51e56d7ee78b6d5bc3237ec113af1f732d1d5286aa155", 652184014),
            ModelFile("decoder_joint-model.int8.onnx", "a449f49acd68979d418651dd2dcb737cc0f1bf0225e009e29ee326354edbf7d3", 8998286),
        ), onnx_name="nemo-parakeet-tdt-0.6b-v2", size_mb=661),
    ModelSpec(
        "whisper_small", "Whisper small", "whisper", "faster-whisper-small",
        "Smaller Whisper that can also translate your speech into English.",
        "99 languages", "MIT", "Systran/faster-whisper-small",
        "536b0662742c02347bc0e980a01041f333bce120", (
            ModelFile("config.json", "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828", 2370),
            ModelFile("model.bin", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671", 483546902),
            ModelFile("tokenizer.json", "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab", 2203239),
            ModelFile("vocabulary.txt", "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913", 459861),
        ), hints=True, translate=True, size_mb=486),
    ModelSpec(
        "whistle", "Whistle", "whistle", "",
        "Tiny model (17 MB); fastest to load, least accurate.",
        "7 languages", "Apache-2.0", hints=True, size_mb=17),
)}


def get(model_id: str) -> ModelSpec:
    try:
        return CATALOG[model_id]
    except KeyError:
        raise RuntimeError("Unknown speech model selection.") from None


def model_directory(root: Path, model_id: str) -> Path:
    spec = get(model_id)
    return root / "models" / spec.folder if spec.folder else root / "models"


def installed(root: Path, model_id: str) -> bool:
    """Cheap presence check (names and sizes); loading still verifies every hash."""
    spec = get(model_id)
    if spec.engine == "whistle":
        return all((root / "models" / name).is_file() for name in ("manifest.json", "whistle.cact", "libneedle.dll"))
    directory = model_directory(root, model_id)
    return all((directory / item.name).is_file() and (directory / item.name).stat().st_size == item.size
               for item in spec.files)


def verify(root: Path, model_id: str) -> Path:
    spec = get(model_id)
    if spec.engine == "whistle":
        verify_runtime(root)
        return root / "models"
    directory = model_directory(root, model_id)
    if not all((directory / item.name).is_file() for item in spec.files):
        raise RuntimeError(f"{spec.label} is not installed. Download it in Settings → Models.")
    for item in spec.files:
        if sha256(directory / item.name) != item.sha256:
            raise RuntimeError(f"{spec.label} checksum mismatch ({item.name}). Download it again.")
    return directory


def downloaded_bytes(root: Path, model_id: str) -> int:
    """Bytes written so far, including partial downloads, for a progress display."""
    directory = model_directory(root, model_id)
    if not directory.is_dir() or not get(model_id).files:
        return 0
    return sum(path.stat().st_size for path in directory.rglob("*") if path.is_file())


def download(root: Path, model_id: str) -> dict:
    """Fetch only the pinned files during an explicit setup or download request."""
    spec = get(model_id)
    if spec.engine == "whistle":
        from .runtime import download_runtime

        return download_runtime(root)
    previous_offline = os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    from huggingface_hub import snapshot_download

    directory = model_directory(root, model_id)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        snapshot_download(repo_id=spec.repository, revision=spec.revision, local_dir=str(directory),
                          allow_patterns=[item.name for item in spec.files], max_workers=2)
    finally:
        if previous_offline is not None:
            os.environ["HF_HUB_OFFLINE"] = previous_offline
    verify(root, model_id)
    return {"model": model_id, "repository": spec.repository, "revision": spec.revision,
            "directory": str(directory)}


def remove(root: Path, model_id: str) -> None:
    """Delete a downloaded model folder. Whistle shares models/ and cannot be removed here."""
    spec = get(model_id)
    if not spec.folder:
        raise RuntimeError(f"{spec.label} cannot be removed from the app.")
    directory = model_directory(root, model_id)
    if directory.is_dir():
        shutil.rmtree(directory)


def load(root: Path, model_id: str):
    """Load a verified recognizer; call only in the worker process or a diagnostic."""
    spec = get(model_id)
    configure_environment(root)
    if spec.engine == "whistle":
        verify_runtime(root)
        import needle

        from .vad import FilteredRecognizer

        # Whistle has no voice-activity filter; without one it can invent text for
        # non-speech such as a sound cue.
        return FilteredRecognizer(needle.Whistle(weights=str(root / "models" / "whistle.cact")))
    directory = verify(root, model_id)
    if spec.engine == "whisper":
        from .whisper import WhisperRecognizer

        return WhisperRecognizer(directory, translate=spec.translate)
    from .parakeet import ParakeetRecognizer

    return ParakeetRecognizer(directory, spec.onnx_name)
