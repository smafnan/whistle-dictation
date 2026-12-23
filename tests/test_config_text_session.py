from dataclasses import replace
import json
import unicodedata

import pytest

from whistle import config
from whistle.config import ConfigError, Settings, load_settings, save_settings
from whistle.session import Session, State
from whistle.text import format_transcript


def test_settings_unicode_roundtrip_and_missing_defaults(tmp_path):
    path = tmp_path / "settings.json"
    assert load_settings(path) == Settings()
    settings = Settings(
        hotkey="Ctrl+Shift+F9", language="de", microphone=2,
        keywords=["München", "Cactus Needle"], replacements={"munich": "München"},
        terminal_punctuation=True,
    )
    save_settings(path, settings)
    assert load_settings(path) == settings
    assert "München" in path.read_text(encoding="utf-8")
    assert not path.with_suffix(".json.tmp").exists()


@pytest.mark.parametrize("changes", [
    {"hotkey": "Ctrl+Alt+"},
    {"hotkey": None},
    {"language": "ur"},
    {"microphone": True},
    {"microphone": -1},
    {"max_record_seconds": 9},
    {"max_record_seconds": 901},
    {"max_record_seconds": True},
    {"inference_timeout_seconds": 14},
    {"inference_timeout_seconds": 601},
    {"cleanup": "yes"},
    {"terminal_punctuation": 1},
    {"trailing_space": None},
    {"automatic_model": "false"},
    {"keywords": "needle"},
    {"keywords": [" "]},
    {"keywords": ["line\nbreak"]},
    {"keywords": ["x" * 121]},
    {"keywords": ["x"] * 129},
    {"replacements": []},
    {"replacements": {"": "value"}},
    {"replacements": {"name": "value\tcommand"}},
])
def test_settings_reject_invalid_fields(changes):
    with pytest.raises(ConfigError):
        replace(Settings(), **changes).validate()


@pytest.mark.parametrize("contents", [
    "[]", "{broken", '{"unknown": 1}', '{"language": []}',
    '{"hotkey": "Win+Space"}',
])
def test_load_settings_wraps_malformed_user_configuration(tmp_path, contents):
    path = tmp_path / "settings.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(path)


