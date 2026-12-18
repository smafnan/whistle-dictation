"""Time and score one offline recognizer on recordings you chose.

Each manifest is a JSON list of {"id", "audio", "reference", "language"}; "audio" is any
file FFmpeg can decode (relative paths resolve from the manifest's folder). The
recognizer is loaded once, warmed up, and then every clip is transcribed with the raw
recognizer output, before vocabulary correction or formatting. The report holds
numbers only: word error rate, how long each clip took (median and 95th percentile),
and how often the spoken language was recognised. Run one recognizer per process so
models never share memory, and keep the computer idle while it runs.

    python scripts/benchmark_engines.py en.json de.json --recognizer turbo_gpu --output report.json
    python scripts/benchmark_engines.py en.json de.json --recognizer turbo_gpu --spoken en de
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from whistle_dictation import models
from whistle_dictation.config import Settings
from whistle_dictation.engine import recognize_detailed
from whistle_dictation.evaluation import score_words


def read_clips(manifest: Path, limit: int | None) -> list[dict]:
    from faster_whisper.audio import decode_audio

    entries = json.loads(manifest.read_text(encoding="utf-8"))[:limit]
    return [{**entry, "samples": np.asarray(decode_audio(str(manifest.parent / entry["audio"]), sampling_rate=16000),
                                            dtype=np.float32)} for entry in entries]


def first_speech(samples: np.ndarray, seconds: float) -> np.ndarray:
    """The first `seconds` of speech, skipping leading near-silence, like a short dictation."""
    loud = np.abs(samples) > 0.02
    start = int(np.argmax(loud)) if loud.any() else 0
    return samples[start:start + int(seconds * 16000)]


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("manifests", nargs="+", type=Path)
    parser.add_argument("--recognizer", required=True, choices=sorted(models.CATALOG))
    parser.add_argument("--spoken", nargs="+", metavar="CODE",
                        help="Leave the language to the recognizer, limited to these (as with several ticked)")
    parser.add_argument("--limit", type=int, help="Use only the first N clips of each manifest")
    parser.add_argument("--short-seconds", type=float, default=3.0, help="Also time clips cut to this length")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    started = time.perf_counter()
    model = models.load(args.root, args.recognizer)
    report = {"recognizer": args.recognizer, "label": models.get(args.recognizer).label,
              "mode": "automatic language" if args.spoken else "language given",
              "load_seconds": round(time.perf_counter() - started, 2), "sets": {}}
    for manifest in args.manifests:
        clips = read_clips(manifest, args.limit)

        def settings_for(clip: dict) -> Settings:
            if args.spoken:
                return Settings(language=None, spoken_languages=list(args.spoken))
            return Settings(language=clip.get("language") or None)

        recognize_detailed(model, clips[0]["samples"], settings_for(clips[0]))  # warm-up, not timed
        errors = words = language_hits = language_known = 0
        seconds: list[float] = []
        for clip in clips:
            started = time.perf_counter()
            result = recognize_detailed(model, clip["samples"], settings_for(clip))
            seconds.append(time.perf_counter() - started)
            score = score_words(clip["reference"], result["text"])
            errors += score.errors
            words += score.reference_words
            if args.spoken and clip.get("language") and result.get("language"):
                language_known += 1
                language_hits += result["language"] == clip["language"]
        short = []
        for clip in clips[:12]:
            piece = first_speech(clip["samples"], args.short_seconds)
            started = time.perf_counter()
            recognize_detailed(model, piece, settings_for(clip))
            short.append(time.perf_counter() - started)
        audio_seconds = sum(len(clip["samples"]) for clip in clips) / 16000
        entry = {"clips": len(clips), "audio_seconds": round(audio_seconds, 1),
                 "mean_clip_seconds": round(audio_seconds / len(clips), 1),
                 "word_error_rate": round(errors / max(1, words), 4),
                 "median_seconds": round(statistics.median(seconds), 3),
                 "p95_seconds": round(percentile(seconds, 0.95), 3),
                 "times_faster_than_speech": round(audio_seconds / sum(seconds), 1),
                 "short_clip_median_seconds": round(statistics.median(short), 3)}
        if language_known:
            entry["language_recognised"] = f"{language_hits}/{language_known}"
        report["sets"][manifest.stem.removesuffix("_manifest")] = entry
        print(manifest.stem, entry, file=sys.stderr, flush=True)
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
