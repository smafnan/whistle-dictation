"""Offscreen controller regressions; never open a microphone or inject keystrokes."""

from __future__ import annotations

import os
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from whistle_dictation import app as app_module  # noqa: E402
from whistle_dictation.audio import CapturedAudio  # noqa: E402
from whistle_dictation.config import Settings  # noqa: E402
from whistle_dictation.session import State  # noqa: E402
from whistle_dictation.win32 import FocusTarget, NativeError  # noqa: E402


class FakeHotkey:
    def __init__(self, spec, on_trigger, on_release=None, **options):
        self.spec = spec
        self.on_trigger = on_trigger
        self.on_release = on_release
        self.options = options
        self.started = False
        self.start_calls = 0
        self.stop_calls = 0
        self.start_error = None

    def start(self):
        self.start_calls += 1
        if self.start_error:
            raise self.start_error
        self.started = True

    def stop(self):
        self.stop_calls += 1
        self.started = False


class FakeEngine:
    def __init__(self):
        self.start_calls = 0
        self.close_calls = 0
        self.start_error = None
        self.submissions = []
        self.events = []
        self.poll_error = None

    def start(self):
        self.start_calls += 1
        if self.start_error:
            raise self.start_error

    def close(self):
        self.close_calls += 1

    def submit(self, request_id, captured, settings):
        self.submissions.append((request_id, captured, settings))

    def poll(self):
        if self.poll_error:
            raise self.poll_error
        events, self.events = self.events, []
        return events


class FakeRecorder:
    def __init__(self, device=None, max_seconds=300, preroll_seconds=0.0):
        self.device = device
        self.max_seconds = max_seconds
        self.preroll_seconds = preroll_seconds
        self.standby_opened = 0
        self.discard_calls = 0
        self.open_error = None
        self.held = False
        self.start_calls = 0
        self.stop_calls = 0
        self.close_calls = 0
        self.start_error = None
        self.stop_error = None
        self.close_error = None
        self.elapsed = 1.0
        self.limit_reached = False
        self.level = 0.0
        self.loudest = 0.1
        self.clipped = 0
        self.captured = CapturedAudio(np.zeros(16000, dtype=np.float32), 16000)

    def start(self):
        self.start_calls += 1
        self.held = True
        if self.start_error:
            raise self.start_error

    def stop(self):
        self.stop_calls += 1
        if self.stop_error:
            raise self.stop_error
        self.held = False
        return self.captured

    def close(self):
        self.close_calls += 1
        self.held = False
        if self.close_error:
            raise self.close_error

    def open_standby(self):
        if self.open_error:
            raise self.open_error
        self.standby_opened += 1

    def discard(self):
        self.discard_calls += 1
        self.held = False


@pytest.fixture(scope="session")
def qt_application():
    application = QApplication.instance() or QApplication(["whistle-controller-tests"])
    application.setQuitOnLastWindowClosed(False)
    return application


@pytest.fixture
def harness(monkeypatch, tmp_path, qt_application):
    hotkeys = []
    recorders = []
    controllers = []
    engine = FakeEngine()
    hotkey_state = SimpleNamespace(error=None)
    target = FocusTarget(100, 101, 42)
    capture = Mock(return_value=target)
    insertion = Mock()

    def make_hotkey(spec, callback, on_release=None, **options):
        hotkey = FakeHotkey(spec, callback, on_release, **options)
        hotkey.start_error = hotkey_state.error
        hotkeys.append(hotkey)
        return hotkey

    def make_recorder(**kwargs):
        recorder = FakeRecorder(**kwargs)
        recorders.append(recorder)
        return recorder

    monkeypatch.setattr(app_module, "GlobalHotkey", make_hotkey)
    monkeypatch.setattr(app_module, "capture_target", capture)
    monkeypatch.setattr(app_module, "insert_text", insertion)
    # Tests must never read or write the real Run key.
    autostart_writes = []
    monkeypatch.setattr(app_module.system, "autostart_enabled", lambda: False)
    monkeypatch.setattr(app_module.system, "set_autostart",
                        lambda wanted, command: autostart_writes.append((wanted, command)))
    cues = Mock()
    monkeypatch.setattr(app_module, "play_cue", cues)

    def build(*, ready=True, hotkey_override=None):
        controller = app_module.TrayApplication(
            qt_application, tmp_path, hidden=True, engine=engine, recorder_factory=make_recorder,
            hotkey_override=hotkey_override,
        )
        controllers.append(controller)
        controller.timer.stop()
        controller.notice = Mock()
        if ready:
            engine.events.append({"kind": "ready"})
            controller.tick()
        return controller

    yield SimpleNamespace(
        build=build, engine=engine, hotkeys=hotkeys, recorders=recorders,
        target=target, capture=capture, insertion=insertion, qt=qt_application,
        monkeypatch=monkeypatch, hotkey_state=hotkey_state, cues=cues,
        autostart_writes=autostart_writes,
    )

    for controller in controllers:
        controller.shutdown()
        controller.window.deleteLater()
        controller.indicator.deleteLater()
        controller.menu.deleteLater()
        controller.deleteLater()
    qt_application.processEvents()


def begin_processing(controller, *, preview=False):
    controller.toggle(preview=preview)
    assert controller.session.state == State.RECORDING
    request_id = controller.session.request_id
    controller.toggle()
    assert controller.session.state == State.PROCESSING
    return request_id


def result(request_id, text="Hello world."):
    return {"kind": "result", "request_id": request_id, "text": text, "seconds": 0.25, "chunks": 1}


def test_preview_displays_transcript_without_capturing_target_or_inserting(harness):
    controller = harness.build()
    request_id = begin_processing(controller, preview=True)
    harness.engine.events.append(result(request_id))
    controller.tick()

    harness.capture.assert_not_called()
    harness.insertion.assert_not_called()
    assert controller.window.transcript.toPlainText() == "Hello world."
    assert "Microphone test complete" in controller.window.status.text()
    assert controller.session.state == State.READY
    assert not harness.recorders[0].held


def test_dictation_uses_original_target_and_inserts_exactly_once(harness):
    controller = harness.build()
    request_id = begin_processing(controller)
    original_settings = controller.record_settings
    completed = result(request_id)
    controller.handle_event(completed)
    controller.handle_event(completed)

    harness.capture.assert_called_once_with()
    harness.insertion.assert_called_once_with("Hello world. ", harness.target)
    assert harness.engine.submissions[0][0] == request_id
    assert harness.engine.submissions[0][2] is original_settings
    assert controller.session.state == State.READY
    assert controller.session.target is None
    assert controller.session.request_id is None


def test_settings_snapshot_controls_trailing_space(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, trailing_space=False)
    request_id = begin_processing(controller)
    controller.settings = replace(controller.settings, trailing_space=True)
    controller.handle_event(result(request_id))

    harness.insertion.assert_called_once_with("Hello world.", harness.target)


