"""Text-based choice between the languages a user speaks."""
import pytest

from whistle_dictation.language import choose_language, text_language


@pytest.mark.parametrize("text,expected", [
    ("Please send the report to the team before the meeting.", "en"),
    ("Bitte schick den Bericht vor dem Treffen an das Team.", "de"),
    ("Ich möchte gerne Geld auf mein Konto einzahlen", "de"),
    ("I would like to set up a joint account with my partner", "en"),
    ("Können Sie mir helfen?", "de"),
    ("What time is it?", "en"),
])
def test_english_and_german_are_told_apart(text, expected):
    assert text_language(text, ["en", "de"]) == expected


def test_no_evidence_or_a_tie_gives_no_answer():
    assert text_language("Kubernetes PostgreSQL", ["en", "de"]) is None
    assert text_language("", ["en", "de"]) is None
    assert text_language("123 456", ["en", "de"]) is None


def test_single_candidate_needs_no_evidence_and_unknown_codes_are_ignored():
    assert text_language("anything", ["de"]) == "de"
    assert text_language("the report", ["xx"]) is None
    assert text_language("the report", ["xx", "en"]) == "en"


def test_three_way_choice_uses_distinctive_words():
    assert text_language("Je voudrais ouvrir un compte avec mon partenaire", ["en", "de", "fr"]) == "fr"


def test_language_choice_prefers_hint_then_recognizer_then_text_then_first():
    spoken = ["en", "de"]
    assert choose_language("de", "the report", spoken, "en") == "en"       # fixed language wins
    assert choose_language("de", "the report", spoken, None) == "de"       # recognizer said German
    assert choose_language("nl", "wir gehen nach Hause", spoken, None) == "de"  # recognizer outside the set
    assert choose_language(None, "send the report", spoken, None) == "en"  # Parakeet: text decides
    assert choose_language(None, "Kubernetes", spoken, None) == "en"        # no evidence: first spoken
    assert choose_language("en-US", "hello", spoken, None) == "en"
