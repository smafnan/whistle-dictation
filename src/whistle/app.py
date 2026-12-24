"""Tray controller with explicit capture, inference, cancellation, and focus boundaries."""
from __future__ import annotations

import logging
import shutil
import threading
import time
from collections import deque
from uuid import uuid4
from dataclasses import replace
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .audio import MicrophoneRecorder
from .clipboard import PASTE_KEYS, RESTORE_DELAY_MS, paste_text, send_keys
from .config import DOUBLE_TAP_SECONDS, HOLD_THRESHOLD_SECONDS, load_settings, save_settings
from .engine import EngineService
from .feedback import play_cue
from . import models
from .history import History, HistoryEntry
from .keyhook import KeyHook, is_single_key
from .session import Session, State
from .stats import Stats
from .sidecar import SideRunner
from . import designs, theme
from .ui import (Indicator, MainWindow, ModelFetch, SelfTestDialog, SettingsDialog, VoiceCheckDialog,
                 pretty_key)
from . import system
from .postprocess import postprocess
from .win32 import (KEYEVENTF_KEYUP, GlobalHotkey, NativeError, capture_target, caret_position,
                    insert_text)

LOGGER = logging.getLogger("whistle")
# Target of a dictation that began where no text field could be identified: the
# field that has the keyboard when the text is ready is used instead.
LATER = "later"


def setup_logging(root: Path) -> None:
    directory = root / "data"
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / "app.log", maxBytes=256_000, backupCount=2,
                                 encoding="utf-8")
    # Never log transcripts, samples, dictionary entries or application/window titles.
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOGGER.handlers.clear()
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False


def mark_design_actions(actions: dict, current: str) -> None:
    """Show which design is in use: heavier words with "in use" at the right, and the checked state."""
    for name, action in actions.items():
        on = name == current
        action.setChecked(on)
        font = action.font()
        font.setBold(on)
        action.setFont(font)
        action.setText(designs.get(name).label + ("\tin use" if on else ""))