def test_cancelled_request_cannot_insert_even_after_engine_becomes_ready(harness):
    controller = harness.build()
    request_id = begin_processing(controller)
    controller.cancel()
    assert controller.session.state == State.LOADING
    assert harness.engine.start_calls == 2
    controller.handle_event(result(request_id, "Cancelled secret"))
    controller.handle_event({"kind": "ready"})
    controller.handle_event(result(request_id, "Cancelled secret"))

    harness.insertion.assert_not_called()
    assert controller.window.transcript.toPlainText() == ""
    assert controller.session.state == State.READY


def test_stale_result_does_not_overwrite_new_recording(harness):
    controller = harness.build()
    old_id = begin_processing(controller)
    controller.cancel()
    controller.handle_event({"kind": "ready"})
    new_id = begin_processing(controller)
    controller.handle_event(result(old_id, "Old request"))
    assert controller.session.state == State.PROCESSING
    assert controller.session.request_id == new_id
    assert controller.window.transcript.toPlainText() == ""
    controller.handle_event(result(new_id, "New request"))

    harness.insertion.assert_called_once_with("New request ", harness.target)


@pytest.mark.parametrize("failure", ["focused field changed", "Windows blocked input"])
def test_insertion_failure_keeps_transcript_for_copying(harness, failure):
    controller = harness.build()
    request_id = begin_processing(controller)
    harness.insertion.side_effect = NativeError(failure)
    controller.handle_event(result(request_id))

    assert controller.window.transcript.toPlainText() == "Hello world."
    assert "Text kept for copying" in controller.window.status.text()
    assert failure in controller.window.status.text()
    assert controller.window.copy_button.isEnabled()
    assert controller.session.state == State.READY
    controller.handle_event(result(request_id))
    assert harness.insertion.call_count == 1


def test_microphone_overflow_prevents_auto_insertion(harness):
    controller = harness.build()
    controller.toggle()
    harness.recorders[0].captured = replace(harness.recorders[0].captured, overflow=True)
    request_id = controller.session.request_id
    controller.toggle()
    controller.handle_event(result(request_id))

    harness.insertion.assert_not_called()
    assert controller.window.transcript.toPlainText() == "Hello world."
    assert "lost audio" in controller.window.status.text()
    assert controller.session.state == State.READY


def test_empty_result_does_not_insert_or_add_space(harness):
    controller = harness.build()
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, ""))

    harness.insertion.assert_not_called()
    assert "No speech detected" in controller.window.status.text()
    assert not controller.window.copy_button.isEnabled()


def test_worker_error_requires_retry_and_ignores_old_result(harness):
    controller = harness.build()
    request_id = begin_processing(controller)
    controller.handle_event({"kind": "error", "request_id": request_id, "message": "Engine unavailable"})
    assert controller.session.state == State.ERROR
    assert harness.engine.close_calls == 1
    assert controller.window.retry_button.isEnabled()
    controller.handle_event(result(request_id))
    harness.insertion.assert_not_called()
    controller.retry()
    assert controller.session.state == State.LOADING
    assert harness.engine.start_calls == 2
    controller.handle_event({"kind": "ready"})
    assert controller.session.state == State.READY


def test_retry_failure_returns_to_error(harness):
    controller = harness.build()
    controller.handle_event({"kind": "error", "request_id": None, "message": "Worker failed"})
    harness.engine.start_error = RuntimeError("Restart failed")
    controller.retry()

    assert controller.session.state == State.ERROR
    assert "Restart failed" in controller.window.status.text()
    assert controller.window.retry_button.isEnabled()


def test_settings_disabled_and_dialog_guarded_during_active_session(harness):
    controller = harness.build()
    settings_dialog = Mock()
    harness.monkeypatch.setattr(app_module, "SettingsDialog", settings_dialog)
    controller.toggle()
    assert not controller.settings_action.isEnabled()
    assert not controller.window.settings_button.isEnabled()
    controller.edit_settings()
    controller.toggle()
    assert not controller.settings_action.isEnabled()
    assert not controller.window.settings_button.isEnabled()
    controller.edit_settings()

    settings_dialog.assert_not_called()


def test_clear_transcript_preserves_active_request_and_control_state(harness):
    controller = harness.build()
    controller.window.transcript.setPlainText("Previous transcript")
    request_id = begin_processing(controller)
    controller.clear()

    assert controller.window.transcript.toPlainText() == ""
    assert controller.session.state == State.PROCESSING
    assert controller.session.request_id == request_id
    assert controller.session.target is harness.target
    assert not controller.window.settings_button.isEnabled()
    assert not controller.window.preview_button.isEnabled()
    assert controller.window.cancel_button.isEnabled()


def test_capture_failure_never_opens_microphone(harness):
    controller = harness.build()
    harness.capture.side_effect = NativeError("No focused field")
    controller.toggle()

    assert not harness.recorders
    assert controller.session.state == State.READY
    assert "No focused field" in controller.window.status.text()
    harness.insertion.assert_not_called()


def test_stop_failure_closes_microphone_and_restores_ready(harness):
    controller = harness.build()
    controller.toggle()
    recorder = harness.recorders[0]
    recorder.stop_error = RuntimeError("Device disappeared")
    controller.toggle()

    assert not recorder.held
    assert recorder.close_calls == 1
    assert controller.recorder is None
    assert controller.session.state == State.READY
    assert not harness.engine.submissions


def test_short_recording_discards_audio_without_engine_submission(harness):
    controller = harness.build()
    controller.toggle()
    harness.recorders[0].captured = CapturedAudio(np.zeros(100, dtype=np.float32), 16000)
    controller.toggle()

    assert controller.session.state == State.READY
    assert "too short" in controller.window.status.text()
    assert not harness.engine.submissions
    harness.insertion.assert_not_called()


def test_capacity_limit_stops_recording_and_submits_once(harness):
    controller = harness.build()
    controller.toggle()
    harness.recorders[0].limit_reached = True
    controller.tick()
    controller.tick()

    assert controller.session.state == State.PROCESSING
    assert harness.recorders[0].stop_calls == 1
    assert len(harness.engine.submissions) == 1
    assert not harness.recorders[0].held


def test_shutdown_releases_microphone_hotkey_and_engine_once(harness):
    controller = harness.build()
    controller.toggle()
    recorder = harness.recorders[0]
    controller.shutdown()
    controller.shutdown()

    assert not recorder.held
    assert recorder.close_calls == 1
    assert harness.hotkeys[0].stop_calls == 1
    assert harness.engine.close_calls == 1
    assert controller.session.state == State.CLOSED
    assert not controller.timer.isActive()
    controller.toggle()
    controller.handle_event(result("closed-request"))
    harness.insertion.assert_not_called()


def test_constructor_failure_releases_hotkey_and_engine(harness):
    harness.engine.start_error = RuntimeError("Engine startup failed")
    with pytest.raises(RuntimeError, match="Engine startup failed"):
        harness.build(ready=False)

    assert harness.hotkeys[0].start_calls == 1
    assert harness.hotkeys[0].stop_calls == 1
    assert not harness.hotkeys[0].started
    assert harness.engine.close_calls == 1
    assert not harness.recorders


