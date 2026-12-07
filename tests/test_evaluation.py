import pytest

from whistle_dictation.evaluation import score_words, summarize_accent_cases, summarize_cases


def test_scores_substitutions_deletions_and_insertions():
    assert score_words("a b c", "a x c y").report() == {
        "reference_words": 3, "hypothesis_words": 4, "substitutions": 1,
        "deletions": 0, "insertions": 1, "errors": 2, "wer": 2 / 3,
    }
    assert score_words("a b c", "a c").deletions == 1


def test_unicode_case_spacing_and_punctuation_normalization():
    assert score_words("München, CAFÉ!", "münchen cafe\u0301").errors == 0
    assert score_words("Meetily 20", "meeting 30").substitutions == 2


def test_silent_reference_does_not_report_a_defined_word_error_rate():
    assert score_words("", "invented words").word_error_rate is None
    assert score_words("", "invented words").insertions == 2
    assert score_words("", "").word_error_rate is None


def test_aggregate_is_word_weighted_and_keeps_silence_hallucinations_visible():
    report = summarize_cases([
        {"id": "short", "reference": "a", "hypothesis": "x"},
        {"id": "long", "reference": "a b c d", "hypothesis": "a b c d"},
        {"id": "silence", "reference": "", "hypothesis": "invented"},
    ])
    assert report["aggregate"]["wer"] == 2 / 5
    assert report["silence_hallucinations"] == 1
    assert report["verbatim_matches"] == 1
    assert "reference" not in report["cases"][0]
    assert "hypothesis" not in report["cases"][0]


@pytest.mark.parametrize("cases", [[], [None], [{}], [{"id": "x", "reference": 5, "hypothesis": "a"}]])
def test_invalid_examples_are_rejected(cases):
    with pytest.raises(ValueError):
        summarize_cases(cases)


def test_accent_summary_groups_by_accent_condition_and_speakers_without_text():
    cases = [
        {"id": "p-1", "speaker": "speaker-a", "accent": "pakistani_english",
         "condition": "headset", "reference": "Send the report", "hypothesis": "Send report"},
        {"id": "p-2", "speaker": "speaker-a", "accent": "pakistani_english",
         "condition": "laptop", "reference": "Open the file", "hypothesis": "Open a file"},
        {"id": "i-1", "speaker": "speaker-b", "accent": "indian_english",
         "condition": "headset", "reference": "Read the value", "hypothesis": "Read the value"},
    ]
    report = summarize_accent_cases(cases)
    assert [(row["accent"], row["recordings"]) for row in report["by_accent"]] == [
        ("indian_english", 1), ("pakistani_english", 2)]
    pakistani = next(row for row in report["by_accent"] if row["accent"] == "pakistani_english")
    assert pakistani["wer"] == 2 / 6
    assert {row["condition"] for row in report["by_accent_and_condition"]} == {"headset", "laptop"}
    assert "Send the report" not in str(report)


def test_accent_summary_rejects_duplicate_ids_and_unknown_groups():
    case = {"id": "same", "speaker": "s1", "accent": "pakistani_english",
            "condition": "quiet", "reference": "hello", "hypothesis": "hello"}
    with pytest.raises(ValueError, match="Duplicate"):
        summarize_accent_cases([case, case])
    with pytest.raises(ValueError, match="Accent"):
        summarize_accent_cases([{**case, "accent": "unknown"}])
