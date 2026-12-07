"""Compare offline recognizers on WAV recordings you chose, using raw recognizer output.

Input is a JSON list of {"id", "audio", "reference"} where "audio" is a mono 16-bit PCM
WAV path (relative paths resolve from the manifest's folder). Each recognizer is
loaded once and warmed up on the first clip before timing. Scores use the raw text
before vocabulary correction, filler removal or formatting, so clean-up cannot hide
recognition errors. The report contains IDs and metrics only; pass --show-text to
print transcripts to the console. Nothing is uploaded and no microphone is opened.

    python scripts/compare_recognizers.py .cache/bench/manifest.json \
        --recognizers parakeet turbo turbo-beam1 --output .cache/bench/report.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np

from whistle_dictation.audio import CapturedAudio, to_16khz
from whistle_dictation.config import Settings
from whistle_dictation.engine import load_recognizer, recognize_samples
from whistle_dictation.evaluation import score_words, summarize_cases
from whistle_dictation.models import CATALOG

# Each catalog model, plus Turbo with greedy decoding for latency comparisons.
VARIANTS = {**{model_id: (model_id, None) for model_id in CATALOG}, "turbo-beam1": ("turbo", 1)}


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as source:
        if source.getsampwidth() != 2 or source.getnchannels() != 1:
            raise ValueError(f"{path.name}: use mono 16-bit PCM WAV.")
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
        return to_16khz(CapturedAudio(samples.astype(np.float32) / 32768, source.getframerate()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--recognizers", nargs="+", default=["parakeet", "turbo"], choices=sorted(VARIANTS))
    parser.add_argument("--language", default="en", help="Language hint for recognizers that accept one")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--show-text", action="store_true")
    args = parser.parse_args(argv)

    entries = json.loads(args.manifest.read_text(encoding="utf-8"))
    clips = [(entry["id"], entry["reference"], read_wav(args.manifest.parent / entry["audio"]))
             for entry in entries]
    settings = Settings(language=args.language or None)
    report = {"clips": len(clips), "audio_seconds": round(sum(len(a) for *_, a in clips) / 16000, 1),
              "recognizers": {}}
    for name in args.recognizers:
        recognizer, beam = VARIANTS[name]
        started = time.perf_counter()
        model = load_recognizer(args.root, recognizer)
        load_seconds = time.perf_counter() - started
        if beam is not None:
            model.beam_size = beam
        recognize_samples(model, clips[0][2], settings)  # warm-up, not timed
        cases, timings = [], []
        for clip_id, reference, samples in clips:
            started = time.perf_counter()
            text, _ = recognize_samples(model, samples, settings)
            elapsed = time.perf_counter() - started
            errors = score_words(reference, text)
            timings.append({"id": clip_id, "audio_seconds": round(len(samples) / 16000, 2),
                            "seconds": round(elapsed, 2), "word_error_rate": errors.word_error_rate})
            cases.append({"id": clip_id, "reference": reference, "hypothesis": text})
            if args.show_text:
                print(f"[{name}] {clip_id}: {text}", file=sys.stderr)
        aggregate = summarize_cases(cases)["aggregate"]
        report["recognizers"][name] = {
            "load_seconds": round(load_seconds, 2),
            "total_seconds": round(sum(item["seconds"] for item in timings), 2),
            "word_error_rate": aggregate["wer"],
            "substitutions": aggregate["substitutions"], "deletions": aggregate["deletions"],
            "insertions": aggregate["insertions"], "per_clip": timings}
        del model
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