def test_engine_communication_failure_while_recording_releases_microphone(harness):
    controller = harness.build()
    controller.toggle()
    recorder = harness.recorders[0]
    harness.engine.poll_error = RuntimeError("Worker process disappeared")
    controller.tick()

    assert controller.session.state == State.ERROR
    assert not recorder.held
    assert controller.recorder is None
    harness.insertion.assert_not_called()


def test_cancel_processing_handles_worker_restart_failure(harness):
    controller = harness.build()
    request_id = begin_processing(controller)
    harness.engine.start_error = RuntimeError("Worker restart failed")
    controller.cancel()

    assert controller.session.state == State.ERROR
    assert "Worker restart failed" in controller.window.status.text()
    controller.handle_event(result(request_id))
    harness.insertion.assert_not_called()


def test_global_worker_error_closes_active_microphone(harness):
    controller = harness.build()
    controller.toggle()
    recorder = harness.recorders[0]
    controller.handle_event({"kind": "error", "request_id": None, "message": "Worker exited"})

    assert controller.session.state == State.ERROR
    assert not recorder.held
    assert controller.recorder is None
    assert recorder.close_calls == 1


def test_cancel_recording_handles_microphone_close_failure(harness):
    controller = harness.build()
    controller.toggle()
    recorder = harness.recorders[0]
    recorder.close_error = RuntimeError("Microphone close failed")
    controller.cancel()

    assert not recorder.held
    assert controller.recorder is None
    assert controller.session.state == State.READY
    assert controller.session.target is None
    assert controller.session.request_id is None
    harness.insertion.assert_not_called()


def test_failed_hotkey_registration_keeps_preview_and_settings_available(harness):
    harness.hotkey_state.error = NativeError("Shortcut is occupied")
    controller = harness.build()

    assert controller._hotkey_error == "Shortcut is occupied"
    assert harness.engine.start_calls == 1
    assert harness.hotkeys[0].stop_calls == 1
    assert controller.session.state == State.READY
    assert controller.window.settings_button.isEnabled()
    assert controller.window.preview_button.isEnabled()
    assert "Shortcut unavailable" in controller.window.status.text()
    request_id = begin_processing(controller, preview=True)
    controller.handle_event(result(request_id))
    harness.insertion.assert_not_called()


def test_settings_can_recover_previously_failed_hotkey_registration(harness):
    harness.hotkey_state.error = NativeError("Shortcut is occupied")
    controller = harness.build()
    harness.hotkey_state.error = None
    replacement = replace(controller.settings, hotkey="Ctrl+Alt+Shift+F24")
    dialog = SimpleNamespace(exec=lambda: 1, result_settings=replacement)
    harness.monkeypatch.setattr(app_module, "SettingsDialog", Mock(return_value=dialog))
    controller.edit_settings()

    assert controller._hotkey_error is None
    assert controller.hotkey is harness.hotkeys[1]
    assert controller.hotkey.started
    assert controller.settings.hotkey == "Ctrl+Alt+Shift+F24"
    assert controller.settings_path.is_file()
    assert "Shortcut unavailable" not in controller.window.status.text()


def test_settings_hotkey_conflict_preserves_registered_shortcut(harness):
    controller = harness.build()
    original_hotkey = controller.hotkey
    original_settings = controller.settings
    harness.hotkey_state.error = NativeError("Replacement shortcut is occupied")
    replacement = replace(original_settings, hotkey="Ctrl+Alt+Shift+F24")
    dialog = SimpleNamespace(exec=lambda: 1, result_settings=replacement)
    warning = Mock()
    harness.monkeypatch.setattr(app_module, "SettingsDialog", Mock(return_value=dialog))
    harness.monkeypatch.setattr(app_module.QMessageBox, "warning", warning)
    controller.edit_settings()

    assert controller.hotkey is original_hotkey
    assert original_hotkey.started
    assert original_hotkey.stop_calls == 0
    assert controller.settings is original_settings
    assert not controller.settings_path.exists()
    assert harness.hotkeys[1].stop_calls == 1
    warning.assert_called_once()


def test_hotkey_override_is_validated_and_not_saved(harness):
    controller = harness.build(hotkey_override="Ctrl+Alt+Shift+F24")

    assert controller.settings.hotkey == "Ctrl+Alt+Shift+F24"
    assert harness.hotkeys[0].spec == "Ctrl+Alt+Shift+F24"
    assert not controller.settings_path.exists()


def test_shortcut_cannot_start_recording_inside_modal_settings_dialog(harness):
    controller = harness.build()

    def execute_dialog():
        # QDialog.exec() keeps Qt signals flowing, including the global shortcut.
        controller.shortcut_pressed.emit()
        assert controller.session.state == State.READY
        return 1

    dialog = SimpleNamespace(exec=execute_dialog, result_settings=replace(controller.settings, language="de"))
    harness.monkeypatch.setattr(app_module, "SettingsDialog", Mock(return_value=dialog))
    controller.edit_settings()

    harness.capture.assert_not_called()
    assert not harness.recorders
    assert controller.session.state == State.READY
    assert controller.settings.language == "de"


def test_modal_settings_dialog_cannot_open_a_second_settings_dialog(harness):
    controller = harness.build()

    def execute_dialog():
        controller.edit_settings()
        return 0

    dialog = SimpleNamespace(exec=execute_dialog, result_settings=None)
    factory = Mock(return_value=dialog)
    harness.monkeypatch.setattr(app_module, "SettingsDialog", factory)
    controller.edit_settings()

    factory.assert_called_once_with(controller.settings, controller.window, controller.root)
    assert not harness.recorders


def press(controller):
    controller._shortcut_pressed()


def release(controller, held):
    controller._shortcut_released(held)


def test_hold_or_toggle_long_press_stops_on_release(harness):
    controller = harness.build()
    assert controller.settings.shortcut_mode == "hold_or_toggle"
    press(controller)
    assert controller.session.state == State.RECORDING
    release(controller, 0.8)
    assert controller.session.state == State.PROCESSING
    assert len(harness.engine.submissions) == 1


def test_hold_or_toggle_tap_keeps_recording_until_next_press(harness):
    controller = harness.build()
    press(controller)
    release(controller, 0.1)
    assert controller.session.state == State.RECORDING
    assert "press the shortcut again" in controller.window.status.text()
    press(controller)
    assert controller.session.state == State.PROCESSING
    release(controller, 0.9)  # release of the stopping press must not affect anything
    assert controller.session.state == State.PROCESSING
    assert len(harness.engine.submissions) == 1


def test_push_to_talk_stops_on_any_release(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, shortcut_mode="push_to_talk")
    press(controller)
    release(controller, 0.1)
    assert controller.session.state == State.PROCESSING


