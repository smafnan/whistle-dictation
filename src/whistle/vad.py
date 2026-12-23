"""Voice-activity filtering shared by recognizers that have none of their own.

Uses the Silero model bundled with faster-whisper (default options: 0.5 speech
threshold, 400 ms padding around each speech span, so word onsets and endings
are kept). Whisper Turbo applies the same filter internally through vad_filter.
"""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000
# Silence inserted between detected speech spans so separate words never fuse.
SPAN_GAP_SECONDS = 0.15


def speech_only(samples: np.ndarray) -> np.ndarray | None:
    """Keep only voiced 16 kHz spans joined by short gaps, or None when nothing is speech."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    samples = np.asarray(samples, dtype=np.float32)
    spans = get_speech_timestamps(samples, VadOptions(), sampling_rate=SAMPLE_RATE)
    if not spans:
        return None
    gap = np.zeros(int(SPAN_GAP_SECONDS * SAMPLE_RATE), dtype=np.float32)
    pieces: list[np.ndarray] = []
    for span in spans:
        if pieces:
            pieces.append(gap)
        pieces.append(samples[span["start"]:span["end"]])
    return np.concatenate(pieces)


class FilteredRecognizer:
    """Run a recognizer only on voiced audio (used for Whistle, which has no VAD)."""

    def __init__(self, model):
        self.model = model

    def transcribe(self, samples, *, language: str | None, keywords: list[str]) -> dict:
        speech = speech_only(samples)
        if speech is None:
            return {"text": ""}
        return self.model.transcribe(speech, language=language, keywords=keywords)
