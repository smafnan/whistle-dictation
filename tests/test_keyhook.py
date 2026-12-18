"""Single-key shortcut logic and hook lifecycle (fake native API; no real hook is installed)."""
from __future__ import annotations

import queue
import threading
import time

import pytest

from whistle_dictation import keyhook
from whistle_dictation.keyhook import KeyHook, key_from_vkey, parse_key
from whistle_dictation.win32 import NativeError

RCTRL, F8, CAPS, KEY_C = 0xA3, 0x77, 0x14, 0x43


def collector(spec, **options):
    events = []
    hook = KeyHook(spec, lambda: events.append("press"), on_release=lambda held: events.append(("release", held)),
                   on_abort=lambda: events.append("abort"), **options)
    return hook, events


def drain(hook):
    items = []
    while not hook._events.empty():
        items.append(hook._events.get())
    return items


@pytest.mark.parametrize("spec,vkey,modifier", [("RightCtrl", 0xA3, True), ("right ctrl", 0xA3, True),
                                                ("CapsLock", 0x14, False), ("F8", 0x77, False),
                                                ("Copilot", 0x86, False), ("F23", 0x86, False),
                                                ("Menu", 0x5D, False), ("AltGr", 0xA5, True)])
def test_key_names_map_to_virtual_keys(spec, vkey, modifier):
    key = parse_key(spec)
    assert (key.vkey, key.modifier) == (vkey, modifier)
    assert key_from_vkey(vkey).canonical == key.canonical


def test_letters_and_unknown_keys_are_rejected():
    for spec in ("A", "Space", "LeftCtrl", "F0", "F25"):
        with pytest.raises(NativeError):
            parse_key(spec)
    assert key_from_vkey(0x41) is None


def test_swallowed_key_reports_press_and_release_once_despite_auto_repeat():
    hook, _ = collector("F8")
    assert hook.handle(F8, False, False, now=10.0) is True
    assert hook.handle(F8, False, False, now=10.1) is True  # auto-repeat
    assert hook.handle(F8, True, False, now=10.6) is True
    assert drain(hook) == [("press", 0.0), ("release", pytest.approx(0.6))]


def test_other_keys_pass_untouched_while_a_swallowed_trigger_is_held():
    hook, _ = collector("CapsLock")
    hook.handle(CAPS, False, False, now=1.0)
    assert hook.handle(KEY_C, False, False, now=1.1) is False
    hook.handle(CAPS, True, False, now=1.5)
    assert [kind for kind, _ in drain(hook)] == ["press", "release"]


def test_modifier_trigger_is_passed_through_and_a_chord_aborts_once():
    hook, _ = collector("RightCtrl")
    assert hook.handle(RCTRL, False, False, now=1.0) is False  # apps still see Right Ctrl
    assert hook.handle(KEY_C, False, False, now=1.2) is False
    assert hook.handle(KEY_C, True, False, now=1.3) is False
    assert hook.handle(0x56, False, False, now=1.4) is False   # a second chord key adds nothing
    assert hook.handle(RCTRL, True, False, now=1.5) is False
    assert drain(hook) == [("press", 0.0), ("abort", 0.0)]


def test_injected_keys_never_trigger_unless_a_diagnostic_asks():
    hook, _ = collector("RightCtrl")
    assert hook.handle(RCTRL, False, True) is False
    assert drain(hook) == []
    probe, _ = collector("RightCtrl", accept_injected=True)
    probe.handle(RCTRL, False, True)
    assert drain(probe) == [("press", 0.0)]


def test_release_without_a_press_is_ignored():
    hook, _ = collector("F8")
    assert hook.handle(F8, True, False) is True
    assert drain(hook) == []


class FakeHookAPI:
    def __init__(self):
        self.messages: queue.Queue = queue.Queue()
        self.installed, self.removed, self.timers, self.stopped_timers = [], [], [], []
        self.install_error = None

    def install(self, callback):
        if self.install_error:
            raise self.install_error
        self.installed.append(callback)
        return 100 + len(self.installed)

    def remove(self, handle):
        self.removed.append(handle)

    def call_next(self, code, wparam, lparam):
        return 0

    def thread_id(self):
        return 7

    def start_timer(self, milliseconds):
        self.timers.append(milliseconds)
        return 55

    def stop_timer(self, timer):
        self.stopped_timers.append(timer)

    def next_message(self):
        return self.messages.get(timeout=3)

    def post_quit(self, thread_id):
        self.messages.put(keyhook.WM_QUIT)


def wait_until(predicate, seconds=2.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_hook_thread_installs_dispatches_and_cleans_up():
    api = FakeHookAPI()
    hook, events = collector("F8", api=api)
    hook.start()
    assert len(api.installed) == 1 and api.timers == [keyhook.REINSTALL_MS]
    hook.handle(F8, False, False, now=5.0)
    hook.handle(F8, True, False, now=5.4)
    assert wait_until(lambda: len(events) == 2)
    assert events[0] == "press" and events[1] == ("release", pytest.approx(0.4))
    hook.stop()
    assert api.removed == [101] and api.stopped_timers == [55]
    assert not hook._hook_thread.is_alive() and not hook._dispatch_thread.is_alive()


def test_hook_is_reinstalled_on_the_timer_but_not_while_the_key_is_held():
    api = FakeHookAPI()
    hook, _ = collector("F8", api=api)
    hook.start()
    try:
        api.messages.put(keyhook.WM_TIMER)
        assert wait_until(lambda: len(api.installed) == 2)
        assert api.removed == [101]
        hook.handle(F8, False, False)
        api.messages.put(keyhook.WM_TIMER)
        time.sleep(0.1)
        assert len(api.installed) == 2  # mid-press: leave the hook alone
    finally:
        hook.stop()


def test_install_failure_is_raised_from_start():
    api = FakeHookAPI()
    api.install_error = NativeError("Windows refused the keyboard hook (error 5).")
    hook, _ = collector("F8", api=api)
    with pytest.raises(NativeError, match="refused"):
        hook.start()
    assert not hook._hook_thread.is_alive()


def test_callback_errors_do_not_stop_the_dispatcher():
    api = FakeHookAPI()
    seen = []

    def explode():
        seen.append("press")
        raise RuntimeError("boom")

    hook = KeyHook("F8", explode, on_release=lambda held: seen.append("release"), api=api)
    hook.start()
    try:
        hook.handle(F8, False, False)
        hook.handle(F8, True, False)
        assert wait_until(lambda: seen == ["press", "release"])
    finally:
        hook.stop()
    assert threading.active_count() < 20


def test_capture_returns_none_on_timeout_and_removes_its_hook():
    api = FakeHookAPI()
    assert keyhook.capture_key(timeout=0.1, api=api) is None
    assert len(api.installed) == 1 and api.removed == [101]