def test_toggle_mode_ignores_release(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, shortcut_mode="toggle")
    press(controller)
    release(controller, 2.0)
    assert controller.session.state == State.RECORDING


@pytest.mark.parametrize("interruption", ["cancel", "capacity"])
def test_release_after_cancel_or_auto_stop_is_ignored(harness, interruption):
    controller = harness.build()
    press(controller)
    if interruption == "cancel":
        controller.cancel()
        expected = State.READY
    else:
        harness.recorders[-1].limit_reached = True
        controller.tick()
        expected = State.PROCESSING
    release(controller, 1.0)
    assert controller.session.state == expected
    assert len(harness.engine.submissions) == (1 if interruption == "capacity" else 0)


def test_release_from_a_failed_start_cannot_stop_a_later_recording(harness):
    controller = harness.build()
    harness.capture.side_effect = NativeError("no focused field")
    press(controller)
    assert controller.session.state == State.READY
    harness.capture.side_effect = None
    controller.toggle(preview=True)
    release(controller, 1.0)
    assert controller.session.state == State.RECORDING


def test_cues_follow_setting_and_start_cue_follows_microphone_open(harness):
    controller = harness.build()
    press(controller)
    release(controller, 1.0)
    harness.cues.assert_not_called()
    controller.handle_event(result(controller.session.request_id))
    controller.settings = replace(controller.settings, audio_feedback=True)
    harness.cues.side_effect = lambda root, name, *style: calls.append((name, harness.recorders[-1].start_calls))
    calls = []
    press(controller)
    release(controller, 1.0)
    assert calls == [("start", 1), ("stop", 1)]


def test_silent_outcomes_are_logged(harness, caplog):
    controller = harness.build()
    caplog.set_level("INFO", logger="whistle_dictation")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, text=""))
    request_id = begin_processing(controller, preview=True)
    controller.handle_event(result(request_id))
    messages = [record.getMessage() for record in caplog.records]
    assert "No speech detected" in messages
    assert "Microphone test transcribed" in messages


def test_settings_dialog_round_trips_new_options(harness, monkeypatch, tmp_path):
    from whistle_dictation import ui

    monkeypatch.setattr(ui, "input_devices", lambda: [])
    dialog = ui.SettingsDialog(app_module.load_settings(harness.build().settings_path), root=tmp_path / "empty")
    try:
        assert dialog.shortcut_mode.currentData() == "hold_or_toggle"
        assert [dialog.recognizer.itemData(i) for i in range(dialog.recognizer.count())] == [
            "turbo", "parakeet", "parakeet_en", "whisper_small", "whistle"]
        assert "(not downloaded)" in dialog.recognizer.itemText(1)
        assert not dialog.translate.isEnabled()
        dialog.recognizer.setCurrentIndex(dialog.recognizer.findData("whisper_small"))
        assert dialog.translate.isEnabled()
        dialog.translate.setChecked(True)
        assert dialog.fuzzy.isChecked() and dialog.fillers.isChecked() and not dialog.sounds.isChecked()
        dialog.shortcut_mode.setCurrentIndex(dialog.shortcut_mode.findData("push_to_talk"))
        dialog.recognizer.setCurrentIndex(dialog.recognizer.findData("parakeet"))
        dialog.fuzzy.setChecked(False)
        dialog.fillers.setChecked(False)
        dialog.sounds.setChecked(True)
        dialog.sound_theme.setCurrentIndex(dialog.sound_theme.findData("soft"))
        dialog.sound_volume.setValue(25)
        dialog.overlay.setCurrentIndex(dialog.overlay.findData("top"))
        dialog.escape.setChecked(False)
        dialog.custom_fillers.setPlainText("basically\n\nyou know\nbasically")
        dialog.insert_method.setCurrentIndex(dialog.insert_method.findData("paste"))
        dialog.auto_submit.setCurrentIndex(dialog.auto_submit.findData("ctrl_enter"))
        dialog.history_size.setValue(12)
        dialog.keep_history.setChecked(True)
        assert "stay local" in dialog.ai_where.text()
        dialog.ai_url.setText("https://api.example.com/v1")
        assert "api.example.com" in dialog.ai_where.text()
        dialog.ai_mode.setCurrentIndex(dialog.ai_mode.findData("shortcut"))
        dialog.ai_model.setCurrentText("small-model")
        dialog.ai_key_env.setText("EXAMPLE_KEY")
        dialog.ai_preset.setCurrentIndex(dialog.ai_preset.findData("Make it more formal"))
        dialog.rewrite_command.setText("my-rewriter --strict")
        dialog.save()
        saved = dialog.result_settings
        assert (saved.shortcut_mode, saved.recognizer, saved.fuzzy_vocabulary,
                saved.remove_fillers, saved.audio_feedback) == ("push_to_talk", "parakeet", False, False, True)
        assert (saved.sound_theme, saved.sound_volume, saved.overlay, saved.cancel_with_escape,
                saved.custom_filler_words) == ("soft", 25, "top", False, ["basically", "you know"])
        assert saved.translate_to_english
        assert (saved.insert_method, saved.auto_submit, saved.history_size, saved.keep_history) == (
            "paste", "ctrl_enter", 12, True)
        assert (saved.ai_cleanup, saved.ai_base_url, saved.ai_model, saved.ai_api_key_env,
                saved.rewrite_command) == ("shortcut", "https://api.example.com/v1", "small-model",
                                           "EXAMPLE_KEY", "my-rewriter --strict")
        assert saved.ai_prompt.endswith("without changing its meaning.")
        assert [dialog.tabs.tabText(index) for index in range(dialog.tabs.count())] == [
            "General", "Text", "Output", "AI", "Models", "Advanced"]
    finally:
        dialog.deleteLater()


def escape_keys(harness):
    return [hotkey for hotkey in harness.hotkeys if hotkey.spec.endswith("Escape")]


def active_escape(harness):
    return [hotkey for hotkey in escape_keys(harness) if hotkey.started]


@pytest.mark.parametrize("ending", ["result", "cancel_recording", "cancel_processing", "error",
                                    "too_short", "shutdown"])
def test_escape_is_held_only_while_a_dictation_is_active(harness, ending):
    controller = harness.build()
    assert active_escape(harness) == []
    press(controller)
    assert [(key.spec, key.options["identifier"]) for key in active_escape(harness)] == [
        ("Escape", 2), ("Ctrl+Alt+Shift+Escape", 4)]  # the chord works while the shortcut is held
    if ending == "too_short":
        harness.recorders[-1].captured = CapturedAudio(np.zeros(100, dtype=np.float32), 16000)
        release(controller, 1.0)
    elif ending == "cancel_recording":
        controller.cancel()
    elif ending == "shutdown":
        controller.shutdown()
    else:
        release(controller, 1.0)
        assert len(active_escape(harness)) == 2  # still cancellable while transcribing
        if ending == "result":
            controller.handle_event(result(controller.session.request_id))
        elif ending == "cancel_processing":
            controller.cancel()
        else:
            controller.handle_event({"kind": "error", "request_id": controller.session.request_id,
                                     "message": "Speech engine timed out."})
    assert active_escape(harness) == []
    assert all(hotkey.stop_calls >= 1 for hotkey in escape_keys(harness))


