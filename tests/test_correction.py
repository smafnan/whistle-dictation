"""Vocabulary near-miss correction and filler removal (Handy-compatible behaviour)."""
from __future__ import annotations

from pathlib import Path

import pytest

from whistle_dictation import correction
from whistle_dictation.correction import apply_vocabulary, remove_fillers

REFERENCE = (Path(__file__).parent / "fixtures" / "synthetic-reference.txt").read_text(encoding="utf-8").strip()


@pytest.mark.parametrize("word,code", [("Robert", "R163"), ("Rupert", "R163"), ("Ashcraft", "A261"),
                                       ("Tymczak", "T522"), ("Pfister", "P236"), ("Honeyman", "H555")])
def test_soundex_matches_reference_codes(word, code):
    assert correction._soundex(word) == code


def test_levenshtein_distances():
    assert correction._levenshtein("kitten", "sitting") == 3
    assert correction._levenshtein("", "abc") == 3
    assert correction._levenshtein("same", "same") == 0


def test_split_words_join_into_one_dictionary_entry():
    assert apply_vocabulary("we use charge bee for billing", ["ChargeBee"]) == "we use ChargeBee for billing"


def test_exact_match_takes_dictionary_spelling_and_keeps_punctuation():
    assert apply_vocabulary("deploy to kubernetes, then test.", ["Kubernetes"]) == "deploy to Kubernetes, then test."
    assert apply_vocabulary('"postgresql"', ["PostgreSQL"]) == '"PostgreSQL"'


def test_long_entry_does_not_swallow_the_preceding_word():
    # "to kubernetes" scores 0.167 against "kubernetes"; Handy's scan would drop "to".
    assert apply_vocabulary("deploy to kubernetes now", ["Kubernetes"]) == "deploy to Kubernetes now"
    assert apply_vocabulary("send it to post gres ql", ["PostgreSQL"]) == "send it to PostgreSQL"


def test_sentence_start_capital_is_preserved():
    assert apply_vocabulary("Kubernetis is ready", ["kubernetes"]) == "Kubernetes is ready"


def test_ampersand_entries_match_spoken_and():
    assert apply_vocabulary("call at and t today", ["AT&T"]) == "call AT&T today"


def test_spans_never_join_across_sentence_punctuation():
    assert apply_vocabulary("send the charge. Bee is here", ["ChargeBee"]) == "send the charge. Bee is here"


def test_realistic_dictionary_leaves_ordinary_dictation_unchanged():
    vocabulary = ["Whistle", "Parakeet", "Kubernetes", "PostgreSQL", "ChargeBee", "Zendesk", "Meetily"]
    assert apply_vocabulary(REFERENCE, vocabulary) == REFERENCE


def test_sound_alike_common_word_is_rewritten_as_documented():
    # Same behaviour as Handy: Soundex boosts "lift" (L130) to "Lyft" (L130).
    assert apply_vocabulary("we took a lift home", ["Lyft"]) == "we took a Lyft home"


def test_accented_entries_are_matched_through_folded_keys():
    assert apply_vocabulary("talk to Muller", ["Müller"]) == "talk to Müller"
    assert apply_vocabulary("wir fahren nach munchen", ["München"]) == "wir fahren nach München"
    assert apply_vocabulary("frag herrn mueller", ["Müller"]) == "frag herrn Müller"
    assert apply_vocabulary("die strasse ist lang", ["Straße"]) == "die Straße ist lang"


def test_entries_in_other_scripts_are_never_fuzzy_targets():
    assert apply_vocabulary("talk to Ivan", ["Иван"]) == "talk to Ivan"


def test_empty_or_unusable_vocabulary_is_a_no_op():
    assert apply_vocabulary("keep this text", []) == "keep this text"
    assert apply_vocabulary("keep this text", ["日本"]) == "keep this text"


def test_universal_fillers_are_removed_for_any_language():
    assert remove_fillers("I think uh we should hmm go", None) == "I think we should go"


def test_language_gated_fillers_need_the_matching_language():
    assert remove_fillers("so um we go", "en") == "so we go"
    assert remove_fillers("Wir treffen uns um zehn Uhr", "de") == "Wir treffen uns um zehn Uhr"
    assert remove_fillers("so um we go", None) == "so um we go"
    assert remove_fillers("Also äh wir gehen", "de") == "Also wir gehen"


def test_sentence_opening_filler_hands_its_capital_on():
    assert remove_fillers("Um, so I think. Uh, next item.", "en") == "So I think. Next item."


def test_filler_with_comma_inside_sentence_keeps_preceding_comma():
    assert remove_fillers("I think, uh, we should go", "en") == "I think, we should go"


def test_three_or_more_repeats_collapse_but_real_doubles_stay():
    assert remove_fillers("I I I think that that is fine", "en") == "I think that that is fine"
    assert remove_fillers("call 1 1 1 now", "en") == "call 1 1 1 now"


def test_custom_fillers_are_added_to_the_built_in_lists():
    assert remove_fillers("so basically you know it works", "en", ["basically", "you know"]) == "so it works"
    assert remove_fillers("uh it works", "en", ["basically"]) == "it works"


def test_regional_language_codes_select_the_base_language_list():
    assert remove_fillers("so um we go", "en-US") == "so we go"
