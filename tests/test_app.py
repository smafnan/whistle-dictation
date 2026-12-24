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

from whistle import app as app_module  # noqa: E402
from whistle.audio import CapturedAudio  # noqa: E402
from whistle.config import Settings  # noqa: E402
from whistle.session import State  # noqa: E402
from whistle.win32 import FocusTarget, NativeError  # noqa: E402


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
        self.speech_seconds = 1.0
        self.silence_seconds = 0.0
        self.segments_taken = 0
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

    def take_segment(self):
        self.segments_taken += 1
        self.speech_seconds = self.silence_seconds = 0.0
        self.elapsed = 0.0
        return CapturedAudio(np.full(16000, self.segments_taken / 100, dtype=np.float32), 16000)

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
    monkeypatch.setattr(app_module, "KeyHook", make_hotkey)
    monkeypatch.setattr(app_module, "capture_target", capture)
    monkeypatch.setattr(app_module, "insert_text", insertion)
    # Tests must never read or write the real Run key.
    autostart_writes = []
    monkeypatch.setattr(app_module.system, "autostart_enabled", lambda root: False)
    monkeypatch.setattr(app_module.system, "set_autostart",
                        lambda wanted, command: autostart_writes.append((wanted, command)))
    start_menu_writes = []  # never the real Start menu of the computer running the tests
    monkeypatch.setattr(app_module.system, "start_menu_enabled", lambda root: False)
    monkeypatch.setattr(app_module.system, "set_start_menu",
                        lambda wanted, root: start_menu_writes.append((wanted, root)))
    cues = Mock()
    monkeypatch.setattr(app_module, "play_cue", cues)

    def build(*, ready=True, hotkey_override=None, design="sand", **options):
        controller = app_module.TrayApplication(
            qt_application, tmp_path, hidden=True, engine=engine, recorder_factory=make_recorder,
            hotkey_override=hotkey_override, design_override=design, **options,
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
        autostart_writes=autostart_writes, start_menu_writes=start_menu_writes,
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


def test_dictation_without_a_text_field_at_the_start_uses_the_field_focused_at_the_end(harness):
    controller = harness.build()
    harness.capture.side_effect = NativeError("No focused field")
    controller.toggle()
    assert controller.session.state == State.RECORDING and controller.session.target == app_module.LATER
    request_id = controller.session.request_id
    controller.toggle()
    harness.capture.side_effect = None  # by now the user has clicked into a field
    controller.handle_event(result(request_id))
    harness.insertion.assert_called_once_with("Hello world. ", harness.target)
    assert controller.indicator.state == "done"


def test_dictation_with_no_text_field_at_all_keeps_the_text_and_points_to_the_way_out(harness):
    controller = harness.build()
    harness.capture.side_effect = NativeError("No focused field")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id))
    harness.insertion.assert_not_called()
    assert "No focused field" in controller.window.status.text()
    assert controller.history.entries[0].note == "not inserted"
    pill = controller.indicator
    assert pill.state == "problem" and "Alt+Shift+Z writes it again" in pill.label.text()
    harness.capture.side_effect = None
    controller.paste_last()  # the user clicks a field and presses the write-again shortcut
    harness.insertion.assert_called_once_with("Hello world.", harness.target)
    assert pill.state == "done" and "written again" in controller.window.status.text()


def test_unexpected_capture_errors_still_stop_before_the_microphone_opens(harness):
    controller = harness.build()
    harness.capture.side_effect = OSError("user32 unavailable")
    controller.toggle()
    assert not harness.recorders and controller.session.state == State.READY
    assert "user32 unavailable" in controller.window.status.text()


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
    assert controller.hotkey is harness.hotkeys[-1] and controller.hotkey.spec == "Ctrl+Alt+Shift+F24"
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
    assert harness.hotkeys[-1].spec == "Ctrl+Alt+Shift+F24" and harness.hotkeys[-1].stop_calls == 1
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

    factory.assert_called_once_with(controller.settings, controller.window, controller.root,
                                    fetch=controller.fetch)
    assert not harness.recorders


def press(controller):
    controller._shortcut_pressed()


def release(controller, held):
    controller._shortcut_released(held)


def test_hold_or_toggle_long_press_stops_on_release(harness):
    controller = harness.build()
    assert controller.settings.shortcut_mode == "hold_or_double_tap"
    assert controller.settings.hotkey == "RightCtrl"
    press(controller)
    assert controller.session.state == State.RECORDING
    release(controller, 0.8)
    assert controller.session.state == State.PROCESSING
    assert len(harness.engine.submissions) == 1


def test_hold_or_toggle_tap_keeps_recording_until_next_press(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, shortcut_mode="hold_or_toggle")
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
    harness.capture.side_effect = OSError("the desktop is unavailable")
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
    caplog.set_level("INFO", logger="whistle")
    request_id = begin_processing(controller)
    controller.handle_event(result(request_id, text=""))
    request_id = begin_processing(controller, preview=True)
    controller.handle_event(result(request_id))
    messages = [record.getMessage() for record in caplog.records]
    assert "No speech detected" in messages
    assert "Microphone test transcribed" in messages


def test_settings_dialog_round_trips_new_options(harness, monkeypatch, tmp_path):
    from whistle import ui

    monkeypatch.setattr(ui, "input_devices", lambda: [])
    dialog = ui.SettingsDialog(app_module.load_settings(harness.build().settings_path), root=tmp_path / "empty")
    try:
        assert dialog.shortcut_mode.currentData() == "hold_or_double_tap"
        assert [dialog.recognizer.itemData(i) for i in range(dialog.recognizer.count())] == [
            "cohere", "cohere_nano", "turbo_gpu", "turbo", "parakeet", "parakeet_en", "whisper_small", "whistle"]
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
    controller = harness.build(hotkey_override="Ctrl+Alt+Shift+Space")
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

    def deleteLater(self):
        self.deleted = True

    def readAllStandardError(self):
        return b"Parakeet setup failed: network unreachable\n"

    def finish(self, code):
        self._done(code, 0)


@pytest.fixture
def models_panel(harness, monkeypatch, tmp_path):
    from whistle import ui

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
    # A downloaded model that is not the chosen one can be chosen from its card.
    assert not rows["parakeet"]["use"].isHidden() and rows["turbo"]["use"].isHidden()
    assert rows["parakeet_en"]["use"].isHidden()


def test_models_panel_marks_a_model_chosen_until_settings_are_saved(models_panel):
    panel, rows = models_panel.panel, models_panel.panel.rows
    asked = []
    panel.use_requested.connect(asked.append)
    rows["parakeet"]["use"].click()
    assert asked == ["parakeet"]
    panel.chosen = "parakeet"  # what Settings does with the request
    panel.refresh()
    assert rows["parakeet"]["status"].text() == "Installed · selected, Save to use it"
    assert rows["parakeet"]["use"].isHidden() and not rows["turbo"]["use"].isHidden()
    assert rows["turbo"]["status"].text() == "Installed · in use"
    # Neither the running model nor the chosen one can be removed.
    assert not rows["parakeet"]["remove"].isEnabled() and not rows["turbo"]["remove"].isEnabled()


def test_models_panel_says_what_this_computers_gpu_can_run(models_panel, monkeypatch):
    panel, rows, ui = models_panel.panel, models_panel.panel.rows, models_panel.ui
    # Until the GPU is known nothing is marked and nothing is ruled out.
    monkeypatch.setattr(ui.models, "_GPUS", {})
    panel.refresh()
    assert all(row["best"].isHidden() for row in rows.values())
    assert not rows["cohere"]["download"].isHidden() and rows["cohere"]["status"].text() == "Not downloaded"
    monkeypatch.setattr(ui.models, "_GPUS", {
        "gguf": [("Intel(R) Arc(TM) 140V GPU (16GB)", 19_293_264_568)], "openvino": []})
    panel.refresh()
    assert [model_id for model_id, row in rows.items() if not row["best"].isHidden()] == ["cohere"]
    assert not rows["cohere"]["download"].isHidden()
    # A model whose GPU is missing here cannot be downloaded or chosen by mistake.
    assert rows["turbo_gpu"]["download"].isHidden() and rows["turbo_gpu"]["use"].isHidden()
    assert "graphics processor" in rows["turbo_gpu"]["status"].text()
    monkeypatch.setattr(ui.models, "_GPUS", {"gguf": [], "openvino": []})
    panel.refresh()
    assert [model_id for model_id, row in rows.items() if not row["best"].isHidden()] == ["turbo"]
    assert rows["cohere"]["download"].isHidden()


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
    changed = []
    panel.changed.connect(changed.append)
    FakeProcess.instances[-1].finish(0)
    assert panel.rows["whisper_small"]["status"].text() == "Installed"
    assert changed == ["whisper_small"] and not panel.rows["whisper_small"]["use"].isHidden()


def settings_dialog(models_panel, tmp_path, **options):
    dialog = models_panel.ui.SettingsDialog(Settings(recognizer="turbo"), None, tmp_path, **options)
    dialog.models_panel.timer.stop()
    return dialog


def test_choosing_a_model_on_its_card_selects_it_for_saving(models_panel, tmp_path):
    dialog = settings_dialog(models_panel, tmp_path)
    try:
        dialog.models_panel.rows["parakeet"]["use"].click()
        assert dialog.recognizer.currentData() == "parakeet"
        assert dialog.models_panel.chosen == "parakeet" and "Save" in dialog.models_panel.error.text()
        assert dialog.collect().recognizer == "parakeet"
        # Choosing in the list on the General tab is the same choice.
        dialog.recognizer.setCurrentIndex(dialog.recognizer.findData("turbo"))
        assert dialog.models_panel.chosen == "turbo"
        assert dialog.models_panel.rows["turbo"]["status"].text() == "Installed · in use"
    finally:
        dialog.deleteLater()


def test_an_offered_model_is_downloaded_and_then_selected(models_panel, tmp_path):
    dialog = settings_dialog(models_panel, tmp_path, download="whisper_small")
    try:
        assert dialog.tabs.tabText(dialog.tabs.currentIndex()) == "Models"
        assert dialog.models_panel.downloading == "whisper_small"
        assert "(not downloaded)" in dialog.recognizer.itemText(dialog.recognizer.findData("whisper_small"))
        assert dialog.recognizer.currentData() == "turbo"  # nothing changes until the files are there
        models_panel.present.add("whisper_small")
        FakeProcess.instances[-1].finish(0)
        assert dialog.recognizer.currentData() == "whisper_small"
        assert "(not downloaded)" not in dialog.recognizer.currentText()
        assert "Save" in dialog.models_panel.error.text()
    finally:
        dialog.models_panel.timer.stop()
        dialog.deleteLater()


def test_an_offered_download_that_fails_changes_nothing(models_panel, tmp_path):
    dialog = settings_dialog(models_panel, tmp_path, download="whisper_small")
    try:
        FakeProcess.instances[-1].finish(1)
        assert dialog.recognizer.currentData() == "turbo"
        assert "network unreachable" in dialog.models_panel.error.text()
    finally:
        dialog.models_panel.timer.stop()
        dialog.deleteLater()


def offer_scene(harness, present, gpus):
    harness.monkeypatch.setattr(app_module.models, "installed", lambda root, model_id: model_id in present)
    harness.monkeypatch.setattr(app_module.models, "_GPUS", gpus)


BIG_GPU = {"gguf": [("Intel(R) Arc(TM) 140V GPU (16GB)", 19_293_264_568)], "openvino": []}


