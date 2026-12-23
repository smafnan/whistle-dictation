"""CPU inference for NVIDIA Parakeet ONNX exports through onnx-asr (provisioned by models.py).

Parakeet accepts neither a language hint nor a vocabulary prompt. Multilingual v3
detects the language itself, and personal dictionary words are applied after
recognition by near-miss correction (see correction.py).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import vad

SAMPLE_RATE = 16000


class ParakeetRecognizer:
    supports_translation = False

    def __init__(self, directory: Path, onnx_name: str):
        import onnx_asr

        # A local directory makes onnx-asr resolve files offline; it never downloads.
        self.model = onnx_asr.load_model(onnx_name, directory, quantization="int8",
                                         providers=["CPUExecutionProvider"])

    def transcribe(self, samples, *, language: str | None, keywords: list[str],
                   task: str = "transcribe") -> dict:
        # language, keywords and task are accepted for interface parity and unused.
        # Parakeet has no voice-activity filter of its own; decode voiced spans only.
        speech = vad.speech_only(np.asarray(samples, dtype=np.float32))
        if speech is None:
            return {"text": ""}
        text = self.model.recognize(speech, sample_rate=SAMPLE_RATE)
        return {"text": text.strip() if isinstance(text, str) else ""}
