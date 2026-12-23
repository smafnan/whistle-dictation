"""Whisper through OpenVINO GenAI on an Intel GPU (model files provisioned by models.py).

On an Intel Arc integrated GPU this runs Whisper large-v3-turbo in about 0.3 s per
utterance, against roughly 6 s on the CPU, with the same accuracy. The model
reports the language it heard, so one shortcut serves several languages.

Privacy: OpenVINO's Python package pulls in a telemetry helper for its model
conversion tool. This app never converts models, and it blocks that import before
loading OpenVINO, so the package's own no-op stub is used and no telemetry code runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from . import vad
from .language import style_prompt, text_language


def _openvino():
    sys.modules.setdefault("openvino_telemetry", None)  # import then fails: OpenVINO uses its stub
    import openvino
    import openvino_genai

    return openvino, openvino_genai


def intel_gpu_name() -> str | None:
    """The GPU OpenVINO would use, or None when there is none (or OpenVINO is missing)."""
    try:
        openvino, _ = _openvino()
        core = openvino.Core()
        if not any(device.startswith("GPU") for device in core.available_devices):
            return None
        return str(core.get_property("GPU", "FULL_DEVICE_NAME"))
    except Exception:
        return None


class OpenVinoWhisperRecognizer:
    supports_translation = False  # large-v3-turbo was not trained for translation
    accepts_candidates = True

    def __init__(self, directory: Path, cache_directory: Path, device: str = "GPU"):
        openvino, genai = _openvino()
        if not any(name.startswith(device) for name in openvino.Core().available_devices):
            from .models import cpu_models

            raise RuntimeError("This model needs an Intel GPU, which OpenVINO did not find on this computer. "
                               f"Choose {cpu_models()} under Settings → General → Speech model.")
        cache_directory.mkdir(parents=True, exist_ok=True)
        # The compiled-model cache cuts later loads from about 5 s to about 1 s.
        self.pipe = genai.WhisperPipeline(str(directory), device, CACHE_DIR=str(cache_directory))
        # The first inference on a GPU is several times slower; spend it here, during
        # loading, so the user's first dictation is already fast.
        self.pipe.generate(np.zeros(16000, dtype=np.float32), language="<|en|>", task="transcribe")
        vad.speech_only(np.zeros(16000, dtype=np.float32))  # loads the voice-activity model too

    def transcribe(self, samples, *, language: str | None, keywords: list[str],
                   task: str = "transcribe", candidates: list[str] | None = None) -> dict:
        # Whisper invents words for silence ("you", "thank you"), so decode voiced audio only.
        speech = vad.speech_only(np.asarray(samples, dtype=np.float32))
        if speech is None:
            return {"text": ""}
        spoken = [language] if language else list(candidates or [])
        options = {"task": "transcribe", "initial_prompt": style_prompt(spoken, keywords)}
        if language:
            options["language"] = f"<|{language}|>"
        result = self.pipe.generate(speech, **options)
        detected = getattr(result, "language", None) or language
        if language is None and candidates and detected not in candidates:
            # Heard as a language the user does not speak: decode again in one of theirs.
            forced = text_language(str(result), candidates) or candidates[0]
            result = self.pipe.generate(speech, language=f"<|{forced}|>", **options)
            detected = forced
        return {"text": str(result).strip(), "language": detected}
