"""Tray controller with explicit capture, inference, cancellation, and focus boundaries."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .audio import MicrophoneRecorder
from .clipboard import RESTORE_DELAY_MS, paste_text, send_keys
from .config import HOLD_THRESHOLD_SECONDS, load_settings, save_settings
from .engine import EngineService
from .feedback import play_cue
from . import models
from .history import History, HistoryEntry
from .session import Session, State
from .sidecar import SideRunner
from .ui import Indicator, MainWindow, SettingsDialog, VoiceCheckDialog, tray_icon
from . import system
from .postprocess import postprocess
from .win32 import KEYEVENTF_KEYUP, GlobalHotkey, capture_target, insert_text

LOGGER = logging.getLogger("whistle_dictation")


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


class TrayApplication(QObject):
    shortcut_pressed = Signal()
    shortcut_released = Signal(float)
    cancel_pressed = Signal()
    ai_pressed = Signal()
    ai_released = Signal(float)
    postprocessed = Signal(str, str, str)

    def __init__(self, application: QApplication, root: Path, *, hidden: bool = False,
                 engine=None, recorder_factory=MicrophoneRecorder, hotkey_override: str | None = None,
                 side_engine_factory=None):
        super().__init__()
        self.application = application
        self.root = root
        self.settings_path = root / "data" / "settings.json"
        self.settings = load_settings(self.settings_path)
        if hotkey_override:
            self.settings = replace(self.settings, hotkey=hotkey_override).validate()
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
        self.window = MainWindow()
        self.window.apply_settings(self.settings)
        self.indicator = Indicator()
        self.indicator.position = self.settings.overlay
        # Escape is registered only while a dictation can be cancelled (see _sync_cancel_key).
        self.cancel_hotkey = None
        self.tray = QSystemTrayIcon(tray_icon(), self)
        self.tray.setToolTip("Whistle Dictation")
        self.menu = QMenu()
        self.open_action = self.menu.addAction("Open Whistle Dictation")
        self.status_action = self.menu.addAction("Preparing engine…")
        self.status_action.setEnabled(False)
        self.menu.addSeparator()
        self.cancel_action = self.menu.addAction("Cancel dictation")
        self.copy_action = self.menu.addAction("Copy last transcript")
        self.clear_action = self.menu.addAction("Clear transcript")
        self.settings_action = self.menu.addAction("Settings…")
        self.retry_action = self.menu.addAction("Retry engine")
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
        self.window.retry_button.clicked.connect(self.retry)
        self.window.copy_button.clicked.connect(self.copy)
        self.window.clear_button.clicked.connect(self.clear)
        self.window.delete_button.clicked.connect(self.delete_entry)
        self.window.rerun_button.clicked.connect(self.retranscribe)
        self.window.voice_button.clicked.connect(self.voice_check)
        self.window.history_list.currentItemChanged.connect(lambda *_: self._show_selected())
        self._refresh_models()
        self._show_history()
        self._sync_standby()
        self.shortcut_pressed.connect(self._shortcut_pressed)
        self.shortcut_released.connect(self._shortcut_released)
        self.cancel_pressed.connect(self.cancel)
        self.ai_pressed.connect(self._ai_shortcut_pressed)
        self.ai_released.connect(self._shortcut_released)
        self.postprocessed.connect(self._postprocessed)
        self.ai_hotkey = None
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
        try:
            self._start_engine()
        except Exception:
            self.hotkey.stop()
            self._stop_ai_hotkey()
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
        if self._hotkey_error:
            message += " Shortcut unavailable — choose another in Settings."
        self.window.status.setText(message)
        self.status_action.setText(message)
        self.tray.setToolTip(f"Whistle Dictation · {message[:100]}")
        active = self.session.state in (State.RECORDING, State.PROCESSING)
        ready = self.session.state == State.READY
        recording = self.session.state == State.RECORDING
        has_text = bool(self.window.transcript.toPlainText())
        self.window.preview_button.setEnabled(ready or recording)
        self.window.preview_button.setText("Stop recording" if recording else "Test microphone")
        self.window.cancel_button.setEnabled(active)
        self.cancel_action.setEnabled(active)
        self.window.settings_button.setEnabled(not active)
        self.settings_action.setEnabled(not active)
        self.window.retry_button.setEnabled(self.session.state == State.ERROR)
        self.retry_action.setEnabled(self.session.state == State.ERROR)
        self.copy_action.setEnabled(has_text)
        self.window.copy_button.setEnabled(has_text)
        self.clear_action.setEnabled(has_text)
        self.window.clear_button.setEnabled(has_text)
        self.tray.setIcon(tray_icon("#ff7979" if recording else "#74dbca"))
        self._sync_cancel_key(active)
        if not recording:
            self._unmute()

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
        self.tray.showMessage("Whistle Dictation", message, QSystemTrayIcon.MessageIcon.Information, 4000)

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

    def _make_hotkey(self, spec: str):
        return GlobalHotkey(spec, self.shortcut_pressed.emit, on_release=self.shortcut_released.emit)

    def _shortcut_pressed(self) -> None:
        was_recording = self.session.state == State.RECORDING
        self._held_request = None
        self.toggle()
        if not was_recording and self.session.state == State.RECORDING:
            self._held_request = self.session.request_id

    def _sync_ai_hotkey(self) -> None:
        """Hold the AI shortcut only while AI clean-up is in shortcut mode."""
        self._stop_ai_hotkey()
        if self.settings.ai_cleanup != "shortcut" or self._closed:
            return
        listener = GlobalHotkey(self.settings.ai_hotkey, self.ai_pressed.emit,
                                on_release=self.ai_released.emit, identifier=3)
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

    def _ai_shortcut_pressed(self) -> None:
        """Like the dictation shortcut, but the recording it starts or stops gets AI clean-up."""
        if self.session.state == State.RECORDING and self.session.request_id:
            self._ai_requests.add(self.session.request_id)
        self._shortcut_pressed()
        if self.session.state == State.RECORDING and self.session.request_id:
            self._ai_requests.add(self.session.request_id)

    def _shortcut_released(self, held_seconds: float) -> None:
        """Hold-to-talk: stop on release, unless a short tap locked recording on."""
        request, self._held_request = self._held_request, None
        mode = self.settings.shortcut_mode
        if (request is None or mode == "toggle" or self.session.state != State.RECORDING
                or self.session.request_id != request):
            return
        if mode == "push_to_talk" or held_seconds >= HOLD_THRESHOLD_SECONDS:
            self.stop_recording()
        else:
            self.set_status("Listening — press the shortcut again to stop.")

    def _listening_message(self, preview: bool) -> str:
        if preview or self.settings.shortcut_mode == "toggle":
            return "Listening — press the shortcut again to stop."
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
            target = None if preview else capture_target()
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
            self.set_status(self._listening_message(preview))
            if self.settings.mute_while_recording:
                # Let the start cue finish before muting the speakers.
                QTimer.singleShot(250 if self.settings.audio_feedback else 0, self._mute_for_recording)
            self.indicator.display("● Listening", self.application.primaryScreen(), meter=True)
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

    def stop_recording(self) -> None:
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
            if self._engine_ready:
                self.engine.submit(self.session.request_id, captured, self.record_settings)
                self.set_status("Transcribing locally…")
            else:
                self._queued = (self.session.request_id, captured, self.record_settings)
                self.set_status("Loading the speech model; your dictation is transcribed as soon as it is ready.")
            self.indicator.display("Processing your dictation…", self.application.primaryScreen())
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
        self.side.poll()
        self._maybe_unload()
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
        self.indicator.label.setText(f"● Listening  {elapsed:.0f}s{hint}")
        self.indicator.meter.set_level(recorder.level, clipping)

    def handle_event(self, message: dict) -> None:
        kind = message["kind"]
        if kind == "ready":
            self._engine_ready = True
            self.session.ready()
            LOGGER.info("Speech engine ready (%s)", self.engine.recognizer)
            queued, self._queued = self._queued, None
            if queued is not None and self.session.accepts(queued[0]):
                try:
                    self.engine.submit(*queued)
                    self.set_status("Transcribing locally…")
                except Exception as exc:
                    self.handle_event({"kind": "error", "request_id": queued[0], "message": str(exc)})
            elif self.session.state == State.READY:
                self.set_status("Ready — click your textbox and press the shortcut.")
            return
        if kind == "error":
            request_id = message.get("request_id")
            if request_id is not None and not self.session.accepts(request_id):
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
        pending = {"request_id": message["request_id"], "text": text,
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
            self.indicator.display(label, self.application.primaryScreen())
            threading.Thread(target=self._post_worker, name="whistle-postprocess", daemon=True,
                             args=(pending["request_id"], text, settings, use_ai)).start()
            return
        self._complete(pending)

    def _start_engine(self) -> None:
        self._engine_ready = False
        self.engine.start()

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
                if self.record_settings.insert_method == "paste":
                    self._schedule_restore(paste_text(text + suffix, target))
                else:
                    insert_text(text + suffix, target)
                self.set_status("Text inserted. Ready for your next dictation.")
                LOGGER.info("Dictation inserted (%d characters, %s)", len(text), self.record_settings.insert_method)
                self._auto_submit(target, notes)
            except Exception as exc:
                notes.append("not inserted")
                self.set_status(f"Text kept for copying: {exc}")
                self.notice("Text was not fully inserted. Open the app to review and copy the transcript.")
                LOGGER.warning("Insertion stopped (%s)", type(exc).__name__)
        self.session.target = None
        self.session.request_id = None
        if text:
            audio = pending.get("audio")
            entry = HistoryEntry(text=text, raw_text=pending["raw_text"],
                                 model=self.record_settings.recognizer,
                                 processing_seconds=pending["seconds"],
                                 audio_seconds=audio.duration if audio is not None else 0.0,
                                 note="; ".join(notes), audio=audio)
            self.history.add(entry)
            self._show_history(entry.id)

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
        if accepted and chosen and chosen != self.settings.recognizer:
            from dataclasses import replace as replace_settings
            self._apply_settings(replace_settings(self.settings, recognizer=chosen))

    def cancel(self) -> None:
        processing = self.session.state == State.PROCESSING
        if self.session.state not in (State.RECORDING, State.PROCESSING):
            return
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
        self._show_history()
        self.set_status("Transcript cleared.")

    def edit_settings(self) -> None:
        if self._settings_open or self.session.state in (State.RECORDING, State.PROCESSING):
            return
        self._settings_open = True
        try:
            dialog = SettingsDialog(self.settings, self.window, self.root)
            accepted = dialog.exec()
        finally:
            self._settings_open = False
        self._refresh_models()  # downloads or removals may have happened in the dialog
        self._update_history_controls()
        if not accepted or dialog.result_settings is None:
            return
        wanted = getattr(dialog, "start_with_windows", None)
        if isinstance(wanted, bool) and wanted != system.autostart_enabled():
            try:
                system.set_autostart(wanted, system.autostart_command(self.root))
            except OSError as exc:
                QMessageBox.warning(self.window, "Start with Windows", f"Could not change it: {exc}")
        self._apply_settings(dialog.result_settings)

    def _apply_settings(self, new) -> None:
        """Save and apply settings, keeping the previous shortcut if the new one fails."""
        old = self.settings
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
        self.window.apply_settings(new)
        self.indicator.position = new.overlay
        self.history.configure(new.history_size, self._history_path(new),
                               stale_path=self._history_path_for(self.root))
        self._sync_standby()
        if (new.ai_cleanup, new.ai_hotkey) != (old.ai_cleanup, old.ai_hotkey):
            self._sync_ai_hotkey()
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
        self._unmute()
        self.recorder = None if self.recorder is self.standby else self.recorder
        self._sync_standby()  # _closed is set, so this closes the always-on microphone
        for restore in list(self._restores):  # give the user's clipboard back before exiting
            self._run_restore(restore)
        self._pending_post.clear()
        self.close_recorder()
        self.side.cancel()
        self._close_engine()
        self.indicator.close()
        self.tray.hide()
        self.window.quitting = True
        self.window.close()
        LOGGER.info("Application stopped")
