"""Pinned offline speech-model catalog: what can be installed, verified and loaded.

Every downloadable file is pinned to an upstream revision and its SHA256. Large
files use their Git LFS ids; small text files were matched to that revision's Git
blob ids and then hashed. Loading always verifies every file first and never
touches the network.
"""
from __future__ import annotations

import json
import multiprocessing
import multiprocessing.connection
import os
import shutil
import threading
import time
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
    # "gguf" (transcribe.cpp on a GPU), "openvino" (Intel GPU), "whisper" (faster-whisper),
    # "onnx" (onnx-asr) or "whistle"
    engine: str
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
    needs_gpu: bool = False  # an Intel GPU for OpenVINO, any GPU with a Vulkan driver for GGUF models

    @property
    def size_bytes(self) -> int:
        return sum(item.size for item in self.files)


CATALOG: dict[str, ModelSpec] = {spec.id: spec for spec in (
    ModelSpec(
        "cohere", "Cohere Transcribe 2 · GPU", "gguf", "cohere-transcribe-2.0",
        "Most accurate here: half the German errors of Whisper large-v3-turbo, in about 0.2 to 0.5 s per "
        "dictation on an Intel Arc GPU.",
        "14 languages", "Apache-2.0", "handy-computer/cohere-transcribe-2.0-gguf",
        "c5ee570b152bafdede71a08da15a10526d889209", (
            ModelFile("cohere-transcribe-2.0-Q8_0.gguf", "5541edf296d1c2eac72aa299d653ad750dc1161c8986e1a3df560c3f1507d9ca", 2352361856),
        ), size_mb=2352, needs_gpu=True),
    ModelSpec(
        "cohere_nano", "Cohere Transcribe 2 Nano · GPU", "gguf", "cohere-transcribe-2.0-nano",
        "Fastest here: about 0.1 to 0.2 s per dictation on an Intel Arc GPU, as accurate as Whisper large-v3-turbo.",
        "14 languages", "Apache-2.0", "handy-computer/cohere-transcribe-2.0-nano-gguf",
        "e964315c3683c5c767418452ccce0819f455ac11", (
            ModelFile("cohere-transcribe-2.0-nano-Q8_0.gguf", "2afb16bce03e75f2c25aefc3dbc0eaba8734a98a6ddb3bba50147d6b6fcbcd89", 527797280),
        ), size_mb=528, needs_gpu=True),
    ModelSpec(
        "turbo_gpu", "Whisper large-v3-turbo · Intel GPU", "openvino", "whisper-large-v3-turbo-ov",
        "About 0.3 s per dictation on an Intel Arc GPU; the surest at telling languages apart in very short "
        "dictations.",
        "99 languages", "MIT", "OpenVINO/whisper-large-v3-turbo-int8-ov",
        "b568445dd5dc8c695bde596f8acbb4694fd6ba64", (
            ModelFile("added_tokens.json", "3c51f66c4c21f9e126970078f11ae77a78c74aee8df606ee9daba86e467108e0", 34648),
            ModelFile("config.json", "bfd92c097547ab12cb42abae8008be5a59a91fdc5ab39acce24489eb8a3e8a86", 1192),
            ModelFile("generation_config.json", "4617fcca458af3b91a103143aaac919c1ab6680b552d7abd10811b7248bd77b4", 3767),
            ModelFile("merges.txt", "2df2990a395e35e8dfbc7511e08c12d56018d8d04691e0133e5d63b21e154dc6", 493869),
            ModelFile("normalizer.json", "bf1c507dc8724ca9cf9903640dacfb69dae2f00edee4f21ceba106a7392f26dd", 52666),
            ModelFile("openvino_config.json", "9da38e88cec069ad54699d627f1c59d36c36a3dfb54b5e1bb5cfdf5832efaf03", 622),
            ModelFile("openvino_decoder_model.bin", "c064991cbafc4381567d29972b7013dc24026de9c326d03eb1e6e4fc44aa959f", 172534710),
            ModelFile("openvino_decoder_model.xml", "aeb09fafbf1c0cbf84baf30f46763436005822faf3b365359b8de0aa04f03047", 391642),
            ModelFile("openvino_detokenizer.bin", "f2b3c47825a1089525ff65c0c8e49271e1dee69a401a04fc827ac2de5b7766e4", 736198),
            ModelFile("openvino_detokenizer.xml", "6e106a14f14b0771b46b7948a99b1d819ff93b2455b7da8f47761ab9dba9dc56", 9779),
            ModelFile("openvino_encoder_model.bin", "0590a8f35f96d57801c55990028d917821ac721026e34b7f3f59d7561fc908e6", 645332592),
            ModelFile("openvino_encoder_model.xml", "60713d4ed3a8ac8ee020e11c4737ec276d14cabc6a082537bddf2c00ba6ce070", 1518660),
            ModelFile("openvino_tokenizer.bin", "adfa3d9a2920d0f314121270a960ab331ec0f05838544bb8ecaaa422282a6fd4", 1898973),
            ModelFile("openvino_tokenizer.xml", "cba304e7bad54773b9d2cbccfbc8501117ecf2e3c0f4f5331742a0a3c9feed93", 27091),
            ModelFile("preprocessor_config.json", "654cf18d3e163b948ceaf9766da56ce0b52de265d58673cf61c9376f126bd499", 357),
            ModelFile("special_tokens_map.json", "baea4ea09372eb4fca86b4e4346139fd73cb807d5087e9de0948e971739c3e74", 2186),
            ModelFile("tokenizer.json", "5c1bf30c9e716e1477bedef846b01be0013daecb89e9e3ef7ab89b23c178df1b", 3930645),
            ModelFile("tokenizer_config.json", "3c75940dfce3a294fca7041a5faff011677f1b68fa85e47511bb8cf6dccaded6", 282873),
            ModelFile("vocab.json", "6788c80b082e9b0d1393147d3a3e62ba19285ac0c82ace8e5ef00f37ead58971", 835528),
        ), hints=True, size_mb=828, needs_gpu=True),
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
        "whistle", "Cactus Whistle", "whistle", "",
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


def _beyond_260(path: Path) -> str:
    """The path in the form Windows accepts beyond 260 characters. A partial download has a name
    of about 110 characters, three folders below the model's: in an app folder with a long path it
    could not be measured or deleted otherwise."""
    text = os.path.abspath(path)
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return text
    return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text


def downloaded_bytes(root: Path, model_id: str) -> int:
    """Bytes written so far, including partial downloads, for a progress display."""
    directory = model_directory(root, model_id)
    if not directory.is_dir() or not get(model_id).files:
        return 0
    total = 0
    for folder, _folders, names in os.walk(_beyond_260(directory)):
        for name in names:
            try:
                total += os.stat(os.path.join(folder, name)).st_size
            except OSError:
                pass  # gone a moment ago: a partial file that became the model's file
    return total


def download(root: Path, model_id: str) -> dict:
    """Fetch only the pinned files: during setup, when the user asks for a model, or for the one
    model a new copy fetches by itself (AUTOMATIC)."""
    spec = get(model_id)
    if spec.engine == "whistle":
        from .runtime import download_runtime

        return download_runtime(root)
    previous_offline = os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    # Plain HTTPS, not the hub's Xet transport: a download that was stopped goes on from the bytes
    # that are here (Xet starts the file again), and nothing is cached outside the app's folder.
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    import huggingface_hub
    from huggingface_hub import snapshot_download

    huggingface_hub.constants.HF_HUB_DISABLE_XET = True  # read from the environment at import only

    directory = model_directory(root, model_id)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        # token=False: the models are public, so an account the user is signed in to is never sent.
        snapshot_download(repo_id=spec.repository, revision=spec.revision, local_dir=str(directory),
                          allow_patterns=[item.name for item in spec.files], max_workers=2, token=False)
    finally:
        if previous_offline is not None:
            os.environ["HF_HUB_OFFLINE"] = previous_offline
    try:
        verify(root, model_id)
    except RuntimeError:
        _drop_wrong_files(directory, spec)
        raise
    return {"model": model_id, "repository": spec.repository, "revision": spec.revision,
            "directory": str(directory)}


def _drop_wrong_files(directory: Path, spec) -> None:
    """A download ended with wrong bytes: remove those files and what the hub library noted
    about them, so that the next download fetches them again instead of keeping them."""
    for item in spec.files:
        path = directory / item.name
        if path.is_file() and (path.stat().st_size != item.size or sha256(path) != item.sha256):
            path.unlink()
            (directory / ".cache" / "huggingface" / "download" / f"{item.name}.metadata").unlink(missing_ok=True)


def remove(root: Path, model_id: str) -> None:
    """Delete a downloaded model folder. Whistle shares models/ and cannot be removed here."""
    spec = get(model_id)
    if not spec.folder:
        raise RuntimeError(f"{spec.label} cannot be removed from the app.")
    directory = model_directory(root, model_id)
    if directory.is_dir():
        shutil.rmtree(_beyond_260(directory))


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
    if spec.engine == "gguf":
        from .transcribecpp import GgufRecognizer

        # When the full model does not fit, its smaller sibling is the one to suggest.
        smaller = get("cohere_nano").label if spec.id == "cohere" else None
        return GgufRecognizer(directory / spec.files[0].name, smaller=smaller)
    if spec.engine == "openvino":
        from .ovwhisper import OpenVinoWhisperRecognizer

        return OpenVinoWhisperRecognizer(directory, root / "data" / "cache" / "openvino")
    if spec.engine == "whisper":
        from .whisper import WhisperRecognizer

        return WhisperRecognizer(directory, translate=spec.translate)
    from .parakeet import ParakeetRecognizer

    return ParakeetRecognizer(directory, spec.onnx_name)


PROBE_SECONDS = 20  # the first use of a graphics driver can take a few seconds
_GPUS: dict[str, list[tuple[str, int]]] = {}
# Time spent waiting for probes in this app run: all of them together get PROBE_SECONDS, so a
# hanging driver cannot hold up the start once per engine.
_probe_waited = 0.0
_probe_lock = threading.Lock()  # the tray app asks from its window and from a warm-up thread


class _NoAnswer(list):
    """What gpus() keeps for an engine whose graphics driver gave no answer in this run. It is an
    empty list, so nothing is run on that GPU, but it is not the answer "there is none": see
    gpus_answered()."""


def _report_gpus(engine: str, sender) -> None:
    """Child process: send the name and memory (0 when unknown) of each GPU the engine can use."""
    found: list[tuple[str, int]] = []
    try:
        if engine == "gguf":
            from .transcribecpp import gpu_devices

            found = [(str(device.description), int(device.memory_total or 0)) for device in gpu_devices()]
        elif engine == "openvino":
            from .ovwhisper import intel_gpu_name

            name = intel_gpu_name()
            found = [(name, 0)] if name else []
    finally:
        sender.send(found)
        sender.close()


def _probe_gpus(engine: str, seconds: float | None = None) -> list[tuple[str, int]] | None:
    """Ask a short-lived process, so the graphics driver (a few hundred MB) never loads into the
    tray app and a driver fault cannot take it down. Waits at most `seconds` (PROBE_SECONDS).
    None when the process gave no answer in that time: it was too slow, or it failed."""
    seconds = PROBE_SECONDS if seconds is None else seconds
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_report_gpus, args=(engine, sender), daemon=True,
                              name=f"whistle-gpu-probe-{engine}")
    found, answered = [], False
    try:
        process.start()
        sender.close()
        # Wait for the answer or for the child to end: a child that dies before it takes its end
        # of the pipe (a failed start) would otherwise leave the parent waiting for the timeout.
        multiprocessing.connection.wait([receiver, process.sentinel], seconds)
        if receiver.poll(0):
            found, answered = receiver.recv(), True
    except (EOFError, OSError):
        answered = False
    finally:
        receiver.close()
        if process.pid is not None:
            process.join(2 if answered else 0)  # one that answered is ending; any other is stopped now
            if process.is_alive():
                process.kill()
                process.join(1)
    return [(str(name), int(memory)) for name, memory in found] if answered else None


def gpus(engine: str) -> list[tuple[str, int]]:
    """GPUs an engine ("gguf" or "openvino") can use here, best first; asked once per app run.
    Empty also when the driver gave no answer in this run, or was not asked because the time for
    asking was used up: gpus_answered() tells the two apart."""
    global _probe_waited
    with _probe_lock:
        if engine not in _GPUS:
            left = PROBE_SECONDS - _probe_waited
            started = time.monotonic()
            answer = _probe_gpus(engine, left) if left > 0 else None
            _GPUS[engine] = _NoAnswer() if answer is None else answer
            _probe_waited += time.monotonic() - started
        return _GPUS[engine]


def gpus_answered(engine: str) -> bool:
    """True when the engine's graphics driver answered in this run, with GPUs or with none. False
    while it is not asked yet, and when it was too slow or failed: the empty list gpus() gives
    then says nothing about this computer. Never asks."""
    return engine in _GPUS and not isinstance(_GPUS[engine], _NoAnswer)


def warm_gpus() -> None:
    """Ask both GPU questions now (from a background thread), so the first window that needs the
    answers, such as Settings, opens without waiting for them."""
    for engine in ("gguf", "openvino"):
        gpus(engine)


def gpus_known() -> bool:
    """True once both GPU questions are answered in this run. Never asks: warm_gpus() does."""
    return all(engine in _GPUS for engine in ("gguf", "openvino"))


def known_usable(model_id: str) -> bool | None:
    """usable(), or None while the GPU question it depends on is still open: for windows that
    must not wait for a graphics driver."""
    spec = get(model_id)
    if spec.needs_gpu and spec.engine not in _GPUS:
        return None
    return usable(model_id)


def cpu_models() -> str:
    """The CPU models to suggest instead of a GPU model, named as the model list shows them."""
    return f"{get('parakeet').label} or {get('turbo').label}"


def usable(model_id: str) -> bool:
    """False when this computer lacks the GPU the model needs, or (GGUF models) its GPU memory is too small."""
    spec = get(model_id)
    if not spec.needs_gpu:
        return True
    if spec.engine == "gguf":
        from .transcribecpp import HEADROOM, fits

        need = int(spec.size_bytes * HEADROOM)
        return any(fits(memory, need) for _name, memory in gpus("gguf"))
    return bool(gpus(spec.engine))


def surely_usable(model_id: str) -> bool:
    """usable(), and for a GGUF model the graphics memory is known to be enough. A driver that
    does not say how much memory it has is good enough for a download the user asks for, not for
    one the app starts by itself."""
    spec = get(model_id)
    if not usable(model_id):
        return False
    if spec.engine != "gguf":
        return True
    from .transcribecpp import HEADROOM

    need = int(spec.size_bytes * HEADROOM)
    return any(memory >= need for _name, memory in gpus("gguf"))


PREFERENCE = ("cohere", "cohere_nano", "turbo_gpu", "turbo", "parakeet", "whisper_small", "parakeet_en", "whistle")

# The model a new copy downloads by itself on its first start, when this computer can surely run
# it: it is too large for the release ZIP. What became of that download is kept in its own small
# file, not in the settings, so that an older version can still read the settings.
AUTOMATIC = "cohere"
AUTOMATIC_TRIES = 3  # starts of the app on which that download may fail before it is given up
DOWNLOAD_STATES = ("pending",     # fetch the model and start using it
                   "stopped",     # the user stopped the download: the app never starts it again
                   "chosen",      # the user chose a model themselves: nothing more is done for them
                   "done",        # the model is here and was put to use: nothing left to do
                   "failed",      # it failed on AUTOMATIC_TRIES starts: the app stops trying
                   "unsuitable")  # this computer cannot run the model


def _download_state_path(root: Path) -> Path:
    return root / "data" / "model-download.json"


def _saved_download(root: Path) -> dict:
    try:
        saved = json.loads(_download_state_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) and saved.get("model") == AUTOMATIC else {}


def download_state(root: Path) -> str | None:
    """What became of the download a new copy starts by itself (DOWNLOAD_STATES). None for a copy
    that never had one, such as a copy that was first started by an older version."""
    state = _saved_download(root).get("state")
    return state if state in DOWNLOAD_STATES else None


def download_failures(root: Path) -> int:
    """On how many starts that download has failed so far."""
    failures = _saved_download(root).get("failures")
    return failures if isinstance(failures, int) and not isinstance(failures, bool) and failures > 0 else 0


def set_download_state(root: Path, state: str, failures: int = 0) -> None:
    if state not in DOWNLOAD_STATES:
        raise ValueError(state)
    path = _download_state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".json.partial")
    saved = {"model": AUTOMATIC, "state": state, "failures": failures}
    partial.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    os.replace(partial, path)


