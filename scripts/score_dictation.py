"""Score local human-corrected dictation examples without retaining their text."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from whistle_dictation.evaluation import summarize_accent_cases, summarize_cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("examples", type=Path, help="Local JSON list of id/reference/hypothesis objects")
    parser.add_argument("--output", type=Path, help="Optional metrics-only JSON; transcripts are excluded")
    parser.add_argument("--accent-groups", action="store_true",
                        help="Also report metrics by accent, recording condition, and speaker count")
    args = parser.parse_args()
    try:
        cases = json.loads(args.examples.read_text(encoding="utf-8"))
        if not isinstance(cases, list):
            raise ValueError("Examples must be a JSON list.")
        report = summarize_accent_cases(cases) if args.accent_groups else summarize_cases(cases)
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(payload, encoding="utf-8")
        print(payload, end="")
        return 0
    except (OSError, UnicodeError, ValueError) as exc:
        parser.exit(2, f"Accuracy scoring failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