def test_escape_press_cancels_and_setting_can_disable_it(harness):
    controller = harness.build()
    press(controller)
    active_escape(harness)[0].on_trigger()
    assert controller.session.state == State.READY
    controller.settings = replace(controller.settings, cancel_with_escape=False)
    press(controller)
    assert controller.session.state == State.RECORDING and active_escape(harness) == []


def test_escape_registration_failure_does_not_block_dictation(harness):
    controller = harness.build()
    harness.hotkey_state.error = NativeError("Escape already registered")
    press(controller)
    assert controller.session.state == State.RECORDING
    assert active_escape(harness) == []


def test_overlay_shows_meter_and_microphone_hints(harness):
    controller = harness.build()
    press(controller)
    recorder = harness.recorders[-1]
    assert controller.indicator.meter.isVisibleTo(controller.indicator)
    recorder.elapsed, recorder.loudest = 3.0, 0.001
    controller.tick()
    assert "very quiet" in controller.indicator.label.text()
    recorder.clipped = 50
    controller.tick()
    assert "too loud" in controller.indicator.label.text()
    controller.tick()  # no new clipped samples since the last tick
    assert "too loud" not in controller.indicator.label.text()


def test_hidden_overlay_never_shows(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, overlay="off")
    controller.indicator.position = "off"
    press(controller)
    assert not controller.indicator.isVisible()


def test_cues_use_theme_and_volume(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, audio_feedback=True, sound_theme="pop", sound_volume=30)
    press(controller)
    release(controller, 1.0)
    assert [call.args[1:] for call in harness.cues.call_args_list] == [("start", "pop", 30), ("stop", "pop", 30)]


class FakeProcess:
    instances = []

    def __init__(self, parent=None):
        self.started = None
        self.killed = False
        self.finished = SimpleNamespace(connect=self._connect, disconnect=lambda: None)
        self._done = None
        FakeProcess.instances.append(self)

    def _connect(self, callback):
        self._done = callback

    def start(self, program, arguments):
        self.started = (program, arguments)

    def kill(self):
        self.killed = True

    def waitForFinished(self, _timeout):
        return True

    def readAllStandardError(self):
        return b"Parakeet setup failed: network unreachable\n"

    def finish(self, code):
        self._done(code, 0)


@pytest.fixture
def models_panel(harness, monkeypatch, tmp_path):
    from whistle_dictation import ui

    present = {"turbo", "parakeet"}
    monkeypatch.setattr(ui.models, "installed", lambda root, model_id: model_id in present)
    monkeypatch.setattr(ui, "QProcess", FakeProcess)
    FakeProcess.instances.clear()
    panel = ui.ModelsPanel(tmp_path, "turbo")
    yield SimpleNamespace(panel=panel, present=present, ui=ui)
    panel.timer.stop()
    panel.deleteLater()


def test_models_panel_shows_status_and_guards_the_model_in_use(models_panel):
    rows = models_panel.panel.rows
    assert rows["turbo"]["status"].text() == "Installed · in use"
    assert not rows["turbo"]["remove"].isHidden() and not rows["turbo"]["remove"].isEnabled()
    assert rows["parakeet"]["remove"].isEnabled() and rows["parakeet"]["download"].isHidden()
    assert rows["parakeet_en"]["status"].text() == "Not downloaded"
    assert rows["parakeet_en"]["download"].isEnabled() and rows["parakeet_en"]["remove"].isHidden()
    assert rows["whistle"]["remove"].isHidden()  # shares models/ with the runtime


def test_models_panel_downloads_in_a_child_process_and_can_cancel(models_panel, tmp_path):
    panel = models_panel.panel
    panel.start_download("parakeet_en")
    process = FakeProcess.instances[-1]
    assert process.started[1][-2:] == ["--download", "parakeet_en"]
    assert str(tmp_path) in process.started[1]
    assert panel.rows["parakeet_en"]["download"].text() == "Cancel"
    assert not panel.rows["whisper_small"]["download"].isEnabled()  # one download at a time
    panel.start_download("parakeet_en")  # the Cancel button
    assert process.killed and panel.downloading is None
    assert "cancelled" in panel.error.text()


def test_models_panel_reports_failed_and_completed_downloads(models_panel):
    panel = models_panel.panel
    panel.start_download("whisper_small")
    FakeProcess.instances[-1].finish(1)
    assert "network unreachable" in panel.error.text()
    panel.start_download("whisper_small")
    models_panel.present.add("whisper_small")
    FakeProcess.instances[-1].finish(0)
    assert panel.rows["whisper_small"]["status"].text() == "Installed"


def test_models_panel_removes_only_after_confirmation(models_panel, monkeypatch):
    panel, ui = models_panel.panel, models_panel.ui
    removed = []
    monkeypatch.setattr(ui.models, "remove", lambda root, model_id: removed.append(model_id))
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *args: ui.QMessageBox.StandardButton.No)
    panel.remove("parakeet")
    assert removed == []
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *args: ui.QMessageBox.StandardButton.Yes)
    panel.remove("parakeet")
    assert removed == ["parakeet"]


def test_download_command_uses_this_apps_entry_point(monkeypatch, tmp_path):
    from whistle_dictation import ui

    program, arguments = ui.download_command(tmp_path, "parakeet")
    assert arguments == ["-m", "whistle_dictation", "--root", str(tmp_path), "--download", "parakeet"]
    monkeypatch.setattr(ui.sys, "frozen", True, raising=False)
    assert ui.download_command(tmp_path, "parakeet")[1] == ["--root", str(tmp_path), "--download", "parakeet"]


def finish_dictation(harness, controller, text="Hello world.", preview=False):
    request_id = begin_processing(controller, preview=preview)
    controller.handle_event({**result(request_id, text), "raw_text": text.lower()})
    return controller.history.entries[0] if controller.history.entries else None


def test_results_are_recorded_in_history_with_audio_and_notes(harness):
    controller = harness.build()
    inserted = finish_dictation(harness, controller, "First.")
    assert inserted.text == "First." and inserted.raw_text == "first." and inserted.note == ""
    assert inserted.audio is harness.recorders[-1].captured
    preview = finish_dictation(harness, controller, "Second.", preview=True)
    assert preview.note == "microphone test"
    harness.insertion.side_effect = NativeError("focus changed")
    failed = finish_dictation(harness, controller, "Third.")
    assert failed.note == "not inserted"
    assert controller.window.history_list.count() == 3
    assert controller.window.selected_history_id() == failed.id


def test_empty_results_are_not_added_to_history(harness):
    controller = harness.build()
    finish_dictation(harness, controller, "")
    assert controller.history.entries == []