def recommended(root: Path) -> str:
    """Best installed model for this computer: the most accurate GPU model that can run, then the
    fastest one, else Turbo on the CPU."""
    return fallback(root) or "turbo"


def best_here() -> str | None:
    """The model that suits this computer best, installed or not. None while the GPU questions
    are still open."""
    if not gpus_known():
        return None
    return next((model_id for model_id in PREFERENCE if usable(model_id)), "turbo")


def upgrade(root: Path, current: str) -> str | None:
    """A GPU model that is not downloaded yet and would beat `current` on this computer: the one
    to offer a new user. None when the model in use is already the best one this computer can run,
    when the better one is already downloaded (it is then a choice in Settings, not a download),
    or while the GPU questions are still open: this never waits for a graphics driver."""
    best = best_here()
    ranked = list(PREFERENCE)
    if (best is None or not get(best).needs_gpu or current not in ranked
            or ranked.index(best) >= ranked.index(current) or installed(root, best)):
        return None
    return best


def fallback(root: Path, failed: str | None = None) -> str | None:
    """The model to try when `failed`, which the app picked, cannot start: the best installed one
    ranked below it, or None when nothing is left. Only ever downwards, so a later start cannot
    climb back to a model that failed before. Without `failed`: the best one of all."""
    below = PREFERENCE[PREFERENCE.index(failed) + 1:] if failed in PREFERENCE else PREFERENCE
    return next((model_id for model_id in below if installed(root, model_id) and usable(model_id)), None)
