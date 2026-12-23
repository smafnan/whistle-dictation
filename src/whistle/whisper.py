"""CPU INT8 inference for CTranslate2 Whisper checkpoints (provisioned by models.py)."""
from __future__ import annotations

import os
from pathlib import Path


class WhisperRecognizer:
    beam_size = 5
    accepts_candidates = True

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
                   task: str = "transcribe", candidates: list[str] | None = None) -> dict:
        options = {"language": language, "beam_size": self.beam_size, "vad_filter": True,
                   "condition_on_previous_text": True}
        if task == "translate" and self.supports_translation:
            options["task"] = "translate"
        if keywords:
            # Whisper accepts a short text prompt; cap it to avoid displacing the audio.
            options["initial_prompt"] = ("Vocabulary: " + ", ".join(keywords))[:240]
        segments, info = self.model.transcribe(samples, **options)
        detected = getattr(info, "language", None)
        if language is None and candidates and detected not in candidates:
            # Whisper picked a language the user does not speak (Dutch for German, say):
            # decode again in the most probable of their languages.
            ranked = dict(getattr(info, "all_language_probs", None) or [])
            options["language"] = max(candidates, key=lambda code: ranked.get(code, 0.0))
            segments, info = self.model.transcribe(samples, **options)
        text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        language = "en" if options.get("task") == "translate" else getattr(info, "language", None)
        return {"text": text, "language": language}