def test_selecting_deleting_and_clearing_history(harness):
    controller = harness.build()
    first = finish_dictation(harness, controller, "First.")
    finish_dictation(harness, controller, "Second.")
    controller.window.history_list.setCurrentRow(1)
    assert controller.window.transcript.toPlainText() == "First."
    controller.delete_entry()
    assert [entry.text for entry in controller.history.entries] == ["Second."]
    assert controller.history.get(first.id) is None
    controller.clear()
    assert controller.history.entries == [] and controller.window.history_list.count() == 0


def test_history_limit_and_saving_follow_settings(harness, tmp_path):
    controller = harness.build()
    path = controller._history_path_for(controller.root)
    controller._apply_settings(replace(controller.settings, keep_history=True, history_size=2))
    for text in ("a.", "b.", "c."):
        finish_dictation(harness, controller, text)
    assert [entry.text for entry in controller.history.entries] == ["c.", "b."]
    assert path.is_file()
    controller._apply_settings(replace(controller.settings, keep_history=False))
    assert not path.exists()


class SideEngine:
    instances = []

    def __init__(self, root):
        self.events, self.submitted, self.closed, self.recognizer = [], [], False, None
        SideEngine.instances.append(self)

    def start(self):
        pass

    def submit(self, request_id, captured, settings):
        self.submitted.append((request_id, captured, settings.recognizer))

    def poll(self):
        events, self.events = self.events, []
        return events

    def close(self):
        self.closed = True


def test_retranscribe_runs_in_a_separate_worker_and_adds_an_entry(harness, monkeypatch):
    SideEngine.instances = []
    controller = harness.build()
    controller.side.engine_factory = SideEngine
    monkeypatch.setattr(app_module.models, "installed", lambda root, model_id: model_id in {"turbo", "parakeet"})
    controller._refresh_models()
    source = finish_dictation(harness, controller, "Original.")
    controller.window.rerun_model.setCurrentIndex(controller.window.rerun_model.findData("parakeet"))
    controller.retranscribe()
    side = SideEngine.instances[-1]
    assert side.recognizer == "parakeet" and not controller.window.rerun_button.isEnabled()
    side.events = [{"kind": "ready"}]
    controller.tick()
    assert side.submitted[0][1] is source.audio and side.submitted[0][2] == "parakeet"
    side.events = [{"kind": "result", "request_id": side.submitted[0][0], "text": "Better.",
                    "raw_text": "better", "seconds": 0.4, "chunks": 1}]
    controller.tick()
    newest = controller.history.entries[0]
    assert (newest.text, newest.model, newest.note, newest.audio) == ("Better.", "parakeet", "re-transcribed",
                                                                      source.audio)
    assert side.closed and "Re-transcribed with" in controller.window.status.text()
    assert harness.engine.submissions[-1][0] != side.submitted[0][0]  # dictation worker untouched
    assert harness.insertion.call_count == 1  # re-transcription never types into an app


def test_entries_without_audio_cannot_be_retranscribed(harness):
    controller = harness.build()
    entry = finish_dictation(harness, controller, "Saved earlier.")
    entry.audio = None
    controller._update_history_controls()
    assert not controller.window.rerun_button.isEnabled()


class ScriptedRecorder:
    def __init__(self, device=None, max_seconds=30, seconds=2.0):
        self.level = 0.1
        self.seconds = seconds

    def start(self):
        pass

    def stop(self):
        return CapturedAudio(np.zeros(int(self.seconds * 16000), np.float32), 16000)

    def close(self):
        pass


class ScriptedRunner:
    def __init__(self):
        self.jobs, self.on_job_done, self.cancelled = [], None, False

    @property
    def busy(self):
        return False

    def run(self, model, recordings, settings):
        self.jobs.append((model, recordings, settings))

    def poll(self):
        pass

    def cancel(self):
        self.cancelled = True


def test_voice_check_records_compares_and_reports_errors(harness, monkeypatch, tmp_path):
    from whistle_dictation import ui

    monkeypatch.setattr(ui.models, "installed", lambda root, model_id: model_id in {"turbo", "parakeet"})
    runner = ScriptedRunner()
    dialog = ui.VoiceCheckDialog(tmp_path, Settings(translate_to_english=True), recorder_factory=ScriptedRecorder,
                                 runner=runner, prompts=("Send the report today.", "Call me back soon."))
    try:
        assert not dialog.compare_button.isEnabled()
        for _ in range(2):
            dialog.toggle_recording()
            dialog.toggle_recording()
        assert len(dialog.recordings) == 2 and dialog.compare_button.isEnabled()
        assert not dialog.record_button.isEnabled()
        dialog.compare()
        assert [job[0] for job in runner.jobs] == ["turbo", "parakeet"]
        assert not runner.jobs[0][2].translate_to_english
        job = SimpleNamespace(model="parakeet", load_seconds=2.5, results={
            "0": {"text": "Send the report today.", "raw_text": "send the report today", "seconds": 0.5},
            "1": {"text": "Call me back.", "raw_text": "call me back", "seconds": 0.7}})
        dialog._model_done(job, None)
        dialog._model_done(SimpleNamespace(model="turbo", load_seconds=None, results={}), "worker crashed")
        assert dialog.table.item(0, 0).text() == "Parakeet TDT 0.6B v3"
        assert dialog.table.item(0, 1).text() == "1 of 8" and dialog.table.item(0, 3).text() == "0.60"
        assert dialog.table.item(1, 1).text() == "failed"
        dialog.table.selectRow(0)
        dialog._use_selected()
        assert dialog.chosen_model == "parakeet"
    finally:
        dialog.deleteLater()
    assert runner.cancelled and dialog.recordings == []


def test_voice_check_rejects_too_short_recordings_and_can_redo(harness, tmp_path):
    from whistle_dictation import ui

    recorders = iter([ScriptedRecorder(seconds=0.2), ScriptedRecorder(), ScriptedRecorder()])
    dialog = ui.VoiceCheckDialog(tmp_path, Settings(), recorder_factory=lambda **_: next(recorders),
                                 runner=ScriptedRunner(), prompts=("One sentence here.", "Two."))
    try:
        dialog.toggle_recording()
        dialog.toggle_recording()
        assert dialog.recordings == [] and "too short" in dialog.status.text()
        dialog.toggle_recording()
        dialog.toggle_recording()
        dialog.redo_previous()
        assert dialog.recordings == [] and dialog.prompt.text() == "One sentence here."
    finally:
        dialog.deleteLater()


def test_voice_check_choice_becomes_the_dictation_model(harness, monkeypatch):
    controller = harness.build()
    dialog = SimpleNamespace(exec=lambda: 1, chosen_model="parakeet")
    monkeypatch.setattr(app_module, "VoiceCheckDialog", lambda *args, **kwargs: dialog)
    starts = harness.engine.start_calls
    controller.voice_check()
    assert controller.settings.recognizer == "parakeet" and harness.engine.recognizer == "parakeet"
    assert harness.engine.start_calls == starts + 1
    assert app_module.load_settings(controller.settings_path).recognizer == "parakeet"


