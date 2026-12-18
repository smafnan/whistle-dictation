"""Time and score a GGUF speech model in transcribe.cpp, the engine the Handy app uses.

The companion of benchmark_engines.py for GGUF speech models, including ones this app
does not ship: the same manifests, the same scoring and the same timing rules (model
loaded once, one warm-up that is not timed, raw output). Unlike the app it hands the
raw audio to the engine, without the voice filter or the app's language decision.
transcribe-cpp is one of this app's dependencies, so it runs in the project's .venv:

    $env:PYTHONPATH = "src"
    .\\.venv\\Scripts\\python.exe scripts/benchmark_transcribe_cpp.py en.json de.json --model model.gguf --device gpu

Add --device cpu to run the model on the processor, or --auto-language to leave the
language to the model.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from whistle_dictation.evaluation import score_words


def decode(path: Path) -> np.ndarray:
    """Any audio file as mono 16 kHz float32, decoded the way the app's own benchmark does."""
    import av

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)
    pieces = []
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            pieces.extend(piece.to_ndarray().reshape(-1) for piece in resampler.resample(frame))
        pieces.extend(piece.to_ndarray().reshape(-1) for piece in resampler.resample(None))
    return np.concatenate(pieces).astype(np.float32) / 32768.0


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
    parser.add_argument("--model", required=True, type=Path, help="The .gguf file")
    parser.add_argument("--device", choices=("gpu", "cpu"), default="gpu")
    parser.add_argument("--auto-language", action="store_true", help="Leave the language to the model")
    parser.add_argument("--limit", type=int, help="Use only the first N clips of each manifest")
    parser.add_argument("--short-seconds", type=float, default=3.0, help="Also time clips cut to this length")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    import transcribe_cpp

    devices = transcribe_cpp.backends()
    device = next((item for item in devices if (item.kind == "cpu") == (args.device == "cpu")), None)
    if device is None:
        parser.error(f"transcribe.cpp found no {args.device} device here")
    started = time.perf_counter()
    with transcribe_cpp.Model(args.model, device=device) as model, model.session() as session:
        report = {"model": args.model.name, "engine": f"transcribe.cpp {transcribe_cpp.__version__}",
                  "device": device.description, "mode": "automatic language" if args.auto_language else "language given",
                  "load_seconds": round(time.perf_counter() - started, 2), "sets": {}}

        def run(samples: np.ndarray, clip: dict):
            return session.run(samples, language=None if args.auto_language else clip.get("language") or None)

        for manifest in args.manifests:
            clips = json.loads(manifest.read_text(encoding="utf-8"))[:args.limit]
            for clip in clips:
                clip["samples"] = decode(manifest.parent / clip["audio"])
            run(clips[0]["samples"], clips[0])  # warm-up, not timed
            errors = words = language_hits = language_known = 0
            seconds: list[float] = []
            for clip in clips:
                started = time.perf_counter()
                result = run(clip["samples"], clip)
                seconds.append(time.perf_counter() - started)
                score = score_words(clip["reference"], result.text)
                errors += score.errors
                words += score.reference_words
                heard = getattr(result, "language", None)
                if args.auto_language and clip.get("language") and heard:
                    language_known += 1
                    language_hits += str(heard).lower().startswith(clip["language"])
            short = []
            for clip in clips[:12]:
                piece = first_speech(clip["samples"], args.short_seconds)
                started = time.perf_counter()
                run(piece, clip)
                short.append(time.perf_counter() - started)
            audio_seconds = sum(len(clip["samples"]) for clip in clips) / 16000
            entry = {"clips": len(clips), "audio_seconds": round(audio_seconds, 1),
                     "word_errors": errors, "reference_words": words,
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
