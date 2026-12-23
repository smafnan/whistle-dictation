"""Local accuracy scoring; does not record audio or contact a service."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re
import unicodedata


@dataclass(frozen=True)
class WordErrors:
    reference_words: int
    hypothesis_words: int
    substitutions: int
    deletions: int
    insertions: int

    @property
    def errors(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    @property
    def word_error_rate(self) -> float | None:
        # A silent reference has no words: WER is undefined, not 0% or 100%.
        return self.errors / self.reference_words if self.reference_words else None

    def report(self) -> dict:
        return {**asdict(self), "errors": self.errors, "wer": self.word_error_rate}


def word_tokens(text: str) -> list[str]:
    """NFC, casefold, Unicode word tokens; punctuation and spacing ignored.

    This deliberately does not equate numbers with their spoken spelling, expand
    abbreviations, or hide incorrect names behind domain-specific normalizers.
    """
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


def score_words(reference: str, hypothesis: str) -> WordErrors:
    expected, actual = word_tokens(reference), word_tokens(hypothesis)
    # Entries contain edit cost, substitutions, deletions, insertions. Stable tie
    # breaking prefers substitutions, then deletions, then insertions.
    previous = [(index, 0, 0, index) for index in range(len(actual) + 1)]
    for row, left in enumerate(expected, 1):
        current = [(row, 0, row, 0)]
        for column, right in enumerate(actual, 1):
            diagonal = previous[column - 1]
            mismatch = int(left != right)
            substitution = (diagonal[0] + mismatch, diagonal[1] + mismatch,
                            diagonal[2], diagonal[3])
            above, before = previous[column], current[-1]
            deletion = (above[0] + 1, above[1], above[2] + 1, above[3])
            insertion = (before[0] + 1, before[1], before[2], before[3] + 1)
            current.append(min((substitution, deletion, insertion), key=lambda item: item[0]))
        previous = current
    _, substitutions, deletions, insertions = previous[-1]
    return WordErrors(len(expected), len(actual), substitutions, deletions, insertions)


def summarize_cases(cases: list[dict]) -> dict:
    if not cases:
        raise ValueError("Supply at least one dictation example.")
    rows = []
    for case in cases:
        if not isinstance(case, dict) or not all(
            isinstance(case.get(name), str) for name in ("id", "reference", "hypothesis")
        ):
            raise ValueError("Each example requires string id, reference, and hypothesis fields.")
        score = score_words(case["reference"], case["hypothesis"])
        rows.append({"id": case["id"], **score.report(),
                     "verbatim_match": case["reference"] == case["hypothesis"]})
    totals = {name: sum(row[name] for row in rows) for name in
              ("reference_words", "hypothesis_words", "substitutions", "deletions", "insertions")}
    aggregate = WordErrors(**totals)
    return {"normalization": "NFC; casefold; Unicode word tokens; punctuation ignored",
            "cases": rows, "aggregate": aggregate.report(),
            "silence_hallucinations": sum(row["reference_words"] == 0 and
                                          row["hypothesis_words"] > 0 for row in rows),
            "verbatim_matches": sum(row["verbatim_match"] for row in rows)}


def summarize_accent_cases(cases: list[dict]) -> dict:
    """Score transcript pairs by broad accent group and recording condition.

    Speaker IDs are pseudonyms. Transcript content is never included in output.
    """
    if not cases:
        raise ValueError("Supply at least one dictation example.")
    allowed_accents = {"pakistani_english", "indian_english", "other_english"}
    groups: dict[tuple[str, str], list[dict]] = {}
    seen_ids: set[str] = set()
    for case in cases:
        if not isinstance(case, dict) or not all(
            isinstance(case.get(name), str)
            for name in ("id", "speaker", "accent", "condition", "reference", "hypothesis")
        ):
            raise ValueError("Each item requires string id, speaker, accent, condition, reference, and hypothesis fields.")
        if case["accent"] not in allowed_accents:
            raise ValueError(f"Accent must be one of: {', '.join(sorted(allowed_accents))}.")
        if not case["id"].strip() or not case["speaker"].strip() or not case["condition"].strip():
            raise ValueError("IDs, pseudonymous speaker labels, and conditions must be non-empty.")
        if case["id"] in seen_ids:
            raise ValueError(f"Duplicate example id: {case['id']}.")
        seen_ids.add(case["id"])
        groups.setdefault((case["accent"], case["condition"]), []).append(case)

    def report(rows: list[dict]) -> dict:
        counts = {name: 0 for name in
                  ("reference_words", "hypothesis_words", "substitutions", "deletions", "insertions")}
        for case in rows:
            score = score_words(case["reference"], case["hypothesis"])
            for name in counts:
                counts[name] += getattr(score, name)
        total = WordErrors(**counts)
        return {"recordings": len(rows), **total.report(),
                "speaker_count": len({case["speaker"] for case in rows})}

    breakdown = [
        {"accent": accent, "condition": condition, **report(rows)}
        for (accent, condition), rows in sorted(groups.items())
    ]
    all_rows = list(cases)
    by_accent = [
        {"accent": accent, **report([case for case in all_rows if case["accent"] == accent])}
        for accent in sorted({case["accent"] for case in all_rows})
    ]
    return {"normalization": "NFC; casefold; Unicode word tokens; punctuation ignored",
            "privacy": "Transcript content omitted; speaker labels are pseudonyms supplied by the user.",
            "by_accent": by_accent, "by_accent_and_condition": breakdown,
            "overall": report(all_rows)}