class ImmediateThread:
    """Runs a post-processing worker synchronously so tests stay deterministic."""

    def __init__(self, target, args=(), **_options):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class HeldThread(ImmediateThread):
    started = []

    def start(self):
        HeldThread.started.append(self)


def ai_controller(harness, monkeypatch, thread=ImmediateThread, **changes):
    controller = harness.build()
    controller.settings = replace(controller.settings, ai_model="local-model", **changes)
    monkeypatch.setattr(app_module.threading, "Thread", thread)
    return controller


def test_always_mode_cleans_text_with_ai_before_inserting(harness, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "postprocess",
                        lambda text, settings, use_ai: calls.append((text, use_ai)) or ("Clean text.", "AI cleaned"))
    controller = ai_controller(harness, monkeypatch, ai_cleanup="always")
    request_id = begin_processing(controller)
    controller.handle_event({**result(request_id, "um clean text"), "raw_text": "um clean text"})
    assert calls == [("um clean text", True)]
    harness.insertion.assert_called_once_with("Clean text. ", harness.target)
    entry = controller.history.entries[0]
    assert (entry.text, entry.raw_text, entry.note) == ("Clean text.", "um clean text", "AI cleaned")


def test_shortcut_mode_applies_ai_only_to_recordings_using_the_ai_shortcut(harness, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "postprocess",
                        lambda text, settings, use_ai: calls.append(use_ai) or (text.upper(), "AI cleaned"))
    controller = ai_controller(harness, monkeypatch, ai_cleanup="shortcut")
    press(controller)
    release(controller, 1.0)
    controller.handle_event(result(controller.session.request_id, "plain"))
    assert calls == [] and harness.insertion.call_args.args[0] == "plain "
    controller._ai_shortcut_pressed()
    release(controller, 1.0)
    controller.handle_event(result(controller.session.request_id, "polish me"))
    assert calls == [True] and harness.insertion.call_args.args[0] == "POLISH ME "


def test_ai_shortcut_is_registered_only_in_shortcut_mode(harness, monkeypatch):
    controller = harness.build()
    assert controller.ai_hotkey is None
    controller._apply_settings(replace(controller.settings, ai_cleanup="shortcut", ai_model="m"))
    assert controller.ai_hotkey.spec == "Ctrl+Alt+Shift+Enter"
    assert controller.ai_hotkey.options == {"identifier": 3}
    listener = controller.ai_hotkey
    controller._apply_settings(replace(controller.settings, ai_cleanup="off"))
    assert controller.ai_hotkey is None and listener.stop_calls >= 1


def test_cancel_during_ai_drops_the_result_without_reloading_the_model(harness, monkeypatch):
    HeldThread.started = []
    controller = ai_controller(harness, monkeypatch, thread=HeldThread, ai_cleanup="always")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "secret draft"))
    assert controller.session.state == State.PROCESSING and "Polishing" in controller.window.status.text()
    starts = harness.engine.start_calls
    controller.cancel()
    assert controller.session.state == State.READY and harness.engine.start_calls == starts
    controller._postprocessed(request_id, "Late text.", "AI cleaned")
    harness.insertion.assert_not_called()
    assert controller.history.entries == []


def test_ai_off_never_contacts_the_network(harness, monkeypatch):
    from whistle_dictation import postprocess as postprocess_module

    monkeypatch.setattr(postprocess_module.urllib.request, "urlopen",
                        lambda *args, **kwargs: pytest.fail("network used with AI off"))
    monkeypatch.setattr(app_module.threading, "Thread", ImmediateThread)
    controller = harness.build()
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "hello"))
    harness.insertion.assert_called_once()


def test_rewrite_command_runs_without_ai(harness, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "postprocess",
                        lambda text, settings, use_ai: calls.append(use_ai) or ("[hello]", "rewritten"))
    controller = ai_controller(harness, monkeypatch, rewrite_command="my-rewriter")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "hello"))
    assert calls == [False] and harness.insertion.call_args.args[0] == "[hello] "


def test_paste_method_pastes_and_restores_the_clipboard_later(harness, monkeypatch):
    restored = []
    pasted = []
    monkeypatch.setattr(app_module, "paste_text",
                        lambda text, target: pasted.append((text, target)) or (lambda: restored.append(True)))
    controller = harness.build()
    controller.settings = replace(controller.settings, insert_method="paste")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "Pasted text."))
    assert pasted == [("Pasted text. ", harness.target)]
    harness.insertion.assert_not_called()
    assert restored == [] and len(controller._restores) == 1
    controller.shutdown()  # pending restores run before exit
    assert restored == [True]


def test_auto_submit_follows_a_complete_insertion_only(harness, monkeypatch):
    sent = []
    monkeypatch.setattr(app_module, "send_keys", lambda target, keys: sent.append(keys))
    controller = harness.build()
    controller.settings = replace(controller.settings, auto_submit="ctrl_enter")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "Ship it."))
    assert sent == [((0x11, 0), (0x0D, 0), (0x0D, 2), (0x11, 2))]
    assert controller.history.entries[0].note == "submitted"
    harness.insertion.side_effect = NativeError("focus changed")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "Not this."))
    request_id = begin_processing(controller, preview=True)
    controller.handle_event(result(request_id, "Nor this."))
    assert len(sent) == 1


def test_dictation_can_start_while_the_model_loads_and_is_sent_once_ready(harness):
    controller = harness.build(ready=False)
    assert controller.session.state == State.LOADING
    press(controller)
    assert controller.session.state == State.RECORDING
    release(controller, 1.0)
    assert controller.session.state == State.PROCESSING and harness.engine.submissions == []
    assert "Loading the speech model" in controller.window.status.text()
    controller.handle_event({"kind": "ready"})
    request_id = harness.engine.submissions[0][0]
    assert request_id == controller.session.request_id
    controller.handle_event(result(request_id, "Early words."))
    harness.insertion.assert_called_once_with("Early words. ", harness.target)


def test_ready_during_recording_keeps_the_listening_status(harness):
    controller = harness.build(ready=False)
    press(controller)
    controller.handle_event({"kind": "ready"})
    assert controller.session.state == State.RECORDING
    assert "Listening" in controller.window.status.text()


@pytest.mark.parametrize("stage", ["queued", "recording", "submitted"])
def test_engine_failure_keeps_the_speech_in_history(harness, stage):
    controller = harness.build(ready=(stage == "submitted"))
    press(controller)
    if stage != "recording":
        release(controller, 1.0)
    request_id = controller.session.request_id if stage == "submitted" else None
    controller.handle_event({"kind": "error", "request_id": request_id, "message": "Speech engine timed out."})
    entry = controller.history.entries[0]
    assert entry.text == "" and entry.note == "not transcribed: Speech engine timed out."
    assert entry.audio is harness.recorders[-1].captured
    assert controller.session.state == State.ERROR
    harness.insertion.assert_not_called()