def test_settings_atomic_replace_failure_preserves_previous_config(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    previous = Settings(language="de")
    save_settings(path, previous)

    def unavailable(*_):
        raise OSError("configuration is locked")

    with monkeypatch.context() as patch:
        patch.setattr(config.os, "replace", unavailable)
        with pytest.raises(OSError, match="locked"):
            save_settings(path, Settings(language="en"))
    assert load_settings(path) == previous
    assert not path.with_suffix(".json.tmp").exists()


def test_invalid_save_does_not_replace_existing_config(tmp_path):
    path = tmp_path / "settings.json"
    save_settings(path, Settings())
    previous = json.loads(path.read_text(encoding="utf-8"))
    with pytest.raises(ConfigError):
        save_settings(path, Settings(keywords=["unsafe\nphrase"]))
    assert json.loads(path.read_text(encoding="utf-8")) == previous


def test_formatting_preserves_names_and_conservatively_cleans_punctuation():
    assert format_transcript("  hello , iPhone and McDonald ! ", Settings()) == (
        "Hello, iPhone and McDonald!"
    )
    assert format_transcript("hello , iPhone", Settings(cleanup=False)) == "hello , iPhone"
    assert format_transcript("hello", Settings(terminal_punctuation=True)) == "Hello."
    assert format_transcript("hello?", Settings(terminal_punctuation=True)) == "Hello?"
    assert format_transcript(" \n\t ", Settings(terminal_punctuation=True)) == ""


def test_replacements_choose_longest_phrase_and_do_not_cascade():
    settings = Settings(
        cleanup=False,
        replacements={"cactus needle": "Needle 3", "needle": "Needle", "alpha": "beta",
                      "beta": "gamma", "C++": "C plus plus"},
    )
    assert format_transcript("CACTUS NEEDLE needle pinneedle alpha beta C++", settings) == (
        "Needle 3 Needle pinneedle beta gamma C plus plus"
    )


@pytest.mark.parametrize("text", ["Istanbul", "\u0130stanbul", "\u0131stanbul"])
def test_unicode_ignorecase_replacement_does_not_raise_keyerror(text):
    settings = Settings(cleanup=False, replacements={"istanbul": "Istanbul"})
    assert format_transcript(text, settings) == "Istanbul"


def test_control_characters_are_removed_before_and_after_replacements():
    settings = Settings(replacements={"sample": "hello\u202eworld\x00now"})
    result = format_transcript("\tsample\ntext\u202e\x00", settings)
    assert result == "Hello world now text"
    assert not any(unicodedata.category(char).startswith("C") for char in result)


def test_cancel_and_stale_response_cannot_complete_new_dictation():
    session = Session()
    session.ready()
    old_id = session.start(target="first field")
    session.process()
    session.reset()
    assert session.target is None
    assert not session.accepts(old_id)
    new_id = session.start(target="second field")
    session.process()
    assert new_id != old_id
    assert not session.complete(old_id)
    assert session.state == State.PROCESSING
    assert session.target == "second field"
    assert session.complete(new_id)
    assert session.state == State.READY
    assert not session.complete(new_id)


def test_state_machine_rejects_invalid_transitions_and_stays_closed():
    session = Session()
    with pytest.raises(RuntimeError, match="not ready"):
        session.start()
    with pytest.raises(RuntimeError, match="No recording"):
        session.process()
    session.ready()
    session.start("field")
    with pytest.raises(RuntimeError, match="not ready"):
        session.start()
    session.fail()
    assert session.state == State.ERROR
    assert session.request_id is None and session.target is None
    session.reset(reload=True)
    assert session.state == State.LOADING
    session.close()
    session.ready()
    session.fail()
    session.reset()
    assert session.state == State.CLOSED
    assert session.request_id is None and session.target is None


@pytest.mark.parametrize("changes", [
    {"shortcut_mode": "double_tap"},
    {"recognizer": "remote"},
    {"fuzzy_vocabulary": 1},
    {"remove_fillers": None},
    {"audio_feedback": "yes"},
])
def test_new_settings_are_validated(changes):
    with pytest.raises(ConfigError):
        replace(Settings(), **changes).validate()


def test_handy_style_defaults_and_parakeet_choice_round_trip(tmp_path):
    defaults = Settings()
    assert (defaults.shortcut_mode, defaults.fuzzy_vocabulary, defaults.remove_fillers,
            defaults.audio_feedback, defaults.recognizer) == ("hold_or_double_tap", True, True, False, "turbo")
    assert defaults.hotkey == "RightCtrl"
    path = tmp_path / "settings.json"
    settings = Settings(recognizer="parakeet", shortcut_mode="push_to_talk", audio_feedback=True)
    save_settings(path, settings)
    assert load_settings(path) == settings


def test_older_settings_files_load_with_new_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hotkey": "Ctrl+Alt+Space", "recognizer": "whistle"}), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.recognizer == "whistle" and loaded.shortcut_mode == "hold_or_double_tap"
    assert loaded.hotkey == "Ctrl+Alt+Space"  # an existing shortcut is kept
    assert loaded.design == "sand"  # a copy from before the designs keeps the look it had


def test_correction_runs_before_replacements_and_formatting():
    settings = Settings(keywords=["ChargeBee"], replacements={"ChargeBee": "Chargebee Inc."},
                        terminal_punctuation=True)
    assert format_transcript("um we use charge bee", settings) == "We use Chargebee Inc."


def test_correction_steps_can_be_switched_off():
    settings = Settings(keywords=["ChargeBee"], fuzzy_vocabulary=False, remove_fillers=False)
    assert format_transcript("um we use charge bee", settings) == "Um we use charge bee"


def test_cleanup_separates_currency_from_previous_word():
    assert format_transcript("the total is$420 and €5", Settings()) == "The total is $420 and €5"
    assert format_transcript("costs US$420 or für€5", Settings()) == "Costs US$420 or für €5"
    assert format_transcript("the total is$420", Settings(cleanup=False)) == "the total is$420"


@pytest.mark.parametrize("changes", [
    {"sound_theme": "loud"}, {"sound_volume": 101}, {"sound_volume": 5.5}, {"overlay": "left"},
    {"cancel_with_escape": "yes"}, {"custom_filler_words": ["line\nbreak"]},
    {"custom_filler_words": ["x" * 41]}, {"custom_filler_words": ["ok"] * 65},
])
def test_phase_one_settings_are_validated(changes):
    with pytest.raises(ConfigError):
        replace(Settings(), **changes).validate()


def test_detected_language_beats_the_setting_for_filler_removal():
    assert format_transcript("äh wir gehen", Settings(language="en"), language="de") == "Wir gehen"
    assert format_transcript("äh wir gehen", Settings(language="en")) == "Äh wir gehen"


@pytest.mark.parametrize("minutes", [1, 3, -5, 2.0, True])
def test_unload_minutes_must_be_a_listed_choice(minutes):
    with pytest.raises(ConfigError):
        replace(Settings(), unload_after_minutes=minutes).validate()


def test_sleeping_session_wakes_only_through_early_start_or_ready():
    session = Session()
    session.ready()
    session.sleep()
    assert session.state == State.SLEEPING
    with pytest.raises(RuntimeError, match="not ready"):
        session.start()
    session.start("field", early=True)
    assert session.state == State.RECORDING
    session.sleep()
    assert session.state == State.RECORDING



@pytest.mark.parametrize("spec,canonical", [("rightctrl", "RightCtrl"), ("Caps Lock", "CapsLock"), ("f8", "F8"),
                                            ("F23", "Copilot"), ("menu", "Menu"), ("ctrl+alt+space", "Ctrl+Alt+Space")])
def test_single_keys_and_chords_are_both_valid_shortcuts(spec, canonical):
    from whistle.keyhook import canonical_shortcut

    assert canonical_shortcut(spec) == canonical
    assert replace(Settings(), hotkey=spec).validate().hotkey == spec


@pytest.mark.parametrize("spec", ["Space", "A", "Escape", "LeftCtrl", "F25", ""])
def test_ordinary_keys_cannot_be_single_key_shortcuts(spec):
    with pytest.raises(ConfigError):
        replace(Settings(), hotkey=spec).validate()


@pytest.mark.parametrize("languages", [[], ["en", "en"], ["xx"], "en", None])
def test_spoken_languages_must_be_a_distinct_supported_list(languages):
    with pytest.raises(ConfigError):
        replace(Settings(), spoken_languages=languages).validate()


def test_bilingual_settings_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(language=None, spoken_languages=["de", "en"])
    save_settings(path, settings)
    assert load_settings(path) == settings


@pytest.mark.parametrize("changes", [{"handsfree_pause_ms": 100}, {"handsfree_pause_ms": 900.0},
                                     {"handsfree_idle_seconds": 5}, {"handsfree_idle_seconds": 4000}])
def test_hands_free_timings_are_validated(changes):
    with pytest.raises(ConfigError):
        replace(Settings(), **changes).validate()
    assert replace(Settings(), handsfree_idle_seconds=0).validate().handsfree_idle_seconds == 0