class TrayApplication(QObject):
    shortcut_pressed = Signal()
    shortcut_released = Signal(float)
    shortcut_aborted = Signal()
    cancel_pressed = Signal()
    ai_pressed = Signal()
    ai_released = Signal(float)
    paste_last_pressed = Signal()
    postprocessed = Signal(str, str, str)

    def __init__(self, application: QApplication, root: Path, *, hidden: bool = False,
                 engine=None, recorder_factory=MicrophoneRecorder, hotkey_override: str | None = None,
                 side_engine_factory=None, design_override: str | None = None,
                 fetch=None, automatic_download: bool = False):
        """`automatic_download` lets a new copy fetch models.AUTOMATIC by itself (see
        _begin_automatic). It is off unless the caller asks: a start test and the unit tests
        must never go online."""
        super().__init__()
        self.application = application
        self.root = root
        self.settings_path = root / "data" / "settings.json"
        first_run = not self.settings_path.exists()
        self.settings = load_settings(self.settings_path)
        # A model picked automatically that cannot load here (an untested GPU or driver, too
        # little graphics memory) is replaced by the next best one; see settings.automatic_model.
        self._failed_models: set[str] = set()
        if first_run:
            # No saved choice yet: start with the best model this computer can run.
            self.settings = replace(self.settings, recognizer=models.recommended(root), automatic_model=True)
        if hotkey_override:
            self.settings = replace(self.settings, hotkey=hotkey_override).validate()
        if design_override:
            self.settings = replace(self.settings, design=design_override).validate()
        self._wear()
        self.session = Session()
        self.engine = engine if engine is not None else EngineService(root)
        self.engine.recognizer = self.settings.recognizer
        self.recorder_factory = recorder_factory
        self.recorder = None
        self.record_settings = None
        self.overflow = False
        self._closed = False
        self._settings_open = False
        self._hotkey_error = None
        self._said = ""  # the sentence about now, as it was last given to set_status
        # Request started by the current shortcut press; only its own release may stop it.
        self._held_request = None
        self._clipped_seen = 0
        self._last_captured = None
        self._engine_ready = False
        self._muted_by_us = False
        self.standby = None  # always-open microphone, when enabled
        self._queued = None  # (request_id, audio, settings) waiting for the model to load
        self._last_activity = time.monotonic()
        self.history = History(self.settings.history_size, self._history_path(self.settings))
        self.history.load()
        self.side = SideRunner(root) if side_engine_factory is None else SideRunner(root, side_engine_factory)
        self.side.on_result = self._side_result
        self.side.on_job_done = self._side_done
        self.stats_path = root / "data" / "stats.json"
        self.stats = Stats.load(self.stats_path)
        self._key_probe = None  # the quick check listens to the dictation key while it is open
        # Model downloads the app runs itself, one at a time: shown in the window, in the tray menu
        # and on the Models tab of Settings, and ended when the app quits.
        self.fetch = fetch if fetch is not None else ModelFetch(root, self)
        self.fetch.finished.connect(self._fetch_finished)
        self.fetch.stopped.connect(self._fetch_stopped)
        self._fetch_use = False  # start using the model that is being fetched once it is here
        self._fetch_automatic = False  # the download that runs was started by the app itself
        self._fetch_switch: str | None = None  # a fetched model to start using when nothing is dictated
        self._fetch_seen = 0.0  # when the progress was last read from the disk
        # The download a new copy starts by itself. Its state has a file of its own, written on
        # the first start only: a copy that already has settings never starts one.
        self._auto_state = models.download_state(root) if automatic_download else None
        if automatic_download and first_run and self._auto_state is None:
            self._set_auto_state("pending")
        self._auto_due = self._auto_state == "pending"
        self.window = MainWindow()
        self.window.apply_settings(self.settings)
        self.window.show_stats(self.stats.summary())
        self.window.set_onboarding(not self.settings.onboarded)
        self.indicator = Indicator()
        self.indicator.activity.connect(self._pill_activity)  # the plate shows what the pill shows
        self.indicator.position = self.settings.overlay
        # Escape is registered only while a dictation can be cancelled (see _sync_cancel_key).
        self.cancel_hotkey = None
        self._tray_icons: dict[tuple[str, bool], object] = {}  # (design, recording) -> icon
        self.tray = QSystemTrayIcon(self._tray_icon(False), self)
        self.tray.setToolTip("Whistle")
        self.menu = QMenu()
        self.open_action = self.menu.addAction("Open Whistle")
        self.status_action = self.menu.addAction("Preparing engine…")
        self.fetch_action = self.menu.addAction("")  # which model is being downloaded, and how far
        self.fetch_action.setEnabled(False)
        self.fetch_stop_action = self.menu.addAction("Stop the download")
        self.fetch_stop_action.triggered.connect(lambda: self.fetch.stop())
        for action in (self.fetch_action, self.fetch_stop_action):
            action.setVisible(False)
        self.status_action.setEnabled(False)
        self.menu.addSeparator()
        self.cancel_action = self.menu.addAction("Cancel dictation")
        self.copy_action = self.menu.addAction("Copy last transcript")
        self.clear_action = self.menu.addAction("Clear transcript")
        self.settings_action = self.menu.addAction("Settings…")
        self.retry_action = self.menu.addAction("Retry engine")
        self.design_menu = QMenu("Design", self.menu)
        self.design_actions = {}
        choices = QActionGroup(self.design_menu)
        for design in designs.every():
            action = self.design_menu.addAction(QIcon(design.pixmap(32)), design.label)
            action.setCheckable(True)
            action.setToolTip(design.blurb)
            action.triggered.connect(lambda _checked=False, name=design.id: self.choose_design(name))
            choices.addAction(action)
            self.design_actions[design.id] = action
        self.design_menu.setToolTipsVisible(True)
        self.menu.insertMenu(self.retry_action, self.design_menu)
        self._sync_design_menu()
        self.menu.addSeparator()
        quit_action = QAction("Quit", self.menu)
        self.menu.addAction(quit_action)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._activate)
        self.open_action.triggered.connect(self.show)
        self.cancel_action.triggered.connect(self.cancel)
        self.copy_action.triggered.connect(self.copy)
        self.clear_action.triggered.connect(self.clear)
        self.settings_action.triggered.connect(self.edit_settings)
        self.retry_action.triggered.connect(self.retry)
        quit_action.triggered.connect(self.quit)
        self.window.preview_button.clicked.connect(lambda: self.toggle(preview=True))
        self.window.cancel_button.clicked.connect(self.cancel)
        self.window.settings_button.clicked.connect(self.edit_settings)
        self.window.design_button.clicked.connect(self._show_design_menu)
        self.window.retry_button.clicked.connect(self.retry)
        self.window.copy_button.clicked.connect(self.copy)
        self.window.clear_button.clicked.connect(self.clear)
        self.window.delete_button.clicked.connect(self.delete_entry)
        self.window.rerun_button.clicked.connect(self.retranscribe)
        self.window.voice_button.clicked.connect(self.voice_check)
        self.window.check_button.clicked.connect(self.self_test)
        self.window.welcome_done.clicked.connect(self.finish_onboarding)
        self.window.offer_button.clicked.connect(self.get_offered_model)
        self._offer_due = True  # worked out in tick(), once this computer's GPUs are known
        self.window.languages_chosen.connect(self._languages_chosen)
        self.window.history_list.currentItemChanged.connect(lambda *_: self._show_selected())
        self._refresh_models()
        self._show_history()
        self._sync_standby()
        self.shortcut_pressed.connect(self._shortcut_pressed)
        self.shortcut_released.connect(self._shortcut_released)
        self.shortcut_aborted.connect(self._shortcut_aborted)
        self._locked = False  # hands-free: recording continues until the next press
        self._segments: deque[dict] = deque()  # hands-free utterances waiting for the engine
        self._segment_inflight: dict | None = None
        self._handsfree_idle = 0.0
        self._tap_request = None
        self._coached_at = 0.0
        self._tap_timer = QTimer(self)
        self._tap_timer.setSingleShot(True)
        self._tap_timer.timeout.connect(self._tap_expired)
        self.cancel_pressed.connect(self.cancel)
        self.ai_pressed.connect(self._ai_shortcut_pressed)
        self.ai_released.connect(self._shortcut_released)
        self.postprocessed.connect(self._postprocessed)
        self.ai_hotkey = None
        self.paste_last_hotkey = None
        self.paste_last_pressed.connect(self.paste_last)
        self._last_text = ""  # the last dictation, in memory only, for "paste last"
        self._ai_requests: set[str] = set()
        self._pending_post: dict[str, dict] = {}
        self._restores: list = []
        self.hotkey = self._make_hotkey(self.settings.hotkey)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.tick)
        try:
            self.hotkey.start()
        except Exception as exc:
            self.hotkey.stop()
            self._hotkey_error = str(exc)
            LOGGER.warning("Hotkey registration failed")
        self._sync_ai_hotkey()
        self._sync_paste_last_hotkey()
        try:
            self._start_engine()
        except Exception:
            self.hotkey.stop()
            self._stop_ai_hotkey()
            self._stop_paste_last_hotkey()
            self._close_engine()
            raise
        self.timer.start()
        self.application.aboutToQuit.connect(self.shutdown)
        self.tray.show()
        self.set_status("Preparing local speech engine…")
        if not hidden:
            self.window.show()
        LOGGER.info("Application started")

    def _activate(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show()

    def show(self) -> None:
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def set_status(self, message: str) -> None:
        self._said = message
        if self._hotkey_error:
            message += " Shortcut unavailable — choose another in Settings."
        self.window.show_status(message)
        self.status_action.setText(message)
        if self.indicator.shown == "idle":  # the pill has the say on the plate while it shows something
            self.window.show_activity(self._resting())
        self.tray.setToolTip(f"Whistle · {message[:100]}")
        active = self.session.state in (State.RECORDING, State.PROCESSING)
        ready = self.session.state == State.READY
        recording = self.session.state == State.RECORDING
        has_text = bool(self.window.transcript.toPlainText())
        self.window.preview_button.setEnabled(ready or recording)
        self.window.preview_button.setText("Stop recording" if recording else "Test microphone")
        self.window.preview_button.setProperty("stop", recording)  # a design may draw it as the way out
        self.window.cancel_button.setEnabled(active)
        self.cancel_action.setEnabled(active)
        self.window.settings_button.setEnabled(not active)
        self.settings_action.setEnabled(not active)
        self.window.design_button.setEnabled(not active)
        self.design_menu.setEnabled(not active)
        self.window.retry_button.setEnabled(self.session.state == State.ERROR)
        self.retry_action.setEnabled(self.session.state == State.ERROR)
        self.copy_action.setEnabled(has_text)
        self.window.copy_button.setEnabled(has_text)
        self.clear_action.setEnabled(has_text)
        self.window.clear_button.setEnabled(has_text)
        self.tray.setIcon(self._tray_icon(recording))
        self.window.refresh()  # the buttons a scene shows have changed with the state
        self._sync_cancel_key(active)
        if not recording:
            self._locked = False
            self._unmute()

    def _resting(self) -> str:
        """What the window shows while the pill is quiet: a model that is loading, an engine that has stopped."""
        return {State.LOADING: "loading", State.ERROR: "problem"}.get(self.session.state, "idle")

    def _pill_activity(self, state: str) -> None:
        """The plate shows what the pill shows, and how the engine is while the pill is quiet."""
        self.window.show_activity(self._resting() if state == "idle" else state)

    def _tray_icon(self, recording: bool):
        key = (self.design.id, recording)
        if key not in self._tray_icons:
            self._tray_icons[key] = self.design.icon(recording)
        return self._tray_icons[key]

    # Designs ---------------------------------------------------------------------------
    def _wear(self) -> None:
        """Put the chosen design and appearance on everything the palette and the style sheet reach."""
        self.design = designs.use(self.settings.design)
        self.palette = self.design.palette(self.settings.theme)
        theme.use(self.palette)
        self.application.setStyleSheet(self.design.stylesheet(self.palette))

    def choose_design(self, name: str) -> None:
        """Wear another design now and remember it. Not while a dictation is running."""
        busy = self.session.state in (State.RECORDING, State.PROCESSING)
        if name in designs.ORDER and name != self.settings.design and not busy:
            said = self._said
            self._apply_settings(replace(self.settings, design=name))
            if self.settings.design == name:
                self.set_status(said)  # a new look is no news about dictation: the sentence stays
        self._sync_design_menu()

    def _sync_design_menu(self) -> None:
        mark_design_actions(self.design_actions, self.settings.design)

    def _show_design_menu(self) -> None:
        button = self.window.design_button
        self.design_menu.popup(button.mapToGlobal(QPoint(0, button.height() - 8)))

    # Overlay ---------------------------------------------------------------------------
    DONE_FLASH_MS = 900

    def _screen(self):
        return self.application.primaryScreen()

    @staticmethod
    def _language_chip(settings) -> str | None:
        """The overlay names languages only when more than one is in play."""
        if settings.language is None and len(settings.spoken_languages) > 1:
            return " · ".join(settings.spoken_languages)
        return None

    def _show_listening(self) -> None:
        settings = self.record_settings or self.settings
        self.indicator.display(self._overlay_label(), self._screen(), meter=True,
                               state="handsfree" if self._locked else "listening",
                               language=self._language_chip(settings), anchor=self._caret_anchor())

    def _caret_anchor(self) -> QPoint | None:
        """Where the text cursor is, for the "beside the cursor" overlay; None when unknown."""
        if self.indicator.position != "caret":
            return None
        position = caret_position()
        if position is None:
            return None  # most browsers and modern apps do not report it: the overlay uses the screen edge
        x, _top, bottom = position
        for screen in self.application.screens():
            # Windows reports physical pixels; Qt places windows in scaled coordinates per screen.
            area, ratio = screen.geometry(), screen.devicePixelRatio()
            if (area.left() <= x < area.left() + area.width() * ratio
                    and area.top() <= bottom < area.top() + area.height() * ratio):
                return QPoint(int(area.left() + (x - area.left()) / ratio),
                              int(area.top() + (bottom - area.top()) / ratio))
        return None

    def _overlay_label(self, elapsed: float | None = None) -> str:
        if self._locked:
            return f"Hands-free  ·  {pretty_key(self.settings.hotkey)} to finish"
        return "Listening" if elapsed is None or elapsed < 1 else f"Listening  {elapsed:.0f}s"

    def _show_working(self, text: str = "Writing…") -> None:
        self.indicator.display(text, self._screen(), state="working")

    def _flash_done(self, language: str | None = None) -> None:
        """A short tick after the text went in; then the overlay leaves."""
        self.indicator.display("Inserted", self._screen(), state="done", language=language,
                               hide_after_ms=self.DONE_FLASH_MS)

    def _cancel_key_specs(self) -> list[str]:
        """Escape alone, plus Escape with the dictation shortcut's modifiers so it also
        works while that shortcut is still held (a hotkey only fires on its exact
        modifiers). Ctrl+Shift+Escape is skipped: it opens Task Manager."""
        specs = ["Escape"]
        names = self.settings.hotkey.split("+")[:-1]
        chord = "+".join([*names, "Escape"])
        if names and chord != "Ctrl+Shift+Escape":
            specs.append(chord)
        return specs

    def _sync_cancel_key(self, active: bool) -> None:
        """Hold Escape only while recording or transcribing; never leak it system-wide."""
        wanted = active and self.settings.cancel_with_escape and not self._closed
        if wanted and self.cancel_hotkey is None:
            listeners = []
            # Ids 2 and 4: 1 is the dictation shortcut and 3 the AI shortcut.
            for identifier, spec in zip((2, 4), self._cancel_key_specs(), strict=False):
                listener = GlobalHotkey(spec, self.cancel_pressed.emit, identifier=identifier, allow_bare=True)
                try:
                    listener.start()
                    listeners.append(listener)
                except Exception:
                    listener.stop()
                    LOGGER.warning("Escape cancel key unavailable (%s)", spec)
            self.cancel_hotkey = listeners or None
        elif not wanted and self.cancel_hotkey is not None:
            listeners, self.cancel_hotkey = self.cancel_hotkey, None
            for listener in listeners:
                listener.stop()

    def notice(self, message: str) -> None:
        self.tray.showMessage("Whistle", message, QSystemTrayIcon.MessageIcon.Information, 4000)

    def close_recorder(self) -> None:
        recorder, self.recorder = self.recorder, None
        if recorder:
            try:
                if recorder is self.standby:
                    recorder.discard()  # drop this recording, keep the microphone open
                else:
                    recorder.close()
            except Exception:
                LOGGER.warning("Microphone close failed")

    PREROLL_SECONDS = 0.3

    def _sync_standby(self) -> None:
        """Open or close the always-on microphone to match the settings."""
        wanted = self.settings.keep_microphone_open and not self._closed
        current = self.standby
        if current is not None and (not wanted or (current.device, current.max_seconds) !=
                                    (self.settings.microphone, self.settings.max_record_seconds)):
            self.standby = None
            try:
                current.close()
            except Exception:
                LOGGER.warning("Microphone close failed")
        if wanted and self.standby is None:
            recorder = self.recorder_factory(device=self.settings.microphone,
                                             max_seconds=self.settings.max_record_seconds,
                                             preroll_seconds=self.PREROLL_SECONDS)
            try:
                recorder.open_standby()
                self.standby = recorder
            except Exception as exc:
                LOGGER.warning("Always-on microphone unavailable (%s)", type(exc).__name__)
                self.notice("The microphone could not stay open; it opens per dictation instead.")

    def _listener(self, spec: str, pressed, released, aborted=None, identifier: int = 1):
        """One key goes through the low-level hook; a chord through RegisterHotKey."""
        if is_single_key(spec):
            return KeyHook(spec, pressed, on_release=released, on_abort=aborted)
        return GlobalHotkey(spec, pressed, on_release=released, identifier=identifier)

    def _make_hotkey(self, spec: str):
        return self._listener(spec, self.shortcut_pressed.emit, self.shortcut_released.emit,
                              self.shortcut_aborted.emit)

    def _shortcut_pressed(self) -> None:
        if self._key_probe is not None:
            self._key_probe("down", 0.0)
            return
        self.window.keycap.set_pressed(True)  # the key on screen goes down with the real one
        was_recording = self.session.state == State.RECORDING
        if (was_recording and self._tap_timer.isActive()
                and self._tap_request == self.session.request_id):
            # Second tap in time: lock hands-free. The recording that began with the
            # first tap simply continues, so nothing said in between is lost.
            self._tap_timer.stop()
            self._tap_request = self._held_request = None
            self._lock_hands_free()
            return
        self._held_request = None
        self.toggle()
        if not was_recording and self.session.state == State.RECORDING:
            self._held_request = self.session.request_id

    def _lock_hands_free(self) -> None:
        self._locked = True
        self._handsfree_idle = 0.0
        self.window.ends = "press"
        self.set_status("Hands-free — speak freely. Press the key once to finish, Escape to discard.")
        self._show_listening()
        LOGGER.info("Hands-free locked")

    def _tap_expired(self) -> None:
        """A lone tap: no second tap came, so drop the short recording and explain the keys."""
        request, self._tap_request = self._tap_request, None
        if (request is None or self._locked or self.session.state != State.RECORDING
                or self.session.request_id != request):
            return
        self._discard("Hold the key while you speak, or double-tap it for hands-free.")
        now = time.monotonic()
        if now - self._coached_at > 30:  # do not nag
            self._coached_at = now
            self.notice("Hold the key while you speak. Double-tap it for hands-free.")

    def _shortcut_aborted(self) -> None:
        """The trigger key was part of another shortcut (for example Right Ctrl+C)."""
        if self._key_probe is not None:
            self._key_probe("abort", 0.0)
            return
        self.window.keycap.set_pressed(False)
        request, self._held_request = self._held_request, None
        if (request is not None and not self._locked and self.session.state == State.RECORDING
                and self.session.request_id == request):
            self._discard("Ready. Click a text field and press your shortcut.")

    def _discard(self, status: str) -> None:
        """Silently drop the current recording (no cancel notice, no engine restart)."""
        self._tap_timer.stop()
        self._tap_request = None
        self.close_recorder()
        self.indicator.hide()
        self.session.reset()
        self.set_status(status)
        LOGGER.info("Recording discarded (tap or chord)")

    def _sync_ai_hotkey(self) -> None:
        """Hold the AI shortcut only while AI clean-up is in shortcut mode."""
        self._stop_ai_hotkey()
        if self.settings.ai_cleanup != "shortcut" or self._closed:
            return
        listener = self._listener(self.settings.ai_hotkey, self.ai_pressed.emit, self.ai_released.emit,
                                  self.shortcut_aborted.emit, identifier=3)
        try:
            listener.start()
            self.ai_hotkey = listener
        except Exception:
            listener.stop()
            LOGGER.warning("AI shortcut registration failed")
            self.notice(f"The AI shortcut {self.settings.ai_hotkey} is taken; choose another in Settings.")

    def _stop_ai_hotkey(self) -> None:
        listener, self.ai_hotkey = self.ai_hotkey, None
        if listener is not None:
            listener.stop()

    def _sync_paste_last_hotkey(self) -> None:
        self._stop_paste_last_hotkey()
        spec = self.settings.paste_last_hotkey.strip()
        if not spec or self._closed:
            return
        listener = self._listener(spec, self.paste_last_pressed.emit, None, identifier=5)
        try:
            listener.start()
            self.paste_last_hotkey = listener
        except Exception:
            listener.stop()
            LOGGER.warning("Paste-last shortcut registration failed")

    def _stop_paste_last_hotkey(self) -> None:
        listener, self.paste_last_hotkey = self.paste_last_hotkey, None
        if listener is not None:
            listener.stop()

    def paste_last(self) -> None:
        """Write the last dictation again at the cursor: the way out when text went nowhere."""
        if self._closed or not self._last_text or self.session.state in (State.RECORDING, State.PROCESSING):
            return
        try:
            self._insert(self._last_text, capture_target(), self.settings, again=True)
            self.set_status("Last dictation written again.")
            self._flash_done()
            LOGGER.info("Last dictation inserted again (%d characters)", len(self._last_text))
        except Exception as exc:
            self.set_status(f"The last dictation could not be written: {exc}")
            LOGGER.warning("Paste-last stopped (%s)", type(exc).__name__)

    def _capture_or_later(self):
        """The focused text field, or LATER when none can be identified yet."""
        try:
            return capture_target()
        except NativeError as exc:
            LOGGER.info("No text field identified at the start (%s)", type(exc).__name__)
            return LATER

    def _insert(self, text: str, target, settings, *, again: bool = False) -> str:
        """Deliver text by the chosen method; returns "inserted" or "copied"."""
        method = settings.insert_method
        if method == "copy" and again:
            method = "paste"  # asked to write it again: copying once more would change nothing
        if method == "copy":
            self.application.clipboard().setText(text)
            return "copied"
        if target == LATER:
            target = capture_target()
        if method == "type":
            insert_text(text, target)
        else:
            self._schedule_restore(paste_text(text, target, keys=PASTE_KEYS[method]))
        return "inserted"

    def _flash_problem(self, text: str) -> None:
        self.indicator.display(text, self._screen(), state="problem", hide_after_ms=4500)

    def _recovery_hint(self) -> str:
        key = self.settings.paste_last_hotkey.strip()
        return f"Not inserted  ·  {pretty_key(key)} writes it again" if key else "Not inserted  ·  kept in History"

    def _ai_shortcut_pressed(self) -> None:
        """Like the dictation shortcut, but the recording it starts or stops gets AI clean-up."""
        if self.session.state == State.RECORDING and self.session.request_id:
            self._ai_requests.add(self.session.request_id)
        self._shortcut_pressed()
        if self.session.state == State.RECORDING and self.session.request_id:
            self._ai_requests.add(self.session.request_id)

    def _shortcut_released(self, held_seconds: float) -> None:
        """Hold-to-talk: stop on release, unless a short tap locked recording on."""
        if self._key_probe is not None:
            self._key_probe("up", held_seconds)
            return
        self.window.keycap.set_pressed(False)
        request, self._held_request = self._held_request, None
        mode = self.settings.shortcut_mode
        if (request is None or mode == "toggle" or self.session.state != State.RECORDING
                or self.session.request_id != request):
            return
        if mode == "push_to_talk" or held_seconds >= HOLD_THRESHOLD_SECONDS:
            self.stop_recording()
        elif mode == "hold_or_double_tap":
            self._tap_request = request  # wait briefly for a second tap
            self._tap_timer.start(int(DOUBLE_TAP_SECONDS * 1000))
        else:
            self.window.ends = "press"
            self.set_status("Listening — press the shortcut again to stop.")

    def _listening_message(self, preview: bool) -> str:
        if preview or self.settings.shortcut_mode == "toggle":
            return "Listening — press the shortcut again to stop."
        if self.settings.shortcut_mode == "hold_or_double_tap":
            return "Listening — let go to finish."
        if self.settings.shortcut_mode == "push_to_talk":
            return "Listening — release the shortcut to stop."
        return "Listening — release to stop, or tap the shortcut to keep recording."

    def toggle(self, *, preview: bool = False) -> None:
        if self._closed:
            return
        if self._settings_open:
            self.notice("Close Settings before starting dictation.")
            return
        if self.session.state == State.RECORDING:
            self.stop_recording()
            return
        if self.session.state not in (State.READY, State.LOADING, State.SLEEPING):
            self.notice("Speech engine is busy or unavailable. Open the tray app for its status.")
            return
        if self.session.state == State.SLEEPING:
            try:
                self._start_engine()  # reload in parallel with the recording
                LOGGER.info("Reloading speech model for dictation")
            except Exception as exc:
                self.session.fail()
                self.set_status(f"Could not reload the speech model: {exc}")
                return
        try:
            target = None if preview else self._capture_or_later()
            self.recorder = self.standby or self.recorder_factory(
                device=self.settings.microphone, max_seconds=self.settings.max_record_seconds)
            self.recorder.start()
            self.record_settings = self.settings
            self.overflow = False
            self._clipped_seen = 0
            self.session.start(target, early=True)
            if self.settings.audio_feedback:
                # After the microphone opened: a readiness cue.
                play_cue(self.root, "start", self.settings.sound_theme, self.settings.sound_volume)
            self.window.ends = "press" if preview or self.settings.shortcut_mode == "toggle" else "release"
            self.set_status(self._listening_message(preview))
            if self.settings.mute_while_recording:
                # Let the start cue finish before muting the speakers.
                QTimer.singleShot(250 if self.settings.audio_feedback else 0, self._mute_for_recording)
            self._show_listening()
            LOGGER.info("Recording started")
        except Exception as exc:
            self.close_recorder()
            self.session.reset()
            self.set_status(f"Could not start recording: {exc}")
            self.notice("Could not start recording. Check microphone permissions and selected device.")
            LOGGER.warning("Recording start failed (%s)", type(exc).__name__)

    def _mute_for_recording(self) -> None:
        if self.session.state != State.RECORDING or self._muted_by_us or self._closed:
            return
        try:
            if not system.speakers_muted():  # never unmute speakers the user had muted
                system.set_speakers_muted(True)
                self._muted_by_us = True
        except Exception as exc:
            LOGGER.warning("Speaker mute failed (%s)", type(exc).__name__)

    def _unmute(self) -> None:
        if not self._muted_by_us:
            return
        self._muted_by_us = False
        try:
            system.set_speakers_muted(False)
        except Exception as exc:
            LOGGER.warning("Speaker unmute failed (%s)", type(exc).__name__)

    def remote_command(self, verb: str) -> None:
        """Commands from a second launch (--toggle, --toggle-ai, --cancel, or a plain launch)."""
        LOGGER.info("Command-line request (%s)", verb)
        if verb == "show":
            self.show()
        elif verb == "cancel":
            self.cancel()
        elif verb in ("toggle", "toggle-ai"):
            (self._ai_shortcut_pressed if verb == "toggle-ai" else self._shortcut_pressed)()
            self._held_request = None  # no key release follows: behaves like a tap

    # Hands-free: continuous dictation in utterances --------------------------------------
    MAX_SEGMENT_SECONDS = 26.0   # cut here even without a pause; the models take at most 30 s
    MIN_SPEECH_SECONDS = 0.25
    SILENCE_TRIM_SECONDS = 8.0   # drop silence beyond this so an idle microphone holds no audio

    def _handsfree_tick(self, recorder) -> None:
        """Cut an utterance at each pause and keep listening; end after long silence."""
        speech, silence, elapsed = recorder.speech_seconds, recorder.silence_seconds, recorder.elapsed
        if speech >= self.MIN_SPEECH_SECONDS:
            self._handsfree_idle = 0.0
            if silence >= self.settings.handsfree_pause_ms / 1000 or elapsed >= self.MAX_SEGMENT_SECONDS:
                self._cut_segment(recorder.take_segment())
        elif elapsed >= self.SILENCE_TRIM_SECONDS:
            self._handsfree_idle += recorder.take_segment().duration  # nothing was said: discard
            limit = self.settings.handsfree_idle_seconds
            if limit and self._handsfree_idle >= limit:
                self._finish_hands_free(f"Hands-free ended after {limit} seconds of silence.")
                self.notice("Hands-free ended because nothing was said for a while.")

    def _cut_segment(self, audio) -> None:
        if audio.duration < 0.3:
            return
        target = self._capture_or_later()  # where the cursor is now; checked again before inserting
        self._segments.append({"id": uuid4().hex, "audio": audio, "settings": self.record_settings,
                               "target": target})
        self._pump_segments()

    def _pump_segments(self) -> None:
        """Send the next waiting utterance, or a queued normal dictation, when the engine is free."""
        if not self._engine_ready or self._segment_inflight is not None:
            return
        if self._segments and self.session.state != State.PROCESSING:
            segment = self._segments.popleft()
            try:
                self.engine.submit(segment["id"], segment["audio"], segment["settings"])
                self._segment_inflight = segment
            except Exception as exc:
                self._segment_failed(segment, str(exc))
        elif self._queued is not None and self.session.accepts(self._queued[0]):
            queued, self._queued = self._queued, None
            try:
                self.engine.submit(*queued)
                self.set_status("Transcribing locally…")
            except Exception as exc:
                self.handle_event({"kind": "error", "request_id": queued[0], "message": str(exc)})

    def _deliver_segment(self, segment: dict, message: dict) -> bool:
        """Insert one hands-free utterance; True when it reached the text field."""
        text = message["text"]
        if not text:
            return False
        settings, target, notes = segment["settings"], segment["target"], ["hands-free"]
        inserted = False
        self._last_text = text
        try:
            suffix = " " if settings.trailing_space else ""
            how = self._insert(text + suffix, target, settings)
            inserted = how == "inserted"
            if not inserted:
                notes.append(how)
            LOGGER.info("Hands-free utterance %s (%d characters)", how, len(text))
            # Never auto-submit here: a misheard sentence must not send itself.
        except Exception as exc:
            notes.append("not inserted")
            LOGGER.warning("Hands-free insertion stopped (%s)", type(exc).__name__)
        self.window.transcript.setPlainText(text)
        self.window.show_last(text)
        self._count(text, segment["audio"].duration)
        entry = HistoryEntry(text=text, raw_text=message.get("raw_text", text), model=settings.recognizer,
                             processing_seconds=message["seconds"], audio_seconds=segment["audio"].duration,
                             note="; ".join(notes), audio=segment["audio"])
        self.history.add(entry)
        self._show_history(entry.id)
        return inserted

    def _after_segment(self, inserted: bool, language, settings) -> None:
        """Keep the overlay truthful once an utterance is done."""
        chip = language if inserted and isinstance(language, str) and self._language_chip(settings) else None
        if self._locked and self.session.state == State.RECORDING:
            if chip:
                self.indicator.set_language(chip)  # the language just written
        elif self.session.state == State.READY and not self._segments and self._segment_inflight is None:
            # Hands-free was ended and its last words are now in: tick, then leave.
            if inserted:
                self._flash_done(chip)
            else:
                self.indicator.hide()

    def _segment_failed(self, segment: dict, reason: str) -> None:
        if self.history.limit > 0:
            entry = HistoryEntry(text="", raw_text="", model=segment["settings"].recognizer,
                                 processing_seconds=0.0, audio_seconds=segment["audio"].duration,
                                 note=f"not transcribed: {reason}", audio=segment["audio"])
            self.history.add(entry)
            self._show_history(entry.id)

    def _finish_hands_free(self, status: str = "Hands-free ended. Ready.") -> None:
        """Stop listening; what was said since the last pause is still transcribed and inserted."""
        recorder, self.recorder = self.recorder, None
        self._unmute()
        final = None
        if recorder is not None:
            try:
                spoke = recorder.speech_seconds >= self.MIN_SPEECH_SECONDS
                final = recorder.stop()
                if not spoke:
                    final = None
            except Exception:
                final = None
        if self.record_settings is not None and self.record_settings.audio_feedback:
            play_cue(self.root, "stop", self.record_settings.sound_theme, self.record_settings.sound_volume)
        self.session.reset()
        self.set_status(status)
        LOGGER.info("Hands-free ended")
        if final is not None:
            self._cut_segment(final)
        if self._segments or self._segment_inflight is not None:
            self._show_working()  # the last words are still being written
        else:
            self.indicator.hide()

    def _drop_segments(self) -> None:
        """Cancel: nothing still waiting or in flight may be inserted later."""
        self._segments.clear()
        if self._segment_inflight is not None:
            self._segment_inflight["dropped"] = True

    def stop_recording(self) -> None:
        if self._locked:
            self._finish_hands_free()
            return
        self._unmute()  # before the stop cue, so it can be heard
        try:
            captured = self.recorder.stop()
            self.recorder = None
            if self.record_settings.audio_feedback:
                play_cue(self.root, "stop", self.record_settings.sound_theme,
                         self.record_settings.sound_volume)
            if captured.duration < 0.15:
                self.session.reset()
                self.indicator.hide()
                self.set_status("Recording was too short. Ready to try again.")
                LOGGER.info("Recording discarded as too short")
                return
            self.overflow = captured.overflow
            self._last_captured = captured
            self.session.process()
            if self._engine_ready and self._segment_inflight is None and not self._segments:
                self.engine.submit(self.session.request_id, captured, self.record_settings)
                self.set_status("Transcribing locally…")
            else:
                self._queued = (self.session.request_id, captured, self.record_settings)
                self.set_status("Loading the speech model; your dictation is transcribed as soon as it is ready.")
            self._show_working()
            LOGGER.info("Transcription submitted (%.1f seconds, %s)", captured.duration,
                        self.engine.recognizer)
        except Exception as exc:
            self.close_recorder()
            self.indicator.hide()
            self.session.reset()
            self.set_status(f"Recording failed: {exc}")
            self.notice("Recording failed. No text was inserted.")
            LOGGER.warning("Recording stop failed (%s)", type(exc).__name__)

    def tick(self) -> None:
        if self._closed:
            return
        if self._offer_due and models.gpus_known():
            self._refresh_offer()
        if self._auto_due and self._engine_ready and models.gpus_known():
            self._begin_automatic()
        if self.fetch.model:
            self._show_fetch()
        # A fetched model is put to use when nothing is dictated: also while the model in use is
        # unloaded to save memory, so that the next dictation does not load the old one first.
        if (self._fetch_switch and not self._settings_open and self._queued is None and not self.side.busy
                and self.session.state in (State.READY, State.SLEEPING)):
            self._use_fetched()
        self.side.poll()
        self._maybe_unload()
        if self._locked and self.session.state == State.RECORDING and self.recorder:
            self._handsfree_tick(self.recorder)
        self._pump_segments()
        if self.session.state == State.RECORDING and self.recorder:
            self._update_overlay(self.recorder)
            if self.recorder.limit_reached:
                self.stop_recording()
                self.notice("Recording capacity reached; processing what you recorded.")
        try:
            for message in self.engine.poll():
                self.handle_event(message)
        except Exception as exc:
            self.handle_event({"kind": "error", "request_id": None,
                               "message": f"Speech engine communication failed: {exc}"})

    def _maybe_unload(self) -> None:
        now = time.monotonic()
        if self.session.state != State.READY:
            self._last_activity = now
            return
        minutes = self.settings.unload_after_minutes
        if minutes and self._engine_ready and now - self._last_activity >= minutes * 60:
            self._close_engine()
            self.session.sleep()
            self.set_status("Speech model unloaded to save memory; it reloads while you dictate.")
            LOGGER.info("Speech model unloaded after %d idle minutes", minutes)

    QUIET_RMS = 0.004  # about -48 dBFS: speech this quiet is often misrecognized
    QUIET_AFTER_SECONDS = 2.0

    def _update_overlay(self, recorder) -> None:
        elapsed = recorder.elapsed
        clipped = recorder.clipped
        clipping = clipped > self._clipped_seen
        self._clipped_seen = clipped
        hint = ""
        if clipping:
            hint = "  ·  too loud, move back a little"
        elif elapsed >= self.QUIET_AFTER_SECONDS and recorder.loudest < self.QUIET_RMS:
            hint = "  ·  very quiet, check the microphone"
        self.indicator.set_text(self._overlay_label(elapsed) + hint)
        self.indicator.meter.set_level(recorder.level, clipping)
        self.window.show_level(self.indicator.meter.scale(recorder.level))

    def handle_event(self, message: dict) -> None:
        kind = message["kind"]
        segment = self._segment_inflight
        if segment is not None and message.get("request_id") == segment["id"]:
            if kind == "progress":
                return
            self._segment_inflight = None
            inserted = False
            if not segment.get("dropped"):
                if kind == "result":
                    inserted = self._deliver_segment(segment, message)
                else:
                    self._segment_failed(segment, message.get("message", "engine error"))
            if kind == "error":
                # The worker is gone after an error: fall through to the normal recovery.
                message = {"kind": "error", "request_id": None, "message": message.get("message", "")}
            else:
                self._pump_segments()
                self._after_segment(inserted, message.get("language"), segment["settings"])
                return
        if kind == "ready":
            self._engine_ready = True
            if self.settings.automatic_model:
                # The model the app picked runs here: from now on it is kept like a chosen one, and
                # later failures go through Retry. A GPU model, or one that replaced a failed model,
                # is saved as such, so a later start does not swap it after a passing failure (a
                # game holding graphics memory).
                self.settings = replace(self.settings, automatic_model=False)
                if (self.settings_path.exists() or self._failed_models
                        or models.get(self.settings.recognizer).needs_gpu):
                    self._save_model_choice()
            self.session.ready()
            LOGGER.info("Speech engine ready (%s)", self.engine.recognizer)
            if self._queued is not None and not self.session.accepts(self._queued[0]):
                self._queued = None  # cancelled while the model was loading
            waiting = self._queued is not None
            self._pump_segments()
            if not waiting and self.session.state == State.READY:
                self.set_status("Ready. Click a text field and press your shortcut.")
            return
        if kind == "error":
            request_id = message.get("request_id")
            if request_id is not None and not self.session.accepts(request_id):
                return
            if request_id is None and message.get("fallback", True) and self._fall_back(message["message"]):
                return
            self._keep_unfinished_audio(message["message"])
            self.close_recorder()
            self.indicator.hide()
            self.session.fail()
            self._close_engine()
            self.set_status(message["message"])
            self.notice("Speech engine needs attention. Open the app and use Retry engine.")
            LOGGER.warning("Speech engine error")
            return
        if not self.session.accepts(message.get("request_id")):
            return
        if kind == "progress":
            self.set_status(f"Transcribing segment {message['current']} of {message['total']}…")
            return
        if kind != "result":
            return
        text = message["text"]
        pending = {"request_id": message["request_id"], "text": text, "language": message.get("language"),
                   "raw_text": message.get("raw_text", text), "seconds": message["seconds"],
                   "chunks": message["chunks"], "audio": self._last_captured}
        self._last_captured = None
        settings = self.record_settings
        use_ai = bool(text) and (settings.ai_cleanup == "always" or pending["request_id"] in self._ai_requests)
        self._ai_requests.discard(pending["request_id"])
        if text and (use_ai or settings.rewrite_command):
            # Stay in PROCESSING (cancellable) until the text is final, then deliver.
            self._pending_post[pending["request_id"]] = pending
            label = "Polishing with AI…" if use_ai else "Running your rewrite command…"
            self.set_status(label)
            self._show_working(label)
            threading.Thread(target=self._post_worker, name="whistle-postprocess", daemon=True,
                             args=(pending["request_id"], text, settings, use_ai)).start()
            return
        self._complete(pending)

    def _start_engine(self) -> None:
        self._engine_ready = False
        self.engine.start()

    def _fall_back(self, reason: str) -> bool:
        """First start only: a GPU model chosen automatically failed to load, so load the next best
        model instead. A dictation waiting for the model stays queued for the new one."""
        failed = self.engine.recognizer
        if not self.settings.automatic_model or self._engine_ready or not models.get(failed).needs_gpu:
            return False
        chosen = models.fallback(self.root, failed)
        if chosen is None:
            return False
        self._failed_models.add(failed)
        LOGGER.warning("%s could not start (%s); falling back to %s", failed, reason, chosen)
        self._close_engine()
        self.settings = replace(self.settings, recognizer=chosen)
        self.engine.recognizer = chosen
        # Speech recorded while the failed model loaded is written by the new one: say so in history.
        if self.record_settings is not None:
            self.record_settings = replace(self.record_settings, recognizer=chosen)
        if self._queued is not None:  # the same settings object; replaced too, for consistency
            request_id, captured, queued_settings = self._queued
            self._queued = (request_id, captured, replace(queued_settings, recognizer=chosen))
        for segment in self._segments:
            segment["settings"] = replace(segment["settings"], recognizer=chosen)
        # Saved at once, still as the app's own pick: quitting while the new model loads must not
        # bring the failed one back at the next start.
        self._save_model_choice()
        self.window.apply_settings(self.settings)
        try:
            self._start_engine()
        except Exception as exc:
            self.handle_event({"kind": "error", "request_id": None, "fallback": False,
                               "message": f"Could not start engine: {exc}"})
            return True
        self.set_status(f"{models.get(failed).label} could not start on this computer, so "
                        f"{models.get(chosen).label} is loading instead.")
        return True

    def _save_model_choice(self) -> None:
        """Save only the model and its automatic state onto the saved settings, so nothing else in
        memory (a shortcut given for this launch only) is written without the user saving it."""
        try:
            saved = load_settings(self.settings_path)  # the defaults when there is no file yet
            save_settings(self.settings_path, replace(saved, recognizer=self.settings.recognizer,
                                                      automatic_model=self.settings.automatic_model))
        except Exception as exc:  # the model still runs; only the next start would try the failed one
            LOGGER.warning("Could not save the speech model: %s", exc)

    def _close_engine(self) -> None:
        self._engine_ready = False
        self.engine.close()

    def _keep_unfinished_audio(self, reason: str) -> None:
        """An engine failure must not lose speech: keep it in history for re-transcription."""
        audio = None
        if self._queued is not None:
            audio = self._queued[1]
        elif self.session.state == State.RECORDING and self.recorder is not None:
            try:
                audio = self.recorder.stop()
            except Exception:
                audio = None
        elif self.session.state == State.PROCESSING:
            audio = self._last_captured
        self._queued = None
        self._last_captured = None
        waiting = list(self._segments)
        self._segments.clear()
        inflight, self._segment_inflight = self._segment_inflight, None
        for segment in ([inflight] if inflight and not inflight.get("dropped") else []) + waiting:
            self._segment_failed(segment, reason)  # hands-free utterances not yet transcribed
        if audio is None or audio.duration < 0.15 or self.history.limit <= 0:
            return
        entry = HistoryEntry(text="", raw_text="", model=self.engine.recognizer, processing_seconds=0.0,
                             audio_seconds=audio.duration, note=f"not transcribed: {reason}", audio=audio)
        self.history.add(entry)
        self._show_history(entry.id)

    def _post_worker(self, request_id: str, text: str, settings, use_ai: bool) -> None:
        try:
            final, note = postprocess(text, settings, use_ai)
        except Exception as exc:  # a worker thread must always report back
            final, note = text, f"post-processing failed ({type(exc).__name__})"
        self.postprocessed.emit(request_id, final, note)

    def _postprocessed(self, request_id: str, text: str, note: str) -> None:
        pending = self._pending_post.pop(request_id, None)
        if pending is None or self._closed:
            return  # cancelled while post-processing
        LOGGER.info("Post-processing finished (%s)", note.split(":")[0] if note else "unchanged")
        pending["text"] = text
        self._complete(pending, note)

    def _complete(self, pending: dict, note: str = "") -> None:
        """Deliver a finished transcript to its original target and record it in history."""
        if not self.session.accepts(pending["request_id"]):
            return  # cancelled or superseded while post-processing
        self.indicator.hide()
        text = pending["text"]
        target = self.session.target
        self.session.complete(pending["request_id"])
        self.window.transcript.setPlainText(text)
        self.window.details.setText(f"{pending['seconds']:.2f}s · {pending['chunks']} segment(s)")
        if text:
            self.window.show_last(text)
            self._last_text = text
        notes = [note] if note else []
        if not text:
            self.set_status("No speech detected. Ready.")
            LOGGER.info("No speech detected")
        elif self.overflow:
            notes.append("not inserted: audio lost")
            self.set_status("Microphone lost audio. Review the transcript, then copy it if needed.")
            self.notice("Some microphone audio was lost. Transcript kept for review.")
            LOGGER.warning("Transcript kept for review: microphone lost audio")
        elif target is None:
            notes.append("microphone test")
            self.set_status("Microphone test complete. Use the shortcut in another app to dictate.")
            LOGGER.info("Microphone test transcribed")
        else:
            try:
                suffix = " " if self.record_settings.trailing_space else ""
                if target == LATER:
                    target = capture_target()  # the field that has the keyboard now
                how = self._insert(text + suffix, target, self.record_settings)
                language = pending.get("language")
                chip = language if isinstance(language, str) and self._language_chip(self.record_settings) else None
                LOGGER.info("Dictation %s (%d characters, %s)", how, len(text), self.record_settings.insert_method)
                self.window.copied = how == "copied"
                if how == "copied":
                    notes.append("copied")
                    self.set_status("Text copied. Press Ctrl+V where you want it.")
                    self.indicator.display("Copied  ·  Ctrl+V to paste", self._screen(), state="done",
                                           language=chip, hide_after_ms=2500)
                else:
                    self.set_status("Text inserted. Ready for your next dictation.")
                    self._flash_done(chip)
                    self._auto_submit(target, notes)
            except Exception as exc:
                notes.append("not inserted")
                self.set_status(f"Text kept for copying: {exc}")
                self.notice("Text was not fully inserted. Open the app to review and copy the transcript.")
                self._flash_problem(self._recovery_hint())
                LOGGER.warning("Insertion stopped (%s)", type(exc).__name__)
        self.session.target = None
        self.session.request_id = None
        if text:
            audio = pending.get("audio")
            if target is not None:  # a microphone test is not a dictation
                self._count(text, audio.duration if audio is not None else 0.0)
            entry = HistoryEntry(text=text, raw_text=pending["raw_text"],
                                 model=self.record_settings.recognizer,
                                 processing_seconds=pending["seconds"],
                                 audio_seconds=audio.duration if audio is not None else 0.0,
                                 note="; ".join(notes), audio=audio)
            self.history.add(entry)
            self._show_history(entry.id)

    def _count(self, text: str, audio_seconds: float) -> None:
        """Statistics are numbers only: how many words and how long, never the words."""
        self.stats.add(text, audio_seconds)
        self.window.show_stats(self.stats.summary())
        try:
            self.stats.save(self.stats_path)
        except OSError as exc:
            LOGGER.warning("Statistics not saved (%s)", type(exc).__name__)

    def _auto_submit(self, target, notes: list[str]) -> None:
        """Press Enter or Ctrl+Enter after a complete insertion, if the user asked for it."""
        mode = self.record_settings.auto_submit
        if mode == "off":
            return
        enter = ((0x0D, 0), (0x0D, KEYEVENTF_KEYUP))
        keys = enter if mode == "enter" else ((0x11, 0), *enter, (0x11, KEYEVENTF_KEYUP))
        try:
            send_keys(target, keys)
            notes.append("submitted")
        except Exception as exc:
            notes.append("not submitted")
            self.set_status(f"Text inserted, but Enter was not sent: {exc}")
            LOGGER.warning("Auto-submit stopped (%s)", type(exc).__name__)

    def _schedule_restore(self, restore) -> None:
        self._restores.append(restore)
        QTimer.singleShot(RESTORE_DELAY_MS, lambda: self._run_restore(restore))

    def _run_restore(self, restore) -> None:
        if restore not in self._restores:
            return
        self._restores.remove(restore)
        try:
            restore()
        except Exception as exc:
            LOGGER.warning("Clipboard restore failed (%s)", type(exc).__name__)

    # History and re-transcription -------------------------------------------------

    @staticmethod
    def _history_path_for(root: Path) -> Path:
        return root / "data" / "history.json"

    def _history_path(self, settings) -> Path | None:
        return self._history_path_for(self.root) if settings.keep_history else None

    def _show_history(self, selected_id: str | None = None) -> None:
        entries = self.history.entries
        if selected_id is None and entries and self.window.selected_history_id() is None:
            selected_id = entries[0].id
        self.window.show_history(entries, selected_id or self.window.selected_history_id())
        self._update_history_controls()

    def _selected_entry(self):
        entry_id = self.window.selected_history_id()
        return self.history.get(entry_id) if entry_id else None

    def _show_selected(self) -> None:
        entry = self._selected_entry()
        if entry is not None:
            self.window.transcript.setPlainText(entry.text)
            label = models.CATALOG[entry.model].label if entry.model in models.CATALOG else entry.model
            self.window.details.setText(f"{label} · {entry.processing_seconds:.2f}s"
                                        + (f" · {entry.note}" if entry.note else ""))
        self._update_history_controls()

    def _refresh_models(self) -> None:
        combo = self.window.rerun_model
        current = combo.currentData()
        combo.clear()
        for spec in models.CATALOG.values():
            if models.installed(self.root, spec.id):
                combo.addItem(f"with {spec.label}", spec.id)
        combo.setCurrentIndex(max(0, combo.findData(current)))

    def _update_history_controls(self) -> None:
        entry = self._selected_entry()
        self.window.delete_button.setEnabled(entry is not None)
        self.window.clear_button.setEnabled(bool(self.history.entries)
                                            or bool(self.window.transcript.toPlainText()))
        can_rerun = (entry is not None and entry.audio is not None and not self.side.busy
                     and self.window.rerun_model.count() > 0)
        self.window.rerun_button.setEnabled(can_rerun)
        self.window.rerun_model.setEnabled(can_rerun)

    def delete_entry(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        self.history.remove(entry.id)
        self.window.transcript.clear()
        self.window.details.clear()
        self._show_history(self.history.entries[0].id if self.history.entries else None)
        self._show_selected()

    def retranscribe(self) -> None:
        entry = self._selected_entry()
        model_id = self.window.rerun_model.currentData()
        if entry is None or entry.audio is None or model_id is None or self.side.busy:
            return
        self.side.run(model_id, [(entry.id, entry.audio)], self.settings)
        self.set_status(f"Re-transcribing with {models.get(model_id).label}…")
        self._update_history_controls()

    def _side_result(self, job, tag: str, message: dict) -> None:
        source = self.history.get(tag)
        audio = source.audio if source is not None else None
        entry = HistoryEntry(text=message["text"], raw_text=message.get("raw_text", message["text"]),
                             model=job.model, processing_seconds=message["seconds"],
                             audio_seconds=audio.duration if audio is not None else 0.0,
                             note="re-transcribed", audio=audio)
        self.history.add(entry)
        self._show_history(entry.id)
        self._show_selected()

    def _side_done(self, job, error: str | None) -> None:
        if job is not None:
            label = models.get(job.model).label
            self.set_status(f"Re-transcription with {label} failed: {error}" if error
                            else f"Re-transcribed with {label}. Use Copy to take the text.")
        self._update_history_controls()

    def voice_check(self) -> None:
        if self._settings_open or self.session.state in (State.RECORDING, State.PROCESSING) or self.side.busy:
            return
        self._settings_open = True  # blocks the dictation shortcut while the check records
        try:
            dialog = VoiceCheckDialog(self.root, self.settings, self.window,
                                      recorder_factory=self.recorder_factory)
            accepted = dialog.exec()
        finally:
            self._settings_open = False
        chosen = getattr(dialog, "chosen_model", None)
        if not accepted or not chosen:
            return
        if chosen != self.settings.recognizer:
            self._apply_settings(replace(self.settings, recognizer=chosen), chose_model=True)
            return
        self._user_chose_model()  # choosing the model in use is a choice too: nothing replaces it
        if self.settings.automatic_model:
            # Choosing the model that is already loading still makes it the user's own choice.
            self.settings = replace(self.settings, automatic_model=False)
            self._save_model_choice()

    def self_test(self) -> None:
        """The quick check: key, microphone and writing, tested for real in its own dialog."""
        if self._settings_open or self.session.state in (State.RECORDING, State.PROCESSING):
            return
        self._settings_open = True  # the dictation key reports to the dialog instead of recording
        try:
            dialog = SelfTestDialog(self.settings, self.window, recorder_factory=self.recorder_factory,
                                    engine_ready=self._engine_ready,
                                    engine_label=models.get(self.settings.recognizer).label)
            self._key_probe = dialog.key_event
            dialog.exec()
        finally:
            self._key_probe = None
            self._settings_open = False

    def finish_onboarding(self) -> None:
        self.window.set_onboarding(False)
        if not self.settings.onboarded:
            self._apply_settings(replace(self.settings, onboarded=True))

    def _refresh_offer(self) -> None:
        """The first-run guide names the better model this computer's GPU could run, while that
        model is not downloaded. Never after the guide: the Models tab marks it from then on."""
        self._offer_due = False
        better = models.upgrade(self.root, self.settings.recognizer) if self.window.onboarding else None
        if self._auto_due and better == models.AUTOMATIC:
            better = None  # the app is about to fetch it by itself: no offer for a moment only
        self.window.show_offer(better)

    def get_offered_model(self) -> None:
        """The button of the first-run guide: fetch the offered model and use it, or stop the
        download that is running."""
        if self.fetch.model:
            self.fetch.stop()
        elif self.window.offered_model:
            self._start_fetch(self.window.offered_model, use=True)

    # ---- model downloads the app runs itself ----

    DISK_SPARE = 1_000_000_000  # bytes of the disk a model download must leave free

    def _set_auto_state(self, state: str, failures: int = 0) -> None:
        self._auto_state = state
        try:
            models.set_download_state(self.root, state, failures)
        except OSError as exc:  # the download still runs; only the next start would not know
            LOGGER.warning("Could not save the state of the model download (%s)", type(exc).__name__)

    def _begin_automatic(self) -> None:
        """A new copy fetches models.AUTOMATIC by itself and then uses it: once per start, when the
        speech engine runs and this computer's GPUs are known. Never for a model this computer is
        not sure to run, and never again after the user stopped it or chose a model."""
        if self.fetch.model:
            return  # a download the user started runs: look again when it has ended
        self._auto_due = False
        self._offer_due = True
        model_id = models.AUTOMATIC
        ranked, current = models.PREFERENCE, self.settings.recognizer
        better = current in ranked and ranked.index(model_id) < ranked.index(current)
        gguf_failed = any(models.get(failed).engine == "gguf" for failed in self._failed_models)
        if better and not gguf_failed and not models.gpus_answered(models.get(model_id).engine):
            # The graphics driver was too slow or failed on this start. That says nothing about
            # this computer, so nothing is ruled out: the question is asked again at the next
            # start, on as many starts as a failed download is tried again.
            LOGGER.info("Model download not started (the graphics check gave no answer on this start)")
            self._automatic_failed()
            return
        if models.installed(self.root, model_id):
            # Already here: a build that came with it, or a download that ended as the app closed.
            if better and model_id not in self._failed_models and models.usable(model_id):
                self._fetch_switch = model_id
            else:
                self._set_auto_state("done")
            return
        if not better or gguf_failed or not models.surely_usable(model_id):
            self._set_auto_state("unsuitable")
            LOGGER.info("Model download not started (%s does not suit this computer)", model_id)
            return
        if not self._start_fetch(model_id, use=True, automatic=True):
            self._automatic_failed()  # the disk is too full

    def _automatic_failed(self) -> None:
        """One more start on which the app's own download did not work, or could not be decided
        because the graphics check gave no answer. It is tried again at the next start, and given
        up after a few: the Models tab keeps offering the model."""
        failures = models.download_failures(self.root) + 1
        self._set_auto_state("failed" if failures >= models.AUTOMATIC_TRIES else "pending", failures)

    def _start_fetch(self, model_id: str, *, use: bool, automatic: bool = False) -> bool:
        """Fetch a model in the background. `use`: start using it when it is here."""
        spec = models.get(model_id)
        name = spec.label.split(" · ")[0]
        missing = max(0, spec.size_bytes - models.downloaded_bytes(self.root, model_id))
        try:
            free = shutil.disk_usage(self.root).free
        except OSError:
            free = None
        if free is not None and free < missing + self.DISK_SPARE:
            self._say_when_idle(f"{name} was not downloaded: it needs {missing / 1e9:.1f} GB of free disk space.")
            return False
        if not self.fetch.start(model_id):
            return False
        self._fetch_use, self._fetch_automatic = use, automatic
        LOGGER.info("Model download started (%s%s)", model_id, ", by the app" if automatic else "")
        if automatic and not self.window.isVisible():
            self.notice(f"Downloading {name} ({spec.size_mb / 1000:.1f} GB), the most accurate model this PC "
                        "can run. Stop it in the tray menu or in Settings → Models.")
        self._show_fetch(now=True)
        return True

    def _show_fetch(self, now: bool = False) -> None:
        """Say which model is being downloaded and how far it is; read from the disk once a second."""
        model_id = self.fetch.model
        if model_id and not now and time.monotonic() - self._fetch_seen < 1.0:
            return
        self._fetch_seen = time.monotonic()
        percent = self.fetch.percent() if model_id else 0
        self.window.show_fetch(model_id, percent)
        for action in (self.fetch_action, self.fetch_stop_action):
            action.setVisible(bool(model_id))
        if model_id:
            name = models.get(model_id).label.split(" · ")[0]
            self.fetch_action.setText(f"Downloading {name} · {percent} %")

    def _say_when_idle(self, message: str) -> None:
        """One sentence about a download, unless a dictation has the word."""
        if self.session.state == State.READY:
            self.set_status(message)

    def _fetch_stopped(self, model_id: str) -> None:
        self._fetch_use = self._fetch_automatic = False
        self._fetch_switch = None
        if model_id == models.AUTOMATIC and self._auto_state == "pending":
            self._set_auto_state("stopped")
        LOGGER.info("Model download stopped (%s)", model_id)
        self._show_fetch(now=True)
        self._offer_due = True
        name = models.get(model_id).label.split(" · ")[0]
        self._say_when_idle(f"The download of {name} is stopped. Start it again any time in Settings → Models.")

    def _fetch_finished(self, model_id: str, ok: bool, problem: str) -> None:
        use, self._fetch_use = self._fetch_use, False
        automatic, self._fetch_automatic = self._fetch_automatic, False
        self._show_fetch(now=True)
        self._refresh_models()
        self._offer_due = True
        name = models.get(model_id).label.split(" · ")[0]
        if not ok:
            # Quiet: one sentence and no dialog. The app tries again at its next start, and gives
            # up after a few starts; the Models tab says what went wrong when the user tries there.
            LOGGER.warning("Model download failed (%s)", model_id)
            if automatic and self._auto_state == "pending":
                self._automatic_failed()
            self._say_when_idle(f"{name} could not be downloaded, so Whistle keeps using "
                                f"{models.get(self.settings.recognizer).label}. "
                                "Download it in Settings → Models when you are online.")
            return
        LOGGER.info("Model download finished (%s)", model_id)
        if use and model_id != self.settings.recognizer:
            self._fetch_switch = model_id  # tick() starts using it as soon as nothing is dictated
        else:
            self._say_when_idle(f"{name} is downloaded. Choose it in Settings → Models.")

    def _use_fetched(self) -> None:
        """Start using a model that was fetched for that. It is the app's own pick again, so one
        that cannot load on this computer falls back to the model below it, as on a first start.
        Only the model is saved, as in _fall_back()."""
        model_id, self._fetch_switch = self._fetch_switch, None
        if model_id == models.AUTOMATIC and self._auto_state == "pending":
            self._set_auto_state("done")
        if model_id == self.settings.recognizer or not models.installed(self.root, model_id):
            return
        LOGGER.info("Using the downloaded model (%s)", model_id)
        self.settings = replace(self.settings, recognizer=model_id, automatic_model=True)
        self._save_model_choice()
        self.window.apply_settings(self.settings)
        self._offer_due = True
        self.session.reset(reload=True)
        self.engine.recognizer = model_id
        name = models.get(model_id).label.split(" · ")[0]
        try:
            self._start_engine()
            self.set_status(f"{name} is downloaded. Loading it…")
        except Exception as exc:
            self.session.fail()
            self.set_status(f"Could not load the downloaded speech model: {exc}")

    def _user_chose_model(self) -> None:
        """The user's own choice of model wins. A download that runs may finish, but nothing is
        switched for them, and the app starts no download by itself any more."""
        self._fetch_use = False
        self._fetch_switch = None
        if self._auto_state == "pending":
            self._set_auto_state("chosen")

    def _languages_chosen(self, codes: list) -> None:
        """Languages ticked in the first-run guide apply at once."""
        if not codes or self.session.state in (State.RECORDING, State.PROCESSING):
            self.window.apply_settings(self.settings)  # put the ticks back as they were
            return
        self._apply_settings(replace(self.settings, spoken_languages=list(codes),
                                     language=codes[0] if len(codes) == 1 else None))

    def cancel(self) -> None:
        processing = self.session.state == State.PROCESSING
        if self.session.state not in (State.RECORDING, State.PROCESSING):
            return
        self._drop_segments()
        if processing and self._pending_post.pop(self.session.request_id or "", None) is not None:
            # Recognition already finished; only post-processing is running. Its late
            # result is ignored, and the loaded model can stay as it is.
            self.indicator.hide()
            self.session.reset()
            self.set_status("Cancelled. Ready.")
            LOGGER.info("Dictation cancelled during post-processing")
            return
        self.close_recorder()
        self.indicator.hide()
        self.session.reset(reload=processing)
        if processing:
            try:
                self._start_engine()  # Destroy worker; cancelled calls cannot later inject text.
                self.set_status("Cancelled. Reloading speech engine…")
            except Exception as exc:
                self.session.fail()
                self.set_status(f"Cancelled. Could not reload speech engine: {exc}")
        else:
            self.set_status("Cancelled. Ready.")
        LOGGER.info("Dictation cancelled")

    def retry(self) -> None:
        if self.session.state != State.ERROR:
            return
        self.session.reset(reload=True)
        try:
            self._start_engine()
            self.set_status("Reloading local speech engine…")
        except Exception as exc:
            self.session.fail()
            self.set_status(f"Could not restart engine: {exc}")

    def copy(self) -> None:
        text = self.window.transcript.toPlainText()
        if text:
            self.application.clipboard().setText(text)
            self.set_status("Transcript copied to clipboard.")

    def clear(self) -> None:
        self.history.clear()
        self.window.transcript.clear()
        self.window.details.clear()
        self.window.show_last("")
        self._show_history()
        self.set_status("Transcript cleared.")

    def edit_settings(self, _checked: bool = False, *, download: str | None = None) -> None:
        """Open Settings. `download` opens it on the Models tab, fetching that model."""
        if self._settings_open or self.session.state in (State.RECORDING, State.PROCESSING):
            return
        self._settings_open = True
        opened_with = self.settings.recognizer
        try:
            options = {"download": download} if download else {}
            dialog = SettingsDialog(self.settings, self.window, self.root, fetch=self.fetch, **options)
            accepted = dialog.exec()
        finally:
            self._settings_open = False
        self._refresh_models()  # downloads or removals may have happened in the dialog
        self._offer_due = True
        self._update_history_controls()
        if not accepted or dialog.result_settings is None:
            return
        wanted = getattr(dialog, "start_with_windows", None)
        if isinstance(wanted, bool) and wanted != system.autostart_enabled(self.root):
            try:
                system.set_autostart(wanted, system.autostart_command(self.root))
            except OSError as exc:
                QMessageBox.warning(self.window, "Start with Windows", f"Could not change it: {exc}")
        wanted = getattr(dialog, "in_start_menu", None)
        if isinstance(wanted, bool) and wanted != system.start_menu_enabled(self.root):
            try:
                system.set_start_menu(wanted, self.root)
            except OSError as exc:
                QMessageBox.warning(self.window, "Start menu", f"Could not change it: {exc}")
        chosen = dialog.result_settings
        picked = chosen.recognizer != opened_with
        if not picked:
            # The model was not touched in the dialog: keep the one running now, which a
            # first-start fallback may have replaced while the dialog was open.
            chosen = replace(chosen, recognizer=self.settings.recognizer)
        self._apply_settings(chosen, chose_model=picked)

    def _apply_settings(self, new, chose_model: bool | None = None) -> None:
        """Save and apply settings, keeping the previous shortcut if the new one fails.

        `chose_model` says the user picked the model (by default: when it changed). Only that ends
        an automatic first-start pick; any other save keeps it automatic."""
        old = self.settings
        if chose_model is None:
            chose_model = new.recognizer != old.recognizer
        if chose_model:
            self._user_chose_model()
        new = replace(new, automatic_model=old.automatic_model and not chose_model)
        new_listener = None
        try:
            if new.hotkey != old.hotkey or self._hotkey_error:
                new_listener = self._make_hotkey(new.hotkey)
                new_listener.start()  # Keep the old shortcut if registration fails.
            save_settings(self.settings_path, new)
        except Exception as exc:
            if new_listener:
                new_listener.stop()
            QMessageBox.warning(self.window, "Settings not saved", str(exc))
            return
        if new_listener:
            self.hotkey.stop()
            self.hotkey = new_listener
            self._hotkey_error = None
        self.settings = new
        if (new.theme, new.design) != (old.theme, old.design):
            self._wear()
        if new.design != old.design:
            self.window.wear_design()
            self.indicator.restyle()
        self._sync_design_menu()
        self.window.apply_settings(new)
        self._offer_due = True
        self.indicator.position = new.overlay
        self.history.configure(new.history_size, self._history_path(new),
                               stale_path=self._history_path_for(self.root))
        self._sync_standby()
        if (new.ai_cleanup, new.ai_hotkey) != (old.ai_cleanup, old.ai_hotkey):
            self._sync_ai_hotkey()
        if new.paste_last_hotkey != old.paste_last_hotkey:
            self._sync_paste_last_hotkey()
        self._show_history()
        if new.recognizer != old.recognizer:
            self.session.reset(reload=True)
            self.engine.recognizer = new.recognizer
            try:
                self._start_engine()
                self.set_status(f"Loading {models.get(new.recognizer).label}…")
            except Exception as exc:
                self.session.fail()
                self.set_status(f"Could not load the selected speech model: {exc}")
            return
        self.set_status("Settings saved.")

    def quit(self) -> None:
        self.window.quitting = True
        self.shutdown()
        self.application.quit()

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.timer.stop()
        self.session.close()
        self.hotkey.stop()
        self._sync_cancel_key(False)
        self._stop_ai_hotkey()
        self._stop_paste_last_hotkey()
        self._unmute()
        self.recorder = None if self.recorder is self.standby else self.recorder
        self._sync_standby()  # _closed is set, so this closes the always-on microphone
        for restore in list(self._restores):  # give the user's clipboard back before exiting
            self._run_restore(restore)
        self._pending_post.clear()
        self.close_recorder()
        self.side.cancel()
        self.fetch.close()  # a download goes on from what is on disk at the next start
        self._close_engine()
        self.indicator.close()
        self.tray.hide()
        self.window.quitting = True
        self.window.close()
        LOGGER.info("Application stopped")