def test_idle_model_is_unloaded_and_reloads_while_you_speak(harness, monkeypatch):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock.now)
    controller = harness.build()
    controller.settings = replace(controller.settings, unload_after_minutes=2)
    controller.tick()
    clock.now += 119
    controller.tick()
    assert controller.session.state == State.READY
    closes = harness.engine.close_calls
    clock.now += 2
    controller.tick()
    assert controller.session.state == State.SLEEPING and harness.engine.close_calls == closes + 1
    assert "unloaded" in controller.window.status.text()
    starts = harness.engine.start_calls
    press(controller)
    assert harness.engine.start_calls == starts + 1 and controller.session.state == State.RECORDING
    release(controller, 1.0)
    assert harness.engine.submissions == []
    controller.handle_event({"kind": "ready"})
    assert len(harness.engine.submissions) == 1


def test_model_stays_loaded_by_default(harness, monkeypatch):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock.now)
    controller = harness.build()
    controller.tick()
    clock.now += 86400
    controller.tick()
    assert controller.session.state == State.READY


def test_remote_commands_toggle_cancel_and_show(harness, monkeypatch):
    controller = harness.build()
    controller.remote_command("toggle")
    assert controller.session.state == State.RECORDING
    controller.remote_command("toggle")
    assert controller.session.state == State.PROCESSING
    controller.handle_event(result(controller.session.request_id))
    controller.remote_command("toggle-ai")
    request_id = controller.session.request_id
    assert request_id in controller._ai_requests
    controller.remote_command("cancel")
    assert controller.session.state == State.READY
    controller.remote_command("show")
    assert controller.window.isVisible()


@pytest.fixture
def speakers(monkeypatch):
    state = SimpleNamespace(muted=False, calls=[])

    def set_muted(value):
        state.calls.append(value)
        state.muted = value

    monkeypatch.setattr(app_module.system, "speakers_muted", lambda: state.muted)
    monkeypatch.setattr(app_module.system, "set_speakers_muted", set_muted)
    monkeypatch.setattr(app_module.QTimer, "singleShot", lambda delay, callback: callback())
    return state


@pytest.mark.parametrize("ending", ["stop", "cancel", "error", "shutdown"])
def test_speakers_are_muted_while_recording_and_always_restored(harness, speakers, ending):
    controller = harness.build()
    controller.settings = replace(controller.settings, mute_while_recording=True)
    press(controller)
    assert speakers.muted and speakers.calls == [True]
    if ending == "stop":
        release(controller, 1.0)
    elif ending == "cancel":
        controller.cancel()
    elif ending == "error":
        controller.handle_event({"kind": "error", "request_id": None, "message": "Worker exited"})
    else:
        controller.shutdown()
    assert not speakers.muted and speakers.calls == [True, False]


def test_speakers_the_user_muted_stay_muted(harness, speakers):
    speakers.muted = True
    controller = harness.build()
    controller.settings = replace(controller.settings, mute_while_recording=True)
    press(controller)
    release(controller, 1.0)
    assert speakers.muted and speakers.calls == []


def test_mute_is_off_by_default(harness, speakers):
    controller = harness.build()
    press(controller)
    release(controller, 1.0)
    assert speakers.calls == []


def test_start_with_windows_is_applied_from_settings(harness, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module.system, "autostart_enabled", lambda: False)
    monkeypatch.setattr(app_module.system, "set_autostart", lambda wanted, command: calls.append((wanted, command)))
    controller = harness.build()
    dialog = SimpleNamespace(exec=lambda: 1, result_settings=controller.settings, start_with_windows=True)
    monkeypatch.setattr(app_module, "SettingsDialog", lambda *args, **kwargs: dialog)
    controller.edit_settings()
    assert calls == [(True, app_module.system.autostart_command(controller.root))]


def test_always_on_microphone_is_opened_once_and_reused(harness):
    controller = harness.build()
    controller._apply_settings(replace(controller.settings, keep_microphone_open=True))
    standby = controller.standby
    assert standby.standby_opened == 1 and standby.preroll_seconds == controller.PREROLL_SECONDS
    count = len(harness.recorders)
    for _ in range(2):
        press(controller)
        release(controller, 1.0)
        controller.handle_event(result(controller.session.request_id))
    assert len(harness.recorders) == count and standby.start_calls == 2 and standby.close_calls == 0
    press(controller)
    controller.cancel()
    assert standby.discard_calls == 1 and standby.close_calls == 0 and controller.standby is standby
    controller._apply_settings(replace(controller.settings, keep_microphone_open=False))
    assert standby.close_calls == 1 and controller.standby is None


def test_always_on_microphone_closes_on_shutdown_and_device_change(harness):
    controller = harness.build()
    controller._apply_settings(replace(controller.settings, keep_microphone_open=True))
    first = controller.standby
    controller._apply_settings(replace(controller.settings, microphone=3))
    assert first.close_calls == 1 and controller.standby is not first and controller.standby.device == 3
    second = controller.standby
    press(controller)
    controller.shutdown()
    assert second.close_calls == 1 and controller.standby is None


def test_always_on_microphone_falls_back_when_it_cannot_open(harness, monkeypatch):
    controller = harness.build()

    def failing_factory(**kwargs):
        recorder = FakeRecorder(**kwargs)
        recorder.open_error = OSError("device busy")
        harness.recorders.append(recorder)
        return recorder

    controller.recorder_factory = failing_factory
    controller._apply_settings(replace(controller.settings, keep_microphone_open=True))
    assert controller.standby is None
    controller.notice.assert_called()
    press(controller)
    assert controller.session.state == State.RECORDING and controller.recorder is harness.recorders[-1]


def test_mock_dialogs_never_change_windows_startup(harness):
    controller = harness.build()
    dialog = Mock()
    dialog.exec.return_value = 1
    dialog.result_settings = controller.settings
    harness.monkeypatch.setattr(app_module, "SettingsDialog", Mock(return_value=dialog))
    controller.edit_settings()
    assert harness.autostart_writes == []


def test_ai_result_from_a_real_worker_thread_is_delivered_through_qt(harness, monkeypatch):
    import time as real_time

    monkeypatch.setattr(app_module, "postprocess", lambda text, settings, use_ai: ("Threaded.", "AI cleaned"))
    controller = harness.build()
    controller.settings = replace(controller.settings, ai_cleanup="always", ai_model="m")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, "raw"))
    deadline = real_time.monotonic() + 5
    while harness.insertion.call_count == 0 and real_time.monotonic() < deadline:
        harness.qt.processEvents()
        real_time.sleep(0.01)
    harness.insertion.assert_called_once_with("Threaded. ", harness.target)
    assert controller.session.state == State.READY


def test_escape_chord_never_takes_task_managers_shortcut(harness):
    controller = harness.build(hotkey_override="Ctrl+Shift+F9")
    press(controller)
    assert [key.spec for key in active_escape(harness)] == ["Escape"]