def test_first_run_guide_offers_the_better_model_this_computer_can_run(harness):
    offer_scene(harness, {"cohere_nano", "parakeet"}, {})
    controller = harness.build()
    window = controller.window
    assert window.onboarding and window.offer.isHidden()  # the GPU is not known yet: nothing is offered
    harness.monkeypatch.setattr(app_module.models, "_GPUS", BIG_GPU)
    controller.tick()
    assert not window.offer.isHidden() and window.offered_model == "cohere"
    assert "Cohere Transcribe 2" in window.offer_text.text() and "2.4 GB" in window.offer_button.text()


def fetch_scene(harness, present, gpus=None, free=50_000_000_000):
    """A first start with these models in the folder, and a stand-in for the download process."""
    from whistle import ui

    offer_scene(harness, present, BIG_GPU if gpus is None else gpus)
    harness.monkeypatch.setattr(ui, "QProcess", FakeProcess)
    harness.monkeypatch.setattr(app_module.shutil, "disk_usage", lambda path: SimpleNamespace(free=free))
    FakeProcess.instances.clear()


def started_downloads():
    return [process.started[1][-1] for process in FakeProcess.instances if process.started]


def download_state(tmp_path):
    return app_module.models.download_state(tmp_path)


def test_the_guide_button_downloads_the_offered_model_and_then_uses_it(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build()  # no download by itself: the unit tests and the start test
    window = controller.window
    controller.tick()
    assert started_downloads() == [] and download_state(tmp_path) is None
    assert window.offered_model == "cohere" and window.offer_button.text() == "Download 2.4 GB…"
    opened = Mock()
    harness.monkeypatch.setattr(app_module, "SettingsDialog", opened)
    window.offer_button.click()
    opened.assert_not_called()  # the download runs in the app, not in a Settings window
    assert started_downloads() == ["cohere"] and controller.fetch.model == "cohere"
    assert window.offer_button.text() == "Stop"
    assert window.offer_text.text() == ("Downloading Cohere Transcribe 2: 0 % of 2.4 GB. "
                                        "Dictation works meanwhile.")
    window.offer_button.click()  # Stop
    assert FakeProcess.instances[-1].killed and controller.fetch.model is None
    controller.tick()
    assert window.offer_button.text() == "Download 2.4 GB…" and not window.offer.isHidden()
    assert "is stopped" in window.status.text()
    window.offer_button.click()
    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    starts = harness.engine.start_calls
    controller.tick()
    assert controller.settings.recognizer == controller.engine.recognizer == "cohere"
    assert harness.engine.start_calls == starts + 1 and "Loading it" in window.status.text()
    assert download_state(tmp_path) is None  # this file is only for the download the app starts itself


def test_a_new_copy_fetches_the_larger_model_by_itself_and_then_uses_it(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    window = controller.window
    assert download_state(tmp_path) == "pending" and started_downloads() == []
    assert window.offer.isHidden()  # no offer for the moment before the download starts
    controller.tick()  # the speech engine runs and the GPU is known
    assert started_downloads() == ["cohere"] and str(tmp_path) in FakeProcess.instances[-1].started[1]
    assert controller.settings.recognizer == "cohere_nano"  # dictation works meanwhile
    assert window.offer_button.text() == "Stop" and "Downloading Cohere Transcribe 2" in window.offer_text.text()
    assert window.shortcut.text() == "English   ·   0 % of Cohere Transcribe 2 downloaded"
    assert controller.fetch_action.isVisible() and controller.fetch_stop_action.isVisible()
    assert controller.fetch_action.text() == "Downloading Cohere Transcribe 2 · 0 %"
    controller.notice.assert_called_once()  # the window is hidden: the tray says what is going on
    assert "Downloading Cohere Transcribe 2 (2.4 GB)" in controller.notice.call_args.args[0]
    controller.tick()
    assert started_downloads() == ["cohere"]  # one download, not one for every tick

    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    assert not controller.fetch_action.isVisible() and not controller.fetch_stop_action.isVisible()
    assert window.shortcut.text() == "English   ·   Cohere Transcribe 2 Nano · GPU"
    starts = harness.engine.start_calls
    controller.tick()
    assert controller.settings.recognizer == controller.engine.recognizer == "cohere"
    assert controller.settings.automatic_model and harness.engine.start_calls == starts + 1
    assert saved_model(tmp_path) == "cohere" and download_state(tmp_path) == "done"
    assert window.status.text() == "Cohere Transcribe 2 is downloaded. Loading it…"
    harness.engine.events.append({"kind": "ready"})
    controller.tick()
    assert controller.session.state == State.READY and not controller.settings.automatic_model
    assert not app_module.load_settings(tmp_path / "data" / "settings.json").automatic_model


def test_a_fetched_model_that_cannot_load_gives_way_to_the_one_before(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    controller.tick()
    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    controller.tick()
    assert controller.engine.recognizer == "cohere"
    controller.handle_event(LOAD_FAILED)
    assert controller.engine.recognizer == controller.settings.recognizer == "cohere_nano"
    assert "could not start on this computer" in controller.window.status.text()
    assert saved_model(tmp_path) == "cohere_nano" and download_state(tmp_path) == "done"
    harness.engine.events.append({"kind": "ready"})
    controller.tick()
    controller.tick()
    assert controller.session.state == State.READY and started_downloads() == ["cohere"]
    controller.shutdown()
    again = harness.build(automatic_download=True)  # the next start does not climb back
    again.tick()
    assert again.engine.recognizer == "cohere_nano" and started_downloads() == ["cohere"]


def test_the_switch_to_a_fetched_model_waits_for_the_dictation_to_end(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    controller.tick()
    request_id = begin_processing(controller, preview=True)
    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    starts = harness.engine.start_calls
    controller.tick()
    assert controller.settings.recognizer == "cohere_nano" and harness.engine.start_calls == starts
    assert harness.engine.submissions[-1][2].recognizer == "cohere_nano"
    harness.engine.events.append(result(request_id))
    controller.tick()
    assert controller.window.transcript.toPlainText() == "Hello world."
    controller._settings_open = True  # a dialog is open: nothing changes under it
    controller.tick()
    assert controller.settings.recognizer == "cohere_nano"
    controller._settings_open = False
    controller.tick()
    assert controller.settings.recognizer == "cohere" and harness.engine.start_calls == starts + 1


def test_a_fetched_model_is_used_while_the_engine_sleeps_but_not_while_it_has_failed(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller._close_engine()
    controller.session.sleep()  # unloaded after idle minutes, as _maybe_unload() does
    assert controller.session.state == State.SLEEPING
    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    starts = harness.engine.start_calls
    controller.tick()
    # The next dictation must not load the old model first: the new one loads now.
    assert controller.settings.recognizer == controller.engine.recognizer == "cohere"
    assert harness.engine.start_calls == starts + 1 and controller.session.state == State.LOADING

    # An engine that has stopped: nothing is switched until it runs again.
    controller.handle_event({"kind": "ready"})
    controller._fetch_switch = "cohere_nano"
    controller.session.fail()
    assert controller.session.state == State.ERROR
    controller.tick()
    assert controller.settings.recognizer == "cohere" and controller._fetch_switch == "cohere_nano"
    controller.session.ready()
    controller.tick()
    assert controller.settings.recognizer == "cohere_nano"


def test_stop_ends_the_automatic_download_for_good(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"})
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller.fetch_stop_action.trigger()  # the tray menu
    assert FakeProcess.instances[-1].killed and controller.fetch.model is None
    assert download_state(tmp_path) == "stopped" and not controller.fetch_action.isVisible()
    assert "is stopped" in controller.window.status.text()
    controller.tick()
    # The guide offers the model again, to be fetched by a click.
    assert controller.window.offer_button.text() == "Download 2.4 GB…"
    assert started_downloads() == ["cohere"]
    controller.shutdown()
    again = harness.build(automatic_download=True)
    again.tick()
    again.tick()
    assert started_downloads() == ["cohere"] and download_state(tmp_path) == "stopped"


def test_an_unfinished_download_goes_on_at_the_next_start(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"})
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller.shutdown()  # quitting ends the child process and keeps what is on disk
    assert FakeProcess.instances[-1].killed and download_state(tmp_path) == "pending"
    assert (tmp_path / "data" / "settings.json").exists()  # no longer a first start
    again = harness.build(automatic_download=True)
    again.tick()
    assert started_downloads() == ["cohere", "cohere"]


def test_a_model_that_arrived_while_the_app_closed_is_used_at_the_next_start(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller.shutdown()
    present.add("cohere")
    # Saved by the first start: the fast model, kept like a chosen one.
    assert saved_model(tmp_path) == "cohere_nano"
    again = harness.build(automatic_download=True)
    again.tick()
    again.tick()
    assert again.settings.recognizer == "cohere" and download_state(tmp_path) == "done"
    assert started_downloads() == ["cohere"]


def test_a_copy_that_already_has_settings_fetches_nothing_by_itself(harness, tmp_path):
    path = tmp_path / "data" / "settings.json"
    path.parent.mkdir()
    path.write_text('{"recognizer": "cohere_nano"}\n', encoding="utf-8")
    fetch_scene(harness, {"cohere_nano", "parakeet"})
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller.tick()
    assert started_downloads() == [] and download_state(tmp_path) is None
    assert not (tmp_path / "data" / "model-download.json").exists()
    assert controller.settings.recognizer == "cohere_nano"


@pytest.mark.parametrize("gpus", [
    {"gguf": [], "openvino": []},                                    # no graphics processor
    {"gguf": [("A GPU that does not say its memory", 0)], "openvino": []},
    {"gguf": [("A small GPU (2GB)", 2_000_000_000)], "openvino": []},
])
def test_nothing_is_fetched_for_a_computer_that_is_not_sure_to_run_the_model(harness, tmp_path, gpus):
    fetch_scene(harness, {"cohere_nano", "parakeet"}, gpus)
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller.tick()
    assert started_downloads() == [] and download_state(tmp_path) == "unsuitable"
    controller.shutdown()
    again = harness.build(automatic_download=True)
    again.tick()
    assert started_downloads() == []


def silent_gpu():
    """The graphics driver gave no answer on this start: too slow, or its process failed."""
    return {"gguf": app_module.models._NoAnswer(), "openvino": []}


def test_a_graphics_check_without_an_answer_rules_nothing_out(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"}, silent_gpu())
    for start in (1, 2):
        controller = harness.build(automatic_download=True)
        controller.tick()
        controller.tick()
        assert started_downloads() == [] and download_state(tmp_path) == "pending"
        assert app_module.models.download_failures(tmp_path) == start
        # Nothing runs on a GPU that did not answer: the CPU model is used meanwhile.
        assert controller.settings.recognizer == "parakeet" and controller.session.state == State.READY
        controller.shutdown()
    # The driver answers on a later start: the download begins as on a first start.
    harness.monkeypatch.setattr(app_module.models, "_GPUS", BIG_GPU)
    again = harness.build(automatic_download=True)
    again.tick()
    assert started_downloads() == ["cohere"] and download_state(tmp_path) == "pending"


def test_a_graphics_check_that_never_answers_is_given_up_after_three_starts(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"}, silent_gpu())
    for start in (1, 2, 3):
        controller = harness.build(automatic_download=True)
        controller.tick()
        controller.tick()
        assert app_module.models.download_failures(tmp_path) == start
        assert download_state(tmp_path) == ("pending" if start < 3 else "failed")
        controller.shutdown()
    harness.monkeypatch.setattr(app_module.models, "_GPUS", BIG_GPU)
    again = harness.build(automatic_download=True)  # given up: the Models tab still offers the model
    again.tick()
    again.tick()
    assert started_downloads() == [] and download_state(tmp_path) == "failed"


def test_a_model_that_is_already_here_waits_for_the_graphics_check_too(harness, tmp_path):
    fetch_scene(harness, {"cohere", "cohere_nano", "parakeet"}, silent_gpu())
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller.tick()
    assert download_state(tmp_path) == "pending" and controller._fetch_switch is None
    assert controller.settings.recognizer != "cohere" and started_downloads() == []
    controller.shutdown()
    harness.monkeypatch.setattr(app_module.models, "_GPUS", BIG_GPU)
    again = harness.build(automatic_download=True)
    again.tick()
    again.tick()
    assert again.settings.recognizer == "cohere" and download_state(tmp_path) == "done"


def test_nothing_is_fetched_after_a_gpu_model_failed_to_load_on_this_start(harness, tmp_path):
    first_start_with_gpu_models(harness)
    fetch_scene(harness, {"cohere_nano", "turbo"})
    controller = harness.build(ready=False, automatic_download=True)
    controller.handle_event(LOAD_FAILED)  # the fast GPU model cannot load: the larger one would not either
    assert controller.engine.recognizer == "turbo"
    harness.engine.events.append({"kind": "ready"})
    controller.tick()
    controller.tick()
    assert started_downloads() == [] and download_state(tmp_path) == "unsuitable"


def test_the_users_own_choice_of_model_is_not_replaced(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    controller.tick()
    controller._apply_settings(replace(controller.settings, recognizer="parakeet"))
    assert download_state(tmp_path) == "chosen"
    assert controller.fetch.model == "cohere"  # the download may finish: the model is then a choice
    harness.engine.events.append({"kind": "ready"})
    controller.tick()
    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    controller.tick()
    controller.tick()
    assert controller.settings.recognizer == controller.engine.recognizer == "parakeet"
    assert controller.window.status.text() == "Cohere Transcribe 2 is downloaded. Choose it in Settings → Models."
    controller.shutdown()
    again = harness.build(automatic_download=True)
    again.tick()
    again.tick()
    assert again.settings.recognizer == "parakeet" and started_downloads() == ["cohere"]


def test_choosing_the_model_in_use_in_the_voice_check_keeps_it(harness, tmp_path):
    present = {"cohere_nano", "parakeet"}
    fetch_scene(harness, present)
    controller = harness.build(automatic_download=True)
    controller.tick()
    dialog = SimpleNamespace(exec=lambda: 1, chosen_model="cohere_nano")
    harness.monkeypatch.setattr(app_module, "VoiceCheckDialog", lambda *args, **options: dialog)
    controller.voice_check()
    assert download_state(tmp_path) == "chosen"
    present.add("cohere")
    FakeProcess.instances[-1].finish(0)
    controller.tick()
    assert controller.settings.recognizer == "cohere_nano"


def test_a_failed_download_is_quiet_and_given_up_after_three_starts(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"})
    warning = Mock()
    harness.monkeypatch.setattr(app_module.QMessageBox, "warning", warning)
    for start in (1, 2, 3):
        controller = harness.build(automatic_download=True)
        controller.tick()
        assert len(started_downloads()) == start
        FakeProcess.instances[-1].finish(1)
        assert controller.window.status.text() == (
            "Cohere Transcribe 2 could not be downloaded, so Whistle keeps using Cohere Transcribe 2 Nano · GPU. "
            "Download it in Settings → Models when you are online.")
        assert controller.settings.recognizer == "cohere_nano" and controller.session.state == State.READY
        assert app_module.models.download_failures(tmp_path) == start
        assert download_state(tmp_path) == ("pending" if start < 3 else "failed")
        controller.tick()
        controller.tick()
        assert len(started_downloads()) == start  # not again before the next start
        controller.shutdown()
    warning.assert_not_called()
    again = harness.build(automatic_download=True)
    again.tick()
    again.tick()
    assert len(started_downloads()) == 3


def test_a_full_disk_starts_no_download(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"}, free=3_000_000_000)  # the model and 1 GB spare do not fit
    controller = harness.build(automatic_download=True)
    controller.tick()
    assert started_downloads() == [] and controller.fetch.model is None
    assert controller.window.status.text() == ("Cohere Transcribe 2 was not downloaded: "
                                               "it needs 2.4 GB of free disk space.")
    assert download_state(tmp_path) == "pending" and app_module.models.download_failures(tmp_path) == 1


def test_settings_shows_the_download_the_app_runs_and_does_not_end_it(harness, tmp_path):
    from whistle import ui

    fetch_scene(harness, {"cohere_nano", "parakeet"})
    controller = harness.build(automatic_download=True)
    controller.tick()
    process = FakeProcess.instances[-1]
    asked = Mock()
    harness.monkeypatch.setattr(ui.QMessageBox, "question", asked)
    seen = {}
    real = ui.SettingsDialog

    def settings_dialog(settings, window, root, **options):
        dialog = real(settings, None, root, **options)
        dialog.models_panel.timer.stop()
        row = dialog.models_panel.rows["cohere"]
        seen.update(fetch=options.get("fetch"), status=row["status"].text(), button=row["download"].text(),
                    others=dialog.models_panel.rows["whisper_small"]["download"].isEnabled())
        return SimpleNamespace(exec=lambda: (dialog.done(0), 0)[1], result_settings=None)

    harness.monkeypatch.setattr(app_module, "SettingsDialog", settings_dialog)
    controller.edit_settings()
    assert seen == {"fetch": controller.fetch, "status": "Downloading… 0%", "button": "Cancel", "others": False}
    asked.assert_not_called()  # closing Settings asks nothing: the download is the app's
    assert not process.killed and controller.fetch.model == "cohere"
    assert started_downloads() == ["cohere"]


def test_cancel_on_the_models_tab_stops_the_apps_download(harness, tmp_path):
    from whistle import ui

    fetch_scene(harness, {"cohere_nano", "parakeet"})
    controller = harness.build(automatic_download=True)
    controller.tick()
    panel = ui.ModelsPanel(tmp_path, "cohere_nano", fetch=controller.fetch)
    try:
        panel.rows["cohere"]["download"].click()  # reads Cancel
        assert FakeProcess.instances[-1].killed and controller.fetch.model is None
        assert download_state(tmp_path) == "stopped" and "cancelled" in panel.error.text()
        assert not controller.fetch_action.isVisible()
    finally:
        panel.detach()
        panel.deleteLater()


def test_quitting_ends_a_running_download(harness, tmp_path):
    fetch_scene(harness, {"cohere_nano", "parakeet"})
    controller = harness.build(automatic_download=True)
    controller.tick()
    stopped = Mock()
    controller.fetch.stopped.connect(stopped)
    controller.shutdown()
    assert FakeProcess.instances[-1].killed
    stopped.assert_not_called()  # quitting is not the user's Stop
    assert download_state(tmp_path) == "pending"


def test_models_panel_lets_a_partial_download_go_on_or_be_removed(models_panel, tmp_path, monkeypatch):
    panel, ui = models_panel.panel, models_panel.ui
    partial = ui.models.model_directory(tmp_path, "whisper_small") / ".cache" / "part.incomplete"
    partial.parent.mkdir(parents=True)
    partial.write_bytes(b"0" * 100)
    panel.refresh()
    row = panel.rows["whisper_small"]
    assert row["status"].text() == "Partly downloaded" and row["download"].text() == "Continue download"
    assert not row["remove"].isHidden() and row["remove"].isEnabled()
    asked = []
    monkeypatch.setattr(ui.QMessageBox, "question",
                        lambda parent, title, text: asked.append(text) or ui.QMessageBox.StandardButton.Yes)
    panel.remove("whisper_small")
    assert len(asked) == 1 and "partly downloaded" in asked[0]
    assert not partial.exists()
    assert row["status"].text() == "Not downloaded" and row["remove"].isHidden()


def test_no_model_is_offered_without_a_gpu_or_after_the_guide(harness):
    offer_scene(harness, {"parakeet"}, {"gguf": [], "openvino": []})
    controller = harness.build()
    assert controller.window.offer.isHidden() and controller.window.offered_model is None
    harness.monkeypatch.setattr(app_module.models, "_GPUS", BIG_GPU)
    controller._offer_due = True
    controller.tick()
    assert not controller.window.offer.isHidden()
    controller.finish_onboarding()
    controller.tick()
    assert controller.window.offer.isHidden() and controller.window.offered_model is None


def test_the_offer_goes_away_once_the_model_is_downloaded(harness):
    present = {"cohere_nano"}
    offer_scene(harness, present, BIG_GPU)
    controller = harness.build()
    assert controller.window.offered_model == "cohere"
    present.add("cohere")
    harness.monkeypatch.setattr(app_module, "SettingsDialog",
                                lambda *args, **options: SimpleNamespace(exec=lambda: 0, result_settings=None))
    controller.edit_settings()
    controller.tick()
    assert controller.window.offer.isHidden()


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
    from whistle import ui

    program, arguments = ui.download_command(tmp_path, "parakeet")
    assert arguments == ["-m", "whistle", "--root", str(tmp_path), "--download", "parakeet"]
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
    from whistle import ui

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
    from whistle import ui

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
    from whistle import postprocess as postprocess_module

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
                        lambda text, target, keys=None: pasted.append((text, target))
                        or (lambda: restored.append(True)))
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
    monkeypatch.setattr(app_module.system, "autostart_enabled", lambda root: False)
    monkeypatch.setattr(app_module.system, "set_autostart", lambda wanted, command: calls.append((wanted, command)))
    controller = harness.build()
    dialog = SimpleNamespace(exec=lambda: 1, result_settings=controller.settings, start_with_windows=True)
    monkeypatch.setattr(app_module, "SettingsDialog", lambda *args, **kwargs: dialog)
    controller.edit_settings()
    assert calls == [(True, app_module.system.autostart_command(controller.root))]


def test_start_menu_entry_is_added_and_removed_from_settings(harness, monkeypatch):
    controller = harness.build()
    dialog = SimpleNamespace(exec=lambda: 1, result_settings=controller.settings, in_start_menu=True)
    monkeypatch.setattr(app_module, "SettingsDialog", lambda *args, **kwargs: dialog)
    controller.edit_settings()
    assert harness.start_menu_writes == [(True, controller.root)]
    controller.edit_settings()  # (the fake says it is not there, so it is written again)
    monkeypatch.setattr(app_module.system, "start_menu_enabled", lambda root: True)
    controller.edit_settings()  # already there: left alone
    assert harness.start_menu_writes == [(True, controller.root)] * 2
    dialog.in_start_menu = False
    controller.edit_settings()
    assert harness.start_menu_writes[-1] == (False, controller.root)


def test_a_start_menu_entry_that_cannot_be_written_is_reported_and_settings_still_save(harness, monkeypatch):
    def refuse(wanted, root):
        raise OSError("access denied")

    warnings = []
    monkeypatch.setattr(app_module.system, "set_start_menu", refuse)
    monkeypatch.setattr(app_module.QMessageBox, "warning", lambda *args: warnings.append(args[1:]))
    controller = harness.build()
    dialog = SimpleNamespace(exec=lambda: 1, result_settings=replace(controller.settings, trailing_space=False),
                             in_start_menu=True)
    monkeypatch.setattr(app_module, "SettingsDialog", lambda *args, **kwargs: dialog)
    controller.edit_settings()
    assert warnings == [("Start menu", "Could not change it: access denied")]
    assert controller.settings.trailing_space is False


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
    assert harness.autostart_writes == [] and harness.start_menu_writes == []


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



def test_single_key_uses_the_hook_and_chords_use_registered_hotkeys(harness):
    controller = harness.build()
    assert harness.hotkeys[0].spec == "RightCtrl" and "on_abort" in harness.hotkeys[0].options
    controller._apply_settings(replace(controller.settings, hotkey="Ctrl+Alt+Space"))
    assert controller.hotkey.spec == "Ctrl+Alt+Space" and controller.hotkey.options == {"identifier": 1}


def test_single_key_only_claims_plain_escape(harness):
    controller = harness.build()
    press(controller)
    assert [key.spec for key in active_escape(harness)] == ["Escape"]


def test_double_tap_locks_hands_free_until_the_next_press(harness):
    controller = harness.build()
    press(controller)
    first_request = controller.session.request_id
    release(controller, 0.1)
    assert controller.session.state == State.RECORDING and controller._tap_timer.isActive()
    press(controller)  # second tap inside the window
    assert controller._locked and controller.session.request_id == first_request
    assert "Hands-free" in controller.window.status.text()
    release(controller, 0.1)  # release of the second tap changes nothing
    controller._tap_expired()
    assert controller.session.state == State.RECORDING and len(harness.recorders) == 1
    press(controller)  # one press finishes; what was said last is still transcribed
    assert controller.session.state == State.READY and not controller._locked
    assert len(harness.engine.submissions) == 1 and harness.recorders[-1].stop_calls == 1


def test_lone_tap_is_discarded_with_a_hint_and_never_transcribed(harness):
    controller = harness.build()
    press(controller)
    release(controller, 0.1)
    controller._tap_timer.stop()
    controller._tap_expired()
    assert controller.session.state == State.READY and harness.engine.submissions == []
    assert "double-tap" in controller.window.status.text()
    assert harness.recorders[-1].close_calls == 1
    controller.notice.assert_called_once()
    press(controller)
    release(controller, 0.1)
    controller._tap_expired()
    controller.notice.assert_called_once()  # the hint is not repeated within 30 seconds


def test_chord_with_the_trigger_key_discards_silently(harness):
    controller = harness.build()
    press(controller)
    controller._shortcut_aborted()
    assert controller.session.state == State.READY and harness.engine.submissions == []
    controller.notice.assert_not_called()
    release(controller, 1.0)  # the late release belongs to nothing
    assert controller.session.state == State.READY


def test_abort_never_ends_a_locked_hands_free_session(harness):
    controller = harness.build()
    press(controller)
    release(controller, 0.1)
    press(controller)
    controller._shortcut_aborted()
    assert controller.session.state == State.RECORDING and controller._locked


def lock_hands_free(controller):
    press(controller)
    release(controller, 0.1)
    press(controller)
    release(controller, 0.1)
    assert controller._locked and controller.session.state == State.RECORDING


def pause_after_speech(recorder, speech=1.2, silence=1.0):
    recorder.speech_seconds, recorder.silence_seconds, recorder.elapsed = speech, silence, speech + silence


def segment_result(harness, index=-1, text="Hello there."):
    request_id = harness.engine.submissions[index][0]
    return {"kind": "result", "request_id": request_id, "text": text, "raw_text": text.lower(),
            "seconds": 0.3, "chunks": 1}


def test_hands_free_inserts_each_utterance_at_a_pause_and_keeps_listening(harness):
    controller = harness.build()
    lock_hands_free(controller)
    recorder = harness.recorders[-1]
    recorder.speech_seconds, recorder.silence_seconds = 1.2, 0.3   # still talking
    controller.tick()
    assert recorder.segments_taken == 0 and harness.engine.submissions == []
    pause_after_speech(recorder)
    controller.tick()
    assert recorder.segments_taken == 1 and len(harness.engine.submissions) == 1
    assert controller.session.state == State.RECORDING and recorder.held
    controller.handle_event(segment_result(harness, text="First sentence."))
    harness.insertion.assert_called_once_with("First sentence. ", harness.target)
    assert controller.session.state == State.RECORDING  # still listening
    entry = controller.history.entries[0]
    assert entry.note == "hands-free" and entry.audio is not None


def test_hands_free_utterances_are_transcribed_one_at_a_time_in_order(harness):
    controller = harness.build()
    lock_hands_free(controller)
    recorder = harness.recorders[-1]
    for _ in range(2):
        pause_after_speech(recorder)
        controller.tick()
    assert len(harness.engine.submissions) == 1 and len(controller._segments) == 1
    controller.handle_event(segment_result(harness, text="One."))
    assert len(harness.engine.submissions) == 2
    controller.handle_event(segment_result(harness, text="Two."))
    assert [call.args[0] for call in harness.insertion.call_args_list] == ["One. ", "Two. "]


def test_hands_free_ignores_silence_and_ends_itself_after_the_idle_limit(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, handsfree_idle_seconds=10)
    lock_hands_free(controller)
    recorder = harness.recorders[-1]
    recorder.speech_seconds, recorder.silence_seconds, recorder.elapsed = 0.0, 5.0, 5.0
    controller.tick()
    assert recorder.segments_taken == 0  # short silence: just keep listening
    for _ in range(10):                  # ten one-second silent stretches, each discarded untranscribed
        recorder.speech_seconds, recorder.silence_seconds, recorder.elapsed = 0.0, 9.0, 9.0
        controller.tick()
        if controller.session.state != State.RECORDING:
            break
    assert controller.session.state == State.READY and not controller._locked
    assert harness.engine.submissions == [] and "silence" in controller.window.status.text()
    controller.notice.assert_called()


def test_long_speech_without_a_pause_is_cut_at_the_segment_limit(harness):
    controller = harness.build()
    lock_hands_free(controller)
    recorder = harness.recorders[-1]
    recorder.speech_seconds, recorder.silence_seconds, recorder.elapsed = 26.0, 0.0, 26.5
    controller.tick()
    assert recorder.segments_taken == 1 and len(harness.engine.submissions) == 1


def test_escape_in_hands_free_drops_waiting_and_in_flight_utterances(harness):
    controller = harness.build()
    lock_hands_free(controller)
    recorder = harness.recorders[-1]
    for _ in range(2):
        pause_after_speech(recorder)
        controller.tick()
    late = segment_result(harness, text="Do not type this.")
    controller.cancel()
    assert controller.session.state == State.READY and not controller._segments
    controller.handle_event(late)
    harness.insertion.assert_not_called()
    assert controller.history.entries == [] and len(harness.engine.submissions) == 1


def test_hands_free_never_presses_enter(harness, monkeypatch):
    sent = []
    monkeypatch.setattr(app_module, "send_keys", lambda target, keys: sent.append(keys))
    controller = harness.build()
    controller.settings = replace(controller.settings, auto_submit="enter")
    lock_hands_free(controller)
    pause_after_speech(harness.recorders[-1])
    controller.tick()
    controller.handle_event(segment_result(harness))
    assert harness.insertion.call_count == 1 and sent == []


def test_hands_free_keeps_text_when_no_field_was_focused(harness):
    controller = harness.build()
    lock_hands_free(controller)
    harness.capture.side_effect = NativeError("No focused text field")
    pause_after_speech(harness.recorders[-1])
    controller.tick()
    controller.handle_event(segment_result(harness, text="Kept for you."))
    harness.insertion.assert_not_called()
    assert controller.history.entries[0].note == "hands-free; not inserted"
    assert controller.window.transcript.toPlainText() == "Kept for you."


def test_engine_failure_keeps_hands_free_utterances_in_history(harness):
    controller = harness.build()
    lock_hands_free(controller)
    recorder = harness.recorders[-1]
    for _ in range(2):
        pause_after_speech(recorder)
        controller.tick()
    request_id = harness.engine.submissions[0][0]
    controller.handle_event({"kind": "error", "request_id": request_id, "message": "Speech engine timed out."})
    notes = [entry.note for entry in controller.history.entries]
    assert notes.count("not transcribed: Speech engine timed out.") >= 2
    assert controller.session.state == State.ERROR and not controller._segments
    harness.insertion.assert_not_called()


def test_dictation_right_after_hands_free_waits_for_the_last_utterance(harness):
    controller = harness.build()
    lock_hands_free(controller)
    press(controller)                      # finish: the final utterance is submitted
    assert len(harness.engine.submissions) == 1
    press(controller)                      # an ordinary hold-to-talk dictation straight away
    release(controller, 1.0)
    assert controller.session.state == State.PROCESSING and len(harness.engine.submissions) == 1
    controller.handle_event(segment_result(harness, 0, text="Last hands-free words."))
    assert len(harness.engine.submissions) == 2   # now the held dictation goes in
    controller.handle_event(result(harness.engine.submissions[1][0], "Typed after."))
    assert [call.args[0] for call in harness.insertion.call_args_list] == ["Last hands-free words. ", "Typed after. "]


# Overlay states, the home card and the redesigned Settings page ---------------------------

def test_overlay_goes_from_listening_to_writing_to_an_inserted_tick(harness):
    controller = harness.build()
    press(controller)
    pill = controller.indicator
    assert pill.state == "listening" and pill.label.text() == "Listening" and not pill.chip.isVisibleTo(pill)
    release(controller, 1.0)
    assert pill.state == "working" and pill.label.text() == "Writing…"
    controller.handle_event(result(controller.session.request_id))
    assert pill.state == "done" and pill.label.text() == "Inserted" and pill.temporary
    pill._expire()  # the tick's time is up
    assert not pill.isVisible() and not pill.temporary


@pytest.mark.parametrize("outcome", ["no_speech", "microphone_test", "insertion_failed"])
def test_overlay_shows_no_tick_when_nothing_was_inserted(harness, outcome):
    controller = harness.build()
    if outcome == "insertion_failed":
        harness.insertion.side_effect = NativeError("No focused field")
    request_id = begin_processing(controller, preview=outcome == "microphone_test")
    controller.handle_event(result(request_id, text="" if outcome == "no_speech" else "Hello."))
    pill = controller.indicator
    assert pill.state != "done"
    if outcome == "insertion_failed":  # says so, and how to get the text
        assert pill.state == "problem" and pill.temporary and "Not inserted" in pill.label.text()
    else:
        assert not pill.isVisible()


def test_two_languages_show_a_badge_and_then_the_language_that_was_written(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, language=None, spoken_languages=["en", "de"])
    press(controller)
    pill = controller.indicator
    assert pill.chip.text() == "EN · DE" and pill.chip.isVisibleTo(pill)
    release(controller, 1.0)
    controller.handle_event({**result(controller.session.request_id, "Guten Morgen."), "language": "de"})
    assert pill.state == "done" and pill.chip.text() == "DE"


def test_hands_free_overlay_names_the_key_and_survives_each_utterance(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, language=None, spoken_languages=["en", "de"])
    lock_hands_free(controller)
    pill = controller.indicator
    assert pill.state == "handsfree" and "Right Ctrl to finish" in pill.label.text()
    recorder = harness.recorders[-1]
    pause_after_speech(recorder)
    controller.tick()
    controller.handle_event({**segment_result(harness, text="Erster Satz."), "language": "de"})
    assert pill.isVisible() and pill.state == "handsfree" and pill.chip.text() == "DE"
    controller.tick()
    assert "Hands-free" in pill.label.text()


def test_ending_hands_free_keeps_the_overlay_until_the_last_words_are_in(harness):
    controller = harness.build()
    lock_hands_free(controller)
    press(controller)  # finish: the last utterance is still to be written
    pill = controller.indicator
    assert controller.session.state == State.READY and pill.state == "working" and pill.isVisible()
    controller.handle_event(segment_result(harness, text="Last words."))
    assert pill.state == "done" and pill.temporary
    pill._expire()
    assert not pill.isVisible()


def test_ending_hands_free_with_nothing_said_hides_the_overlay(harness):
    controller = harness.build()
    lock_hands_free(controller)
    harness.recorders[-1].speech_seconds = 0.0
    press(controller)
    assert harness.engine.submissions == [] and not controller.indicator.isVisible()


def test_home_card_shows_the_last_dictation_not_the_selected_history_row(harness):
    controller = harness.build()
    for text in ("First dictation.", "Second dictation."):
        controller.handle_event(result(begin_processing(controller), text))
    window = controller.window
    assert window.last_text.text() == "Second dictation."
    window.history_list.setCurrentRow(1)  # look at the older one
    assert window.transcript.toPlainText() == "First dictation."
    assert window.last_text.text() == "Second dictation."
    controller.clear()
    assert window.last_text.text() == window.LAST_EMPTY


def test_cancel_and_retry_buttons_are_only_on_screen_when_they_apply(harness):
    controller = harness.build()
    window = controller.window
    assert window.cancel_button.isHidden() and window.retry_button.isHidden()
    press(controller)
    assert not window.cancel_button.isHidden() and window.retry_button.isHidden()
    controller.cancel()
    controller.handle_event({"kind": "error", "request_id": None, "message": "Speech engine stopped."})
    assert window.cancel_button.isHidden() and not window.retry_button.isHidden()


def test_tray_icon_and_windows_follow_the_chosen_theme(harness):
    from whistle.theme import DARK, LIGHT, stylesheet

    controller = harness.build()
    controller._apply_settings(replace(controller.settings, theme="light"))
    assert controller.palette is LIGHT and harness.qt.styleSheet() == stylesheet(LIGHT)
    assert set(controller._tray_icons) <= {("sand", False), ("sand", True)}
    controller._apply_settings(replace(controller.settings, theme="dark"))
    assert controller.palette is DARK and harness.qt.styleSheet() == stylesheet(DARK)


def test_a_new_copy_starts_in_the_default_design_and_the_command_line_can_choose(harness):
    from whistle import designs, theme

    controller = harness.build(design=None)
    assert controller.settings.design == designs.DEFAULT == "sand" == controller.design.id == designs.active().id
    assert controller.palette == controller.design.palette("dark") == theme.active()
    assert harness.qt.styleSheet() == controller.design.stylesheet(controller.palette)
    assert controller.window.scene is None and not controller.window.plate.isHidden()  # the window of 0.7.0
    assert [name for name, action in controller.design_actions.items() if action.isChecked()] == ["sand"]
    other = harness.build(design="departures")
    assert other.settings.design == "departures" == other.design.id and other.window.scene is not None
    assert other.window.plate.isHidden()


def test_choosing_a_design_changes_the_window_the_pill_and_the_tray_and_is_remembered(harness, tmp_path):
    from whistle import designs
    from whistle.config import load_settings

    controller = harness.build()
    window, pill = controller.window, controller.indicator
    window.set_onboarding(False)  # a new copy opens with the first-run guide; this is the everyday page
    assert controller.design.id == "sand" and window.scene is None
    assert [action.text().partition("\t")[0] for action in controller.design_menu.actions()] == \
        [d.label for d in designs.every()]
    said = window.status.text()
    for name in ("chrome", "departures", "terminal"):
        controller.choose_design(name)
        design = designs.get(name)
        assert controller.settings.design == name == controller.design.id == designs.active().id
        assert load_settings(tmp_path / "data" / "settings.json").design == name
        assert isinstance(window.scene, designs.Scene) and window.plate.isHidden()
        assert window.preview_button.parent() is window.scene
        assert controller.palette == design.palette("dark")
        assert harness.qt.styleSheet() == design.stylesheet(design.palette("dark"))
        assert [key for key, action in controller.design_actions.items() if action.isChecked()] == [name]
        # The menu says which one is on in words too: an icon hides the tick of a checked entry.
        assert [key for key, action in controller.design_actions.items() if action.text().endswith("\tin use")] == [name]
        assert controller.design_actions[name].font().bold()
        assert (name, False) in controller._tray_icons
        assert window.status.text() == said == window.scene.facts.status  # a new look is no news
        pill.display("Listening", harness.qt.primaryScreen(), meter=True, state="listening")
        assert pill.height() == design.pill.HEIGHT and pill.label.isHidden()
        pill.hide()
    controller.choose_design("sand")
    assert controller.settings.design == "sand" and window.scene is None and not window.plate.isHidden()
    assert controller.palette is controller.design.palette("dark")
    controller.choose_design("no-such-design")  # not a design: nothing changes, nothing is saved
    assert controller.settings.design == "sand" and controller.design_actions["sand"].isChecked()


def test_the_design_cannot_change_in_the_middle_of_a_dictation(harness):
    controller = harness.build()
    window = controller.window
    press(controller)
    assert controller.session.state == State.RECORDING
    assert not window.design_button.isEnabled() and not controller.design_menu.isEnabled()
    controller.choose_design("chrome")
    assert controller.settings.design == "sand" and window.scene is None
    assert controller.design_actions["sand"].isChecked() and not controller.design_actions["chrome"].isChecked()
    controller.cancel()
    assert window.design_button.isEnabled() and controller.design_menu.isEnabled()
    controller.choose_design("chrome")
    assert controller.settings.design == "chrome" and window.scene is not None


@pytest.mark.parametrize("name", ["chrome", "departures", "terminal"])
def test_a_dictation_runs_through_every_state_in_every_design(harness, name):
    controller = harness.build(design=name)
    window, scene = controller.window, controller.window.scene
    assert scene.facts.page == "guide" and scene.buttons == ()  # a new copy opens with the first-run guide
    window.set_onboarding(False)
    assert scene.state == "idle" and scene.shown_buttons() == [window.preview_button]
    assert window.preview_button.text() == "Test microphone" and not window.preview_button.property("stop")
    controller.toggle(preview=True)
    assert scene.state == "listening" and window.preview_button.property("stop") is True
    assert scene.shown_buttons() == [window.preview_button, window.cancel_button]
    assert (window.preview_button.text(), scene.facts.status) == ("Stop recording", window.status.text())
    assert not window.grab().toImage().isNull() and not controller.indicator.grab().toImage().isNull()
    request_id = controller.session.request_id
    controller.toggle()
    assert scene.state == "working" and not window.preview_button.property("stop")
    assert not window.grab().toImage().isNull() and not controller.indicator.grab().toImage().isNull()
    harness.engine.events.append(result(request_id, "Hello from the test."))
    controller.tick()
    assert scene.facts.last == "Hello from the test." and scene.facts.last_words == 4
    assert scene.shown_buttons() == [window.preview_button]
    assert not window.grab().toImage().isNull() and not controller.indicator.grab().toImage().isNull()
    controller.handle_event({"kind": "error", "request_id": None, "message": "Speech engine stopped."})
    assert scene.state == "problem" and scene.shown_buttons() == [window.preview_button, window.retry_button]
    assert not window.grab().toImage().isNull()


def open_settings(harness, monkeypatch, tmp_path, settings=None):
    from whistle import ui

    monkeypatch.setattr(ui, "input_devices", lambda: [])
    return ui, ui.SettingsDialog(settings or Settings(), root=tmp_path / "empty")


def test_settings_languages_are_ticked_and_several_mean_automatic(harness, monkeypatch, tmp_path):
    _, dialog = open_settings(harness, monkeypatch, tmp_path)
    try:
        assert [code for code, box in dialog.language_boxes.items() if box.isChecked()] == ["en"]
        assert "written as English" in dialog.language_note.text()
        dialog.language_boxes["de"].setChecked(True)
        assert "English or German" in dialog.language_note.text()
        saved = dialog.collect()
        assert saved.language is None and saved.spoken_languages == ["en", "de"]
        dialog.language_boxes["en"].setChecked(False)
        saved = dialog.collect()
        assert saved.language == "de" and saved.spoken_languages == ["de"]
        dialog.recognizer.setCurrentIndex(dialog.recognizer.findData("parakeet_en"))
        assert "English only" in dialog.language_note.text() and dialog.language_note.objectName() == "warning"
        dialog.language_boxes["de"].setChecked(False)
        assert dialog.language_note.objectName() == "danger"
        with pytest.raises(ValueError, match="at least one language"):
            dialog.collect()
    finally:
        dialog.deleteLater()


def test_settings_reopen_with_the_saved_languages_hands_free_and_theme(harness, monkeypatch, tmp_path):
    stored = replace(Settings(), language=None, spoken_languages=["de", "en"], handsfree_pause_ms=1400,
                     handsfree_idle_seconds=0, theme="light", overlay="caret")
    _, dialog = open_settings(harness, monkeypatch, tmp_path, stored)
    try:
        saved = dialog.collect()
        assert saved.language is None and sorted(saved.spoken_languages) == ["de", "en"]
        assert (saved.handsfree_pause_ms, saved.handsfree_idle_seconds, saved.theme, saved.overlay) == (
            1400, 0, "light", "caret")
        dialog.handsfree_pause.setCurrentIndex(dialog.handsfree_pause.findData(600))
        dialog.handsfree_idle.setCurrentIndex(dialog.handsfree_idle.findData(120))
        dialog.theme.setCurrentIndex(dialog.theme.findData("dark"))
        saved = dialog.collect()
        assert (saved.handsfree_pause_ms, saved.handsfree_idle_seconds, saved.theme) == (600, 120, "dark")
    finally:
        dialog.deleteLater()


def test_settings_keep_a_hand_written_hands_free_value(harness, monkeypatch, tmp_path):
    stored = replace(Settings(), handsfree_pause_ms=1100, handsfree_idle_seconds=45)
    _, dialog = open_settings(harness, monkeypatch, tmp_path, stored)
    try:
        saved = dialog.collect()
        assert (saved.handsfree_pause_ms, saved.handsfree_idle_seconds) == (1100, 45)
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize("vkey, expected, style", [
    (0xA3, "RightCtrl", "muted"),      # a usable key replaces the shortcut
    (0x14, "CapsLock", "muted"),
    (0x41, "F9", "danger"),            # the letter A cannot be a one-key shortcut
    (0x1B, "F9", "muted"),             # Escape keeps the current key
    (None, "F9", "muted"),             # nothing pressed in time
])
def test_settings_capture_a_key_by_pressing_it(harness, monkeypatch, tmp_path, vkey, expected, style):
    ui, dialog = open_settings(harness, monkeypatch, tmp_path, replace(Settings(), hotkey="F9"))
    try:
        dialog._capturing = True
        dialog._key_captured(vkey)
        assert dialog.hotkey.text() == expected and dialog.key_note.objectName() == style
        assert dialog.capture_button.isEnabled() and not dialog._capturing
    finally:
        dialog.deleteLater()


def test_settings_capture_runs_off_the_ui_thread_and_reports_back(harness, monkeypatch, tmp_path):
    import threading
    import time as real_time

    ui, dialog = open_settings(harness, monkeypatch, tmp_path, replace(Settings(), hotkey="F9"))
    seen = {}

    def fake_capture(timeout):
        seen["thread"], seen["timeout"] = threading.current_thread().name, timeout
        return 0x13  # Pause

    monkeypatch.setattr(ui, "capture_key", fake_capture)
    try:
        dialog._start_capture()
        assert not dialog.capture_button.isEnabled() and dialog.key_note.objectName() == "warning"
        dialog._start_capture()  # a second click while waiting does nothing
        deadline = real_time.monotonic() + 5
        while dialog.hotkey.text() != "Pause" and real_time.monotonic() < deadline:
            harness.qt.processEvents()
            real_time.sleep(0.01)
        assert dialog.hotkey.text() == "Pause" and dialog.capture_button.isEnabled()
        assert seen == {"thread": "whistle-key-capture-wait", "timeout": dialog.CAPTURE_SECONDS}
    finally:
        dialog.deleteLater()


# Delivery methods and the write-again shortcut ------------------------------------------------

@pytest.mark.parametrize("method", ["paste", "paste_ctrl_shift_v", "paste_shift_insert"])
def test_paste_methods_use_their_own_keystroke_and_restore_the_clipboard(harness, monkeypatch, method):
    from whistle.clipboard import PASTE_KEYS

    calls, restored = [], []
    monkeypatch.setattr(app_module, "paste_text",
                        lambda text, target, keys=None: calls.append((text, target, keys)) or (lambda: restored.append(1)))
    controller = harness.build()
    controller.settings = replace(controller.settings, insert_method=method)
    controller.handle_event(result(begin_processing(controller)))
    assert calls == [("Hello world. ", harness.target, PASTE_KEYS[method])]
    harness.insertion.assert_not_called()
    controller.shutdown()  # pending clipboard restores run before exit
    assert restored == [1]


def test_paste_keystrokes_are_what_they_say():
    from whistle import clipboard as clip

    names = {clip.VK_CONTROL: "Ctrl", clip.VK_SHIFT: "Shift", clip.VK_V: "V", clip.VK_INSERT: "Insert"}
    pressed = {method: [names[key] for key, flags in keys if not flags & clip.KEYEVENTF_KEYUP]
               for method, keys in clip.PASTE_KEYS.items()}
    assert pressed == {"paste": ["Ctrl", "V"], "paste_ctrl_shift_v": ["Ctrl", "Shift", "V"],
                       "paste_shift_insert": ["Shift", "Insert"]}
    for keys in clip.PASTE_KEYS.values():  # every key that goes down comes up again
        down = [key for key, flags in keys if not flags & clip.KEYEVENTF_KEYUP]
        up = [key for key, flags in keys if flags & clip.KEYEVENTF_KEYUP]
        assert sorted(down) == sorted(up)
    insert_flags = [flags for key, flags in clip.PASTE_KEYS["paste_shift_insert"] if key == clip.VK_INSERT]
    assert all(flags & clip.KEYEVENTF_EXTENDEDKEY for flags in insert_flags)


def test_copy_only_puts_the_text_on_the_clipboard_and_never_types(harness):
    controller = harness.build()
    controller.settings = replace(controller.settings, insert_method="copy", auto_submit="enter")
    keys = Mock()
    harness.monkeypatch.setattr(app_module, "send_keys", keys)
    controller.handle_event(result(begin_processing(controller)))
    harness.insertion.assert_not_called()
    keys.assert_not_called()  # nothing was inserted, so Enter is not pressed either
    assert harness.qt.clipboard().text() == "Hello world. "
    assert "Ctrl+V" in controller.window.status.text() and "Copied" in controller.indicator.label.text()
    assert controller.history.entries[0].note == "copied"
    harness.qt.clipboard().clear()


def test_a_dictation_that_was_only_copied_is_not_called_written(harness):
    from whistle.designs import base

    controller = harness.build(design="chrome")
    window, scene = controller.window, controller.window.scene
    window.set_onboarding(False)
    harness.monkeypatch.setattr(app_module, "send_keys", Mock())
    controller.settings = replace(controller.settings, insert_method="copy")
    controller.handle_event(result(begin_processing(controller)))
    assert window.copied and scene.facts.copied and scene.state == "done"
    assert base.title("done", scene.facts) == "Copied" and scene._wanted() == "copied."
    assert not window.grab().toImage().isNull()
    harness.qt.clipboard().clear()
    controller.settings = replace(controller.settings, insert_method="type")
    controller.handle_event(result(begin_processing(controller)))
    assert not window.copied and not scene.facts.copied and scene.state == "done"
    assert base.title("done", scene.facts) == "Written" and scene._wanted() == "written."


def test_the_window_is_told_how_the_recording_ends(harness):
    controller = harness.build()
    window = controller.window
    press(controller)  # held: letting go ends it
    assert controller.session.state == State.RECORDING and window.facts().ends == "release"
    controller.cancel()
    controller.settings = replace(controller.settings, shortcut_mode="toggle")
    press(controller)
    assert window.facts().ends == "press"
    controller.cancel()
    controller.settings = replace(controller.settings, shortcut_mode="hold_or_toggle")
    press(controller)
    assert window.facts().ends == "release"
    release(controller, 0.1)  # a tap keeps it recording until the next press
    assert controller.session.state == State.RECORDING and window.facts().ends == "press"
    controller.cancel()
    controller.settings = replace(controller.settings, shortcut_mode="hold_or_double_tap")
    controller.toggle(preview=True)  # the microphone test is ended by a click or a press, whatever the key does
    assert controller.session.state == State.RECORDING and window.facts().ends == "press"
    controller.cancel()
    controller.settings = replace(controller.settings, cancel_with_escape=False)
    window.apply_settings(controller.settings)
    assert not window.facts().escape


def test_write_again_shortcut_is_registered_and_follows_the_settings(harness):
    controller = harness.build()
    listener = controller.paste_last_hotkey
    assert listener.spec == "Alt+Shift+Z" and listener.started and listener.options == {"identifier": 5}
    controller.paste_last()  # nothing dictated yet: nothing happens
    harness.insertion.assert_not_called()
    controller.handle_event(result(begin_processing(controller), "Send this."))
    harness.insertion.reset_mock()
    listener.on_trigger()
    harness.qt.processEvents()
    harness.insertion.assert_called_once_with("Send this.", harness.target)
    controller._apply_settings(replace(controller.settings, paste_last_hotkey="Ctrl+Alt+L"))
    assert not listener.started and controller.paste_last_hotkey.spec == "Ctrl+Alt+L"
    controller._apply_settings(replace(controller.settings, paste_last_hotkey=""))
    assert controller.paste_last_hotkey is None
    controller.shutdown()


def test_write_again_does_nothing_while_dictating_and_reports_failures(harness):
    controller = harness.build()
    controller.handle_event(result(begin_processing(controller), "Earlier text."))
    harness.insertion.reset_mock()
    press(controller)
    controller.paste_last()
    harness.insertion.assert_not_called()
    controller.cancel()
    harness.insertion.side_effect = NativeError("The active window changed")
    controller.paste_last()
    assert "could not be written" in controller.window.status.text()


def test_a_taken_write_again_shortcut_never_blocks_start_up(harness):
    harness.hotkey_state.error = NativeError("already registered")
    controller = harness.build()
    assert controller.paste_last_hotkey is None


def test_hands_free_utterance_without_a_field_at_the_pause_lands_where_the_cursor_is_later(harness):
    controller = harness.build()
    lock_hands_free(controller)
    harness.capture.side_effect = NativeError("No focused field")
    pause_after_speech(harness.recorders[-1])
    controller.tick()
    assert controller._segment_inflight["target"] == app_module.LATER
    harness.capture.side_effect = None
    controller.handle_event(segment_result(harness, text="Found a field."))
    harness.insertion.assert_called_once_with("Found a field. ", harness.target)


def test_settings_offer_every_delivery_method_and_the_write_again_shortcut(harness, monkeypatch, tmp_path):
    _, dialog = open_settings(harness, monkeypatch, tmp_path)
    try:
        methods = [dialog.insert_method.itemData(i) for i in range(dialog.insert_method.count())]
        assert methods == ["type", "paste", "paste_ctrl_shift_v", "paste_shift_insert", "copy"]
        assert dialog.paste_last.text() == "Alt+Shift+Z"
        dialog.insert_method.setCurrentIndex(dialog.insert_method.findData("paste_shift_insert"))
        dialog.paste_last.setText("ctrl+alt+l")
        saved = dialog.collect()
        assert (saved.insert_method, saved.paste_last_hotkey) == ("paste_shift_insert", "Ctrl+Alt+L")
        dialog.paste_last.setText("   ")
        assert dialog.collect().paste_last_hotkey == ""
        dialog.paste_last.setText("RightCtrl")  # the dictation key itself
        with pytest.raises(Exception, match="must differ"):
            dialog.collect()
    finally:
        dialog.deleteLater()


# Statistics, the first-run guide and the quick check ----------------------------------------

def test_statistics_count_dictations_but_not_microphone_tests_and_hold_no_text(harness):
    controller = harness.build()
    controller.handle_event(result(begin_processing(controller), "Four words right here."))
    controller.handle_event(result(begin_processing(controller, preview=True), "A microphone test only."))
    assert controller.stats.words_total == 4 and controller.stats.dictations == 1
    assert controller.window.stat_values["total"].text() == "4"
    saved = controller.stats_path.read_text(encoding="utf-8")
    assert '"words_total": 4' in saved and "Four" not in saved
    lock_hands_free(controller)
    pause_after_speech(harness.recorders[-1])
    controller.tick()
    controller.handle_event(segment_result(harness, text="Two more."))
    assert controller.stats.words_total == 6


def test_statistics_are_loaded_at_start_and_a_write_failure_is_not_fatal(harness, tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "stats.json").write_text(
        '{"words_total": 1200, "seconds_total": 480.0, "dictations": 40, "day": "2000-01-01", "words_today": 7}',
        encoding="utf-8")
    controller = harness.build()
    values = controller.window.stat_values
    assert (values["total"].text(), values["today"].text(), values["wpm"].text()) == ("1,200", "0", "150")
    harness.monkeypatch.setattr(controller.stats, "save", Mock(side_effect=OSError("disk full")))
    controller.handle_event(result(begin_processing(controller)))
    harness.insertion.assert_called_once()  # the dictation itself is unaffected


def test_first_run_shows_the_guide_until_done_and_remembers_it(harness):
    controller = harness.build()
    window = controller.window
    assert window.onboarding and window.welcome_key.text() == "Right Ctrl"
    assert [code for code, box in window.welcome_languages.items() if box.isChecked()] == ["en"]
    window.welcome_languages["de"].click()
    assert controller.settings.language is None and controller.settings.spoken_languages == ["en", "de"]
    assert "English + German" in window.shortcut.text()
    window.welcome_languages["en"].click()
    assert (controller.settings.language, controller.settings.spoken_languages) == ("de", ["de"])
    window.welcome_languages["de"].click()  # the last language cannot be unticked
    assert window.welcome_languages["de"].isChecked() and controller.settings.spoken_languages == ["de"]
    window.welcome_done.click()
    assert not window.onboarding and controller.settings.onboarded
    assert app_module.load_settings(controller.settings_path).onboarded
    again = harness.build()
    assert not again.window.onboarding


def test_guide_buttons_open_settings_and_the_quick_check(harness):
    controller = harness.build()
    opened = []
    dialog = SimpleNamespace(exec=lambda: opened.append("settings") or 0, result_settings=None)
    harness.monkeypatch.setattr(app_module, "SettingsDialog", Mock(return_value=dialog))
    harness.monkeypatch.setattr(app_module, "SelfTestDialog", Mock(
        return_value=SimpleNamespace(exec=lambda: opened.append("check"), key_event=lambda *a: None)))
    controller.window.welcome_change.click()
    controller.window.welcome_check.click()
    assert opened == ["settings", "check"]


def test_quick_check_listens_to_the_key_instead_of_recording(harness):
    controller = harness.build()
    events = []

    def run_dialog():
        press(controller)
        release(controller, 0.25)
        controller._shortcut_aborted()
        assert controller.session.state == State.READY and not harness.recorders
        return 0

    fake = SimpleNamespace(exec=run_dialog, key_event=lambda kind, held=0.0: events.append((kind, held)))
    factory = Mock(return_value=fake)
    harness.monkeypatch.setattr(app_module, "SelfTestDialog", factory)
    controller.self_test()
    assert events == [("down", 0.0), ("up", 0.25), ("abort", 0.0)]
    assert factory.call_args.kwargs["engine_ready"] is True and controller._key_probe is None
    press(controller)  # afterwards the key dictates again
    assert controller.session.state == State.RECORDING
    controller.self_test()  # not while dictating
    assert factory.call_count == 1


class CheckRecorder:
    def __init__(self, loudest=0.1, error=None, **_options):
        self.level, self.loudest, self.error, self.closed = loudest, loudest, error, 0

    def start(self):
        if self.error:
            raise self.error

    def close(self):
        self.closed += 1


def build_check(harness, **options):
    from whistle import ui

    recorders = []

    def factory(**kwargs):
        recorder = CheckRecorder(options.get("loudest", 0.1), options.get("mic_error"))
        recorders.append(recorder)
        return recorder

    dialog = ui.SelfTestDialog(Settings(), recorder_factory=factory, engine_ready=options.get("ready", True),
                               engine_label="Test model", capture=options.get("capture", lambda: "target"),
                               type_text=options.get("type_text"), paste=options.get("paste"), step_ms=1)
    return dialog, recorders


def spin(harness, condition, seconds=5.0):
    import time as real_time

    deadline = real_time.monotonic() + seconds
    while not condition() and real_time.monotonic() < deadline:
        harness.qt.processEvents()
        real_time.sleep(0.005)
    assert condition()


def test_quick_check_reports_engine_and_key(harness):
    dialog, _ = build_check(harness, ready=False)
    try:
        assert dialog.results["engine"][0] == "warn" and dialog.results["key"][0] == "wait"
        dialog.key_event("up", 0.2)  # a release with no press before it means nothing
        assert dialog.results["key"][0] == "wait"
        dialog.key_event("down")
        assert dialog.results["key"][0] == "run"
        dialog.key_event("up", 0.31)
        assert dialog.results["key"] == ("ok", "Windows delivered the press and the release (held 0.31 s).")
        report = dialog.report()
        assert "key: ok" in report and "RightCtrl" in report and "engine: warn" in report
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize("loudest, state", [(0.1, "ok"), (0.008, "warn"), (0.0005, "fail"), (0.0, "fail")])
def test_quick_check_grades_the_microphone_and_discards_the_audio(harness, loudest, state):
    dialog, recorders = build_check(harness, loudest=loudest)
    try:
        dialog.LISTEN_MS = 100
        dialog.listen()
        dialog.listen()  # a second click while listening opens nothing new
        assert len(recorders) == 1 and not dialog.listen_button.isEnabled()
        spin(harness, lambda: dialog.results["microphone"][0] != "run")
        assert dialog.results["microphone"][0] == state
        assert recorders[0].closed == 1 and dialog.listen_button.isEnabled()
    finally:
        dialog.deleteLater()


def test_quick_check_reports_a_microphone_that_cannot_be_opened(harness):
    dialog, recorders = build_check(harness, mic_error=OSError("device in use"))
    try:
        dialog.listen()
        assert dialog.results["microphone"][0] == "fail" and "device in use" in dialog.results["microphone"][1]
        assert recorders[0].closed == 1
    finally:
        dialog.deleteLater()


def test_quick_check_types_and_pastes_into_its_own_box_and_checks_the_clipboard(harness):
    harness.qt.clipboard().setText("what I copied earlier")
    box = {}
    restored = []

    def type_text(text, target):
        box["dialog"].scratch.setText(text)

    def paste(text, target):
        harness.qt.clipboard().setText(text)
        box["dialog"].scratch.setText(text)
        return lambda: (restored.append(1), harness.qt.clipboard().setText("what I copied earlier"))

    dialog, _ = build_check(harness, type_text=type_text, paste=paste)
    box["dialog"] = dialog
    try:
        dialog.test_writing()
        assert not dialog.write_button.isEnabled()
        spin(harness, lambda: dialog.results["writing"][0] != "run")
        state, detail = dialog.results["writing"]
        assert state == "ok" and detail == "Typing ✓  ·  Pasting ✓  ·  Clipboard put back ✓"
        assert restored == [1] and dialog.scratch.text() == "" and dialog.write_button.isEnabled()
        assert harness.qt.clipboard().text() == "what I copied earlier"
    finally:
        dialog.deleteLater()
        harness.qt.clipboard().clear()


@pytest.mark.parametrize("typing_works, pasting_works, state, advice", [
    (True, False, "warn", "Use typing"), (False, True, "warn", "Use pasting"), (False, False, "fail", "blocked")])
def test_quick_check_says_which_way_of_writing_works(harness, typing_works, pasting_works, state, advice):
    box = {}

    def type_text(text, target):
        if typing_works:
            box["dialog"].scratch.setText(text)

    def paste(text, target):
        if not pasting_works:
            raise NativeError("Windows rejected the keystroke")
        box["dialog"].scratch.setText(text)
        return lambda: None

    dialog, _ = build_check(harness, type_text=type_text, paste=paste)
    box["dialog"] = dialog
    try:
        dialog.test_writing()
        spin(harness, lambda: dialog.results["writing"][0] != "run")
        assert dialog.results["writing"][0] == state and advice in dialog.results["writing"][1]
    finally:
        dialog.deleteLater()


def test_quick_check_survives_a_window_that_cannot_be_targeted(harness):
    def capture():
        raise NativeError("Select a text field before starting dictation.")

    dialog, _ = build_check(harness, capture=capture)
    try:
        dialog.test_writing()
        spin(harness, lambda: dialog.results["writing"][0] != "run")
        assert dialog.results["writing"][0] == "fail"
    finally:
        dialog.deleteLater()


def test_overlay_sits_beside_the_text_cursor_only_when_windows_reports_one(harness):
    controller = harness.build()
    screen = harness.qt.primaryScreen()
    area, ratio = screen.geometry(), screen.devicePixelRatio()
    caret = Mock(return_value=None)
    harness.monkeypatch.setattr(app_module, "caret_position", caret)
    assert controller._caret_anchor() is None and not caret.called  # overlay is at the bottom: not asked
    controller.indicator.position = "caret"
    assert controller._caret_anchor() is None  # asked, but this application reports no caret
    caret.return_value = (area.left() + int(200 * ratio), area.top() + int(100 * ratio), area.top() + int(120 * ratio))
    anchor = controller._caret_anchor()
    assert (anchor.x(), anchor.y()) == (area.left() + 200, area.top() + 120)
    caret.return_value = (10_000_000, 0, 20)  # outside every screen
    assert controller._caret_anchor() is None
    caret.return_value = (area.left() + int(200 * ratio), area.top() + int(100 * ratio), area.top() + int(120 * ratio))
    press(controller)
    pill = controller.indicator
    assert pill.isVisible() and pill.x() >= area.left() + 200 and pill.y() > area.top() + 120


def test_plate_and_key_on_screen_follow_a_dictation(harness):
    controller = harness.build()
    plate, keycap = controller.window.plate, controller.window.keycap
    assert plate.state == "idle" and not keycap.pressed
    press(controller)
    assert plate.state == "listening" and keycap.pressed
    harness.recorders[-1].level = 0.1
    controller.tick()
    assert plate._level == pytest.approx(controller.indicator.meter.scale(0.1)) and plate._level > 0.5
    release(controller, 1.0)
    assert plate.state == "working" and not keycap.pressed
    controller.handle_event(result(controller.session.request_id, "Hello world."))
    assert plate.state == "done"
    controller.indicator.hide()  # the tick has had its moment
    assert plate.state == "idle"


def test_plate_shows_hands_free_and_a_failed_insertion(harness):
    controller = harness.build()
    plate = controller.window.plate
    lock_hands_free(controller)
    assert plate.state == "handsfree" and controller.indicator.state == "handsfree"
    controller.cancel()
    assert plate.state == "idle"
    harness.insertion.side_effect = NativeError("focus changed")
    finish_dictation(harness, controller, "Lost words.")
    assert plate.state == "problem" and controller.indicator.state == "problem"


def test_plate_keeps_showing_the_dictation_when_the_model_finishes_loading(harness):
    controller = harness.build(ready=False)
    plate = controller.window.plate
    assert plate.state == "loading"
    press(controller)
    assert plate.state == "listening"
    controller.set_status("Still loading in the background.")  # any status line while the pill is up
    assert plate.state == "listening"
    controller.handle_event({"kind": "ready"})
    assert plate.state == "listening" and controller.session.state == State.RECORDING
    release(controller, 1.0)
    assert plate.state == "working"


def test_plate_waits_with_the_pill_for_a_model_that_is_still_loading(harness):
    controller = harness.build(ready=False)
    plate = controller.window.plate
    press(controller)
    release(controller, 1.0)  # recorded before the model was ready: the text comes once it is
    assert controller.session.state == State.PROCESSING and plate.state == "working"
    controller.handle_event({"kind": "ready"})
    assert plate.state == "working"
    controller.handle_event(result(controller.session.request_id, "Early words."))
    assert plate.state == "done"


def test_plate_goes_back_to_loading_when_a_message_ends_before_the_model_is_ready(harness):
    controller = harness.build(ready=False)
    plate = controller.window.plate
    controller.indicator.display("Not inserted", controller._screen(), state="problem", hide_after_ms=4500)
    assert plate.state == "problem"
    controller.set_status("Loading the speech model…")  # the status line does not overrule the pill
    assert plate.state == "problem"
    controller.indicator.hide()
    assert controller.session.state == State.LOADING and plate.state == "loading"
    controller.handle_event({"kind": "ready"})
    assert plate.state == "idle"


def test_plate_shows_a_model_that_failed_to_load(harness):
    controller = harness.build(ready=False)
    controller.handle_event({"kind": "error", "request_id": None, "message": "Speech engine failed to start."})
    assert controller.session.state == State.ERROR
    assert controller.window.plate.state == "problem"


def first_start_with_gpu_models(harness):
    present = {"cohere_nano", "turbo_gpu", "turbo"}
    harness.monkeypatch.setattr(app_module.models, "installed", lambda root, model_id: model_id in present)
    harness.monkeypatch.setattr(app_module.models, "_GPUS", {
        "gguf": [("Intel(R) Arc(TM) 140V GPU (16GB)", 19_293_264_568)], "openvino": [("Intel(R) Arc(TM) 140V GPU", 0)]})


LOAD_FAILED = {"kind": "error", "request_id": None, "message": "Vulkan driver fault"}


def saved_model(tmp_path):
    path = tmp_path / "data" / "settings.json"
    return app_module.load_settings(path).recognizer if path.exists() else None


def test_first_start_falls_back_when_the_chosen_gpu_model_cannot_load(harness):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    assert controller.engine.recognizer == "cohere_nano"
    starts = harness.engine.start_calls
    controller.handle_event({"kind": "error", "request_id": None, "message": "Vulkan driver fault"})
    assert controller.engine.recognizer == controller.settings.recognizer == "turbo_gpu"
    assert harness.engine.start_calls == starts + 1 and controller.session.state == State.LOADING
    assert "could not start on this computer" in controller.window.status.text()
    controller.handle_event({"kind": "error", "request_id": None, "message": "OpenVINO failed"})
    assert controller.engine.recognizer == "turbo"
    # A model without a GPU is the end of the line: its failure is shown as usual.
    controller.handle_event({"kind": "error", "request_id": None, "message": "Whisper failed"})
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "turbo"


def only_gpu_model_installed(harness):
    present = {"cohere_nano", "turbo"}
    harness.monkeypatch.setattr(app_module.models, "installed", lambda root, model_id: model_id in present)
    harness.monkeypatch.setattr(app_module.models, "_GPUS", {"gguf": [("GPU", 0)], "openvino": []})


def test_fallback_never_replaces_a_model_that_has_run(harness):
    only_gpu_model_installed(harness)
    controller = harness.build()  # it loaded once: a later failure is a real problem, not a wrong pick
    controller.handle_event({"kind": "error", "request_id": None, "message": "Device lost"})
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "cohere_nano"
    controller.retry()  # the reload after Retry is not a first start either
    assert controller.session.state == State.LOADING
    controller.handle_event({"kind": "error", "request_id": None, "message": "Device lost"})
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "cohere_nano"


def test_fallback_never_replaces_a_saved_choice(harness, tmp_path):
    only_gpu_model_installed(harness)
    app_module.save_settings(tmp_path / "data" / "settings.json", Settings(recognizer="cohere_nano"))
    controller = harness.build(ready=False)
    controller.handle_event({"kind": "error", "request_id": None, "message": "Device lost"})
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "cohere_nano"


def test_fallback_never_replaces_a_model_picked_while_loading(harness):
    only_gpu_model_installed(harness)
    controller = harness.build(ready=False)
    controller._apply_settings(replace(controller.settings, recognizer="cohere"))
    controller.handle_event({"kind": "error", "request_id": None, "message": "Device lost"})
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "cohere"


def test_fallback_model_is_kept_once_it_runs(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    controller.handle_event(LOAD_FAILED)
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    # Saved at once, still as the app's own pick and with the first-run guide still to come.
    assert saved.recognizer == "turbo_gpu" and saved.automatic_model and not saved.onboarded
    controller.handle_event({"kind": "ready"})
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    assert saved.recognizer == "turbo_gpu" and not saved.automatic_model
    assert harness.build(ready=False).engine.recognizer == "turbo_gpu"  # the next start skips the failed one


def test_quitting_while_the_fallback_model_loads_does_not_bring_the_failed_one_back(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    controller.handle_event(LOAD_FAILED)
    controller.shutdown()  # before the new model was ready
    again = harness.build(ready=False)
    assert again.engine.recognizer == "turbo_gpu" and again.settings.automatic_model
    again.handle_event({"kind": "error", "request_id": None, "message": "OpenVINO failed"})
    assert again.engine.recognizer == "turbo"  # still the app's pick, so it can move on once more


def test_fallback_replaces_a_failed_pick_the_first_run_guide_saved(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    controller._languages_chosen(["en", "de"])  # saves settings while the GPU model still loads
    assert saved_model(tmp_path) == "cohere_nano"
    controller.handle_event(LOAD_FAILED)
    assert saved_model(tmp_path) == "turbo_gpu" and controller.settings.spoken_languages == ["en", "de"]


def test_settings_saved_unchanged_during_a_fallback_keep_the_new_model(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)

    def settings_dialog(settings, window, root, **options):
        def execute():
            controller.handle_event(LOAD_FAILED)  # the model fails while the dialog is open
            return 1

        return SimpleNamespace(exec=execute, result_settings=replace(settings, trailing_space=False))

    harness.monkeypatch.setattr(app_module, "SettingsDialog", settings_dialog)
    starts = harness.engine.start_calls
    controller.edit_settings()
    assert controller.engine.recognizer == controller.settings.recognizer == saved_model(tmp_path) == "turbo_gpu"
    assert harness.engine.start_calls == starts + 1 and not controller.settings.trailing_space
    controller.handle_event({"kind": "error", "request_id": None, "message": "OpenVINO failed"})
    assert controller.engine.recognizer == "turbo"  # still the automatic pick, so it can still move on


def test_dictation_made_while_the_failed_model_loaded_is_written_by_the_new_one(harness):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    press(controller)
    release(controller, 1.0)
    controller.handle_event(LOAD_FAILED)
    assert controller.session.state == State.PROCESSING and harness.engine.submissions == []
    controller.handle_event({"kind": "ready"})
    assert len(harness.engine.submissions) == 1
    request_id = harness.engine.submissions[0][0]
    controller.handle_event(result(request_id, "Early words."))
    harness.insertion.assert_called_once_with("Early words. ", harness.target)
    assert controller.history.entries[0].model == "turbo_gpu"


def test_an_automatic_pick_saved_before_it_ran_can_still_fall_back(harness, tmp_path):
    first_start_with_gpu_models(harness)
    first = harness.build(ready=False)
    first.finish_onboarding()  # saves settings while the GPU model still loads
    assert saved_model(tmp_path) == "cohere_nano"
    first.shutdown()  # quit before the load finished
    controller = harness.build(ready=False)
    assert controller.engine.recognizer == "cohere_nano"
    controller.handle_event(LOAD_FAILED)
    assert controller.engine.recognizer == "turbo_gpu" and controller.session.state == State.LOADING
    controller.handle_event({"kind": "ready"})
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    assert saved.recognizer == "turbo_gpu" and not saved.automatic_model and saved.onboarded


def test_saving_the_fallback_model_keeps_a_one_launch_shortcut_out_of_settings(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False, hotkey_override="Ctrl+Alt+Shift+F24")
    controller.handle_event(LOAD_FAILED)
    controller.handle_event({"kind": "ready"})
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    assert saved.recognizer == "turbo_gpu" and saved.hotkey == Settings().hotkey


def test_picking_the_model_now_running_in_settings_makes_it_the_users_choice(harness):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)

    def settings_dialog(settings, window, root, **options):
        def execute():
            controller.handle_event(LOAD_FAILED)  # Intel-GPU Whisper now loads instead
            return 1

        return SimpleNamespace(exec=execute, result_settings=replace(settings, recognizer="turbo_gpu"))

    harness.monkeypatch.setattr(app_module, "SettingsDialog", settings_dialog)
    controller.edit_settings()
    assert controller.engine.recognizer == "turbo_gpu" and not controller.settings.automatic_model
    controller.handle_event({"kind": "error", "request_id": None, "message": "OpenVINO failed"})
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "turbo_gpu"


def test_choosing_the_loading_model_in_compare_models_makes_it_the_users_choice(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False, hotkey_override="Ctrl+Alt+Shift+F24")
    dialog = SimpleNamespace(exec=lambda: 1, chosen_model="cohere_nano")
    harness.monkeypatch.setattr(app_module, "VoiceCheckDialog", lambda *args, **kwargs: dialog)
    starts = harness.engine.start_calls
    controller.voice_check()
    assert harness.engine.start_calls == starts  # already loading: no reload
    assert not controller.settings.automatic_model and saved_model(tmp_path) == "cohere_nano"
    assert app_module.load_settings(controller.settings_path).hotkey == Settings().hotkey  # not this launch's
    controller.handle_event(LOAD_FAILED)
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "cohere_nano"


def test_hands_free_speech_made_while_the_failed_model_loaded_is_labelled_with_the_new_one(harness):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    lock_hands_free(controller)
    pause_after_speech(harness.recorders[-1])
    controller.tick()
    assert len(controller._segments) == 1 and harness.engine.submissions == []
    controller.handle_event(LOAD_FAILED)
    controller.handle_event({"kind": "ready"})
    assert len(harness.engine.submissions) == 1
    controller.handle_event(segment_result(harness, text="First sentence."))
    harness.insertion.assert_called_once_with("First sentence. ", harness.target)
    assert controller.history.entries[0].model == "turbo_gpu"


def test_an_automatic_pick_that_runs_becomes_the_saved_model(harness, tmp_path):
    first_start_with_gpu_models(harness)
    first = harness.build(ready=False)
    first.finish_onboarding()  # saves settings while the GPU model still loads
    first.handle_event({"kind": "ready"})
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    assert saved.recognizer == "cohere_nano" and not saved.automatic_model
    first.shutdown()
    controller = harness.build(ready=False)  # a later start: the model has run here before
    controller.handle_event(LOAD_FAILED)
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "cohere_nano"


def test_a_gpu_model_the_app_picked_is_kept_once_it_has_run(harness, tmp_path):
    first_start_with_gpu_models(harness)
    first = harness.build()  # no settings were saved by hand, and the model ran
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    assert saved.recognizer == "cohere_nano" and not saved.automatic_model
    first.shutdown()
    controller = harness.build(ready=False)
    controller.handle_event(LOAD_FAILED)  # for example a game holds the graphics memory today
    assert controller.session.state == State.ERROR and saved_model(tmp_path) == "cohere_nano"


def test_a_cpu_model_the_app_picked_leaves_no_settings_file(harness):
    controller = harness.build()  # nothing installed here: Whisper Turbo on the CPU, which never falls back
    assert controller.settings.recognizer == "turbo" and not controller.settings_path.exists()


def test_saved_settings_from_an_earlier_version_stay_as_they_are(harness, tmp_path):
    path = tmp_path / "data" / "settings.json"
    path.parent.mkdir()
    path.write_text('{"recognizer": "cohere_nano", "onboarded": true}\n', encoding="utf-8")
    first_start_with_gpu_models(harness)
    controller = harness.build()
    assert path.read_text(encoding="utf-8") == '{"recognizer": "cohere_nano", "onboarded": true}\n'

    def settings_dialog(settings, window, root, **options):
        return SimpleNamespace(exec=lambda: 1, result_settings=replace(settings, trailing_space=False))

    harness.monkeypatch.setattr(app_module, "SettingsDialog", settings_dialog)
    controller.edit_settings()  # an ordinary save never makes the model replaceable
    assert not controller.settings.automatic_model
    assert not app_module.load_settings(path).automatic_model


def test_a_fallback_whose_engine_cannot_start_shows_the_error_without_moving_on(harness, tmp_path):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    controller.finish_onboarding()
    harness.engine.start_error = RuntimeError("spawn failed")
    controller.handle_event(LOAD_FAILED)
    assert controller.session.state == State.ERROR and controller.engine.recognizer == "turbo_gpu"
    assert saved_model(tmp_path) == "turbo_gpu" and "spawn failed" in controller.window.status.text()
    harness.engine.start_error = None
    controller.retry()
    controller.handle_event({"kind": "ready"})
    saved = app_module.load_settings(tmp_path / "data" / "settings.json")
    assert saved.recognizer == "turbo_gpu" and not saved.automatic_model


@pytest.mark.parametrize("event", ["ready", "failure"])
def test_an_unreadable_settings_file_does_not_stop_the_model(harness, tmp_path, event):
    first_start_with_gpu_models(harness)
    controller = harness.build(ready=False)
    controller.finish_onboarding()
    path = tmp_path / "data" / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    controller.handle_event({"kind": "ready"} if event == "ready" else LOAD_FAILED)
    assert controller.session.state == (State.READY if event == "ready" else State.LOADING)
    assert path.read_text(encoding="utf-8") == "{not json"
