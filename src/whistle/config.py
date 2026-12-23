"""Validated, atomically written settings. Audio and transcripts are never saved here."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .models import CATALOG

LANGUAGES = {"en", "de", "fr", "es", "it", "nl", "pl"}
RECOGNIZERS = set(CATALOG)
# hold_or_toggle: a press held for HOLD_THRESHOLD_SECONDS or longer stops on release;
# a shorter tap keeps recording until the next press.
# hold_or_double_tap: hold to talk; a double tap locks hands-free until the next press;
# a lone tap is discarded with a hint. hold_or_toggle: a tap keeps recording instead.
SHORTCUT_MODES = {"hold_or_double_tap", "hold_or_toggle", "toggle", "push_to_talk"}
HOLD_THRESHOLD_SECONDS = 0.3
DOUBLE_TAP_SECONDS = 0.45  # after a tap is released, how long a second press still counts
SOUND_THEMES = {"chime", "pop", "soft", "custom"}
OVERLAY_POSITIONS = {"caret", "bottom", "top", "off"}  # caret: beside the text cursor when it is known
THEMES = {"system", "light", "dark"}
DESIGNS = {"chrome", "departures", "terminal", "sand"}  # designs/ has one module for each
# type: simulated typing, never the clipboard. paste*: clipboard plus a paste keystroke, then the
# clipboard is restored. copy: the text is only placed on the clipboard for you to paste.
INSERT_METHODS = {"type", "paste", "paste_shift_insert", "paste_ctrl_shift_v", "copy"}
AUTO_SUBMIT = {"off", "enter", "ctrl_enter"}
AI_MODES = {"off", "shortcut", "always"}
UNLOAD_MINUTES = {0, 2, 5, 10, 15, 60}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    hotkey: str = "RightCtrl"
    shortcut_mode: str = "hold_or_double_tap"
    language: str | None = "en"
    # The languages you dictate in. With one, `language` names it; with several,
    # `language` is None and each dictation is matched to one of them automatically.
    spoken_languages: list[str] = field(default_factory=lambda: ["en"])
    recognizer: str = "turbo"
    translate_to_english: bool = False
    microphone: int | None = None
    max_record_seconds: int = 300
    cleanup: bool = True
    terminal_punctuation: bool = False
    trailing_space: bool = True
    fuzzy_vocabulary: bool = True
    remove_fillers: bool = True
    audio_feedback: bool = False
    sound_theme: str = "chime"
    sound_volume: int = 60
    overlay: str = "bottom"
    theme: str = "dark"  # "dark", "light", or "system" to follow Windows; for the designs that have both
    design: str = "sand"  # how the window, the pill and the tray icon look
    onboarded: bool = False  # the first-run guide has been finished or skipped
    # The app picked the speech model on first start and it has not run on this computer yet;
    # until it has, a model that cannot load here is replaced by the next best one.
    automatic_model: bool = False
    cancel_with_escape: bool = True
    custom_filler_words: list[str] = field(default_factory=list)
    history_size: int = 5
    keep_history: bool = False
    insert_method: str = "type"
    auto_submit: str = "off"
    paste_last_hotkey: str = "Alt+Shift+Z"  # writes the last dictation again; "" turns it off
    ai_cleanup: str = "off"
    ai_hotkey: str = "Ctrl+Alt+Shift+Enter"
    ai_base_url: str = "http://localhost:11434/v1"
    ai_model: str = ""
    ai_api_key_env: str = ""
    ai_prompt: str = ""
    ai_timeout_seconds: int = 30
    rewrite_command: str = ""
    unload_after_minutes: int = 0
    mute_while_recording: bool = False
    keep_microphone_open: bool = False
    # Hands-free: a pause this long ends an utterance, which is then inserted while the
    # microphone keeps listening; after this much silence hands-free ends by itself.
    handsfree_pause_ms: int = 900
    handsfree_idle_seconds: int = 60
    keywords: list[str] = field(default_factory=list)
    replacements: dict[str, str] = field(default_factory=dict)
    inference_timeout_seconds: int = 300

    def validate(self) -> Settings:
        from .keyhook import canonical_shortcut
        from .win32 import NativeError

        try:
            canonical_shortcut(self.hotkey)
        except (NativeError, ValueError, TypeError, AttributeError) as exc:
            raise ConfigError(str(exc)) from exc
        if self.shortcut_mode not in SHORTCUT_MODES:
            raise ConfigError("Choose a listed shortcut behaviour.")
        if self.language is not None and self.language not in LANGUAGES:
            raise ConfigError("Choose a supported language or automatic detection.")
        if (not isinstance(self.spoken_languages, list) or not self.spoken_languages
                or len(set(self.spoken_languages)) != len(self.spoken_languages)
                or any(code not in LANGUAGES for code in self.spoken_languages)):
            raise ConfigError("Choose at least one supported language that you speak.")
        if self.recognizer not in RECOGNIZERS:
            raise ConfigError("Choose one of the listed speech models.")
        if self.microphone is not None and (type(self.microphone) is not int or self.microphone < 0):
            raise ConfigError("Microphone must be an input device index or null.")
        if type(self.max_record_seconds) is not int or not 10 <= self.max_record_seconds <= 900:
            raise ConfigError("Maximum recording time must be 10–900 seconds.")
        if type(self.inference_timeout_seconds) is not int or not 15 <= self.inference_timeout_seconds <= 600:
            raise ConfigError("Inference timeout must be 15–600 seconds.")
        for name in ("cleanup", "terminal_punctuation", "trailing_space", "fuzzy_vocabulary",
                     "remove_fillers", "audio_feedback", "cancel_with_escape", "translate_to_english",
                     "keep_history", "mute_while_recording", "keep_microphone_open", "onboarded",
                     "automatic_model"):
            if type(getattr(self, name)) is not bool:
                raise ConfigError(f"{name} must be true or false.")
        if self.sound_theme not in SOUND_THEMES:
            raise ConfigError("Choose the chime, pop, soft or custom sound theme.")
        if type(self.sound_volume) is not int or not 0 <= self.sound_volume <= 100:
            raise ConfigError("Sound volume must be 0–100.")
        if self.insert_method not in INSERT_METHODS:
            raise ConfigError("Choose typing, a paste shortcut or copy-only to insert text.")
        if not isinstance(self.paste_last_hotkey, str):
            raise ConfigError("The paste-last shortcut must be text.")
        if self.paste_last_hotkey.strip():
            try:
                paste_last = canonical_shortcut(self.paste_last_hotkey)
            except (NativeError, ValueError, TypeError, AttributeError) as exc:
                raise ConfigError(f"Paste-last shortcut: {exc}") from exc
            if paste_last == canonical_shortcut(self.hotkey):
                raise ConfigError("The paste-last shortcut must differ from the dictation shortcut.")
        if self.auto_submit not in AUTO_SUBMIT:
            raise ConfigError("Auto-submit must be off, Enter or Ctrl+Enter.")
        if self.ai_cleanup not in AI_MODES:
            raise ConfigError("AI clean-up must be off, on a shortcut, or always.")
        try:
            ai_hotkey = canonical_shortcut(self.ai_hotkey)
        except (NativeError, ValueError, TypeError, AttributeError) as exc:
            raise ConfigError(f"AI shortcut: {exc}") from exc
        if self.ai_cleanup == "shortcut" and ai_hotkey == canonical_shortcut(self.hotkey):
            raise ConfigError("The AI shortcut must differ from the dictation shortcut.")
        if (not isinstance(self.ai_base_url, str) or len(self.ai_base_url) > 300
                or not re.match(r"^https?://[^\s/]+", self.ai_base_url)):
            raise ConfigError("The AI address must start with http:// or https://.")
        for name, limit in (("ai_model", 200), ("ai_prompt", 4000), ("rewrite_command", 1000)):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) > limit or (
                    name != "ai_prompt" and any(ord(c) < 32 for c in value)):
                raise ConfigError(f"{name} must be text of at most {limit} characters.")
        if self.ai_cleanup != "off" and not self.ai_model.strip():
            raise ConfigError("Choose an AI model before turning AI clean-up on.")
        if not isinstance(self.ai_api_key_env, str) or (
                self.ai_api_key_env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", self.ai_api_key_env)):
            raise ConfigError("Enter the name of an environment variable, not the key itself.")
        if type(self.ai_timeout_seconds) is not int or not 5 <= self.ai_timeout_seconds <= 120:
            raise ConfigError("AI timeout must be 5–120 seconds.")
        if type(self.unload_after_minutes) is not int or self.unload_after_minutes not in UNLOAD_MINUTES:
            raise ConfigError("Unload the model after 0 (never), 2, 5, 10, 15 or 60 idle minutes.")
        if type(self.handsfree_pause_ms) is not int or not 400 <= self.handsfree_pause_ms <= 3000:
            raise ConfigError("The hands-free pause must be 400–3000 milliseconds.")
        if type(self.handsfree_idle_seconds) is not int or not (
                self.handsfree_idle_seconds == 0 or 10 <= self.handsfree_idle_seconds <= 3600):
            raise ConfigError("Hands-free must end after 10–3600 silent seconds, or 0 for never.")
        if type(self.history_size) is not int or not 0 <= self.history_size <= 50:
            raise ConfigError("History must keep 0–50 dictations.")
        if self.overlay not in OVERLAY_POSITIONS:
            raise ConfigError("Choose where the recording overlay appears, or hide it.")
        if self.theme not in THEMES:
            raise ConfigError("Choose the system, light or dark appearance.")
        if self.design not in DESIGNS:
            raise ConfigError("Choose one of the listed designs.")
        if not isinstance(self.custom_filler_words, list) or len(self.custom_filler_words) > 64:
            raise ConfigError("Use at most 64 custom filler words.")
        if any(not isinstance(word, str) or not word.strip() or len(word) > 40
               or any(ord(char) < 32 for char in word) for word in self.custom_filler_words):
            raise ConfigError("Custom filler words must be single lines of up to 40 characters.")
        if not isinstance(self.keywords, list) or len(self.keywords) > 128:
            raise ConfigError("Use at most 128 dictionary phrases.")
        if any(not isinstance(word, str) or not word.strip() or len(word) > 120 or
               any(ord(char) < 32 for char in word) for word in self.keywords):
            raise ConfigError("Dictionary phrases must be non-empty single lines, up to 120 characters.")
        if not isinstance(self.replacements, dict) or len(self.replacements) > 128:
            raise ConfigError("Use at most 128 replacements.")
        for source, target in self.replacements.items():
            if (not isinstance(source, str) or not isinstance(target, str) or not source.strip()
                    or len(source) > 120 or len(target) > 500
                    or any(ord(c) < 32 for c in source + target)):
                raise ConfigError("Replacements must be single-line text with a non-empty source.")
        return self


def load_settings(path: Path) -> Settings:
    if not path.exists():
        return Settings()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ConfigError("Settings must be a JSON object.")
        unknown = value.keys() - Settings.__dataclass_fields__.keys()
        if unknown:
            raise ConfigError(f"Unknown settings: {', '.join(sorted(unknown))}")
        return Settings(**value).validate()
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError) as exc:
        raise ConfigError(f"Could not read settings: {exc}") from exc


def save_settings(path: Path, settings: Settings) -> None:
    settings.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(asdict(settings), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
