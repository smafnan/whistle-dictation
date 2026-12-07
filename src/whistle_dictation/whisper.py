"""CPU INT8 inference for CTranslate2 Whisper checkpoints (provisioned by models.py)."""
from __future__ import annotations

import os
from pathlib import Path


class WhisperRecognizer:
    beam_size = 5

    def __init__(self, directory: Path, *, translate: bool = False):
        from faster_whisper import WhisperModel

        # large-v3-turbo was not trained for translation, so only models marked as
        # translation-capable in the catalog offer it.
        self.supports_translation = translate
        self.model = WhisperModel(
            str(directory), device="cpu", compute_type="int8",
            cpu_threads=max(1, min(8, os.cpu_count() or 1)), num_workers=1,
        )

    def transcribe(self, samples, *, language: str | None, keywords: list[str],
                   task: str = "transcribe") -> dict:
        options = {"language": language, "beam_size": self.beam_size, "vad_filter": True,
                   "condition_on_previous_text": True}
        if task == "translate" and self.supports_translation:
            options["task"] = "translate"
        if keywords:
            # Whisper accepts a short text prompt; cap it to avoid displacing the audio.
            options["initial_prompt"] = ("Vocabulary: " + ", ".join(keywords))[:240]
        segments, info = self.model.transcribe(samples, **options)
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        language = "en" if options.get("task") == "translate" else getattr(info, "language", None)
        return {"text": text, "language": language}
