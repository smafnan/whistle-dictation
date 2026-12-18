"""One-key global shortcut through a low-level keyboard hook (WH_KEYBOARD_LL).

RegisterHotKey cannot bind a single key such as Right Ctrl or Caps Lock, and it
never reports the release. This listener can, with these rules:

- The hook callback only classifies the event and queues it; a dispatcher thread
  calls the application. Windows silently removes a hook whose callback exceeds
  LowLevelHooksTimeout (at most one second), so the callback must stay tiny, and
  the hook is re-installed every few minutes in case it was removed anyway.
- Injected events (our own typing, Ctrl+V and Enter) are ignored, so inserting
  text can never trigger a dictation.
- A modifier used as the trigger (for example Right Ctrl) is not swallowed, so
  Right Ctrl+C keeps working: when another key goes down during the hold, the
  press is reported as aborted instead of released.
- Any other trigger key (Caps Lock, F-keys, Pause, Menu, the Copilot key) is
  swallowed in both directions, so Caps Lock does not toggle and apps never see it.

The class mirrors GlobalHotkey (spec, on_trigger, on_release, start, stop) so the
controller can use either.
"""
from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .win32 import NativeError

WH_KEYBOARD_LL = 13
WM_TIMER = 0x0113
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10
LLKHF_UP = 0x80
REINSTALL_MS = 120_000
_LOG = logging.getLogger("whistle_dictation")


@dataclass(frozen=True)
class TriggerKey:
    vkey: int
    canonical: str
    modifier: bool  # passed through to applications; a chord with it aborts the press


# Name -> (virtual key, display name, is modifier). Right Alt is AltGr on German,
# UK and many other layouts, so the settings UI warns before accepting it.
_KEYS = {
    "rightctrl": (0xA3, "RightCtrl", True), "rctrl": (0xA3, "RightCtrl", True),
    "rightshift": (0xA1, "RightShift", True), "rshift": (0xA1, "RightShift", True),
    "rightalt": (0xA5, "RightAlt", True), "ralt": (0xA5, "RightAlt", True), "altgr": (0xA5, "RightAlt", True),
    "capslock": (0x14, "CapsLock", False), "caps": (0x14, "CapsLock", False),
    "pause": (0x13, "Pause", False), "scrolllock": (0x91, "ScrollLock", False),
    "insert": (0x2D, "Insert", False), "menu": (0x5D, "Menu", False), "apps": (0x5D, "Menu", False),
    "copilot": (0x86, "Copilot", False),  # the Copilot key sends Win+Shift+F23
    "home": (0x24, "Home", False), "end": (0x23, "End", False),
    "pageup": (0x21, "PageUp", False), "pagedown": (0x22, "PageDown", False),
}
_BY_VKEY = {vkey: (name, modifier) for vkey, name, modifier in _KEYS.values()}


def is_single_key(spec: str) -> bool:
    """True when a shortcut spec names one key (no '+' chord)."""
    return isinstance(spec, str) and "+" not in spec and bool(spec.strip())


def parse_key(spec: str) -> TriggerKey:
    name = spec.strip().lower().replace(" ", "").replace("_", "")
    if name in _KEYS:
        vkey, canonical, modifier = _KEYS[name]
        return TriggerKey(vkey, canonical, modifier)
    if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        number = int(name[1:])
        if number == 23:
            return TriggerKey(0x86, "Copilot", False)
        return TriggerKey(0x70 + number - 1, f"F{number}", False)
    raise NativeError(f"Unsupported single key: {spec}. Try RightCtrl, CapsLock, Pause, Menu or an F-key.")


def canonical_shortcut(spec: str) -> str:
    """Canonical name of a shortcut: one key ("RightCtrl") or a chord ("Ctrl+Alt+Space")."""
    if is_single_key(spec):
        return parse_key(spec).canonical
    from .win32 import parse_hotkey

    return parse_hotkey(spec).canonical


def key_from_vkey(vkey: int) -> TriggerKey | None:
    """Trigger for a captured virtual key, or None if it cannot be a one-key shortcut."""
    if vkey in _BY_VKEY:
        name, modifier = _BY_VKEY[vkey]
        return TriggerKey(vkey, name, modifier)
    if 0x70 <= vkey <= 0x87:
        return parse_key(f"F{vkey - 0x70 + 1}")
    return None


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", ctypes.c_uint32), ("scanCode", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t) \
    if sys.platform == "win32" else None


class _HookAPI:
    """Typed user32 bindings for the hook thread; replaced by a fake in tests."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise NativeError("Single-key shortcuts require Windows.")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        vp = ctypes.c_void_p
        self.user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, vp, ctypes.c_uint32]
        self.user32.SetWindowsHookExW.restype = vp
        self.user32.UnhookWindowsHookEx.argtypes = [vp]
        self.user32.CallNextHookEx.argtypes = [vp, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
        self.user32.CallNextHookEx.restype = ctypes.c_ssize_t
        self.user32.GetMessageW.argtypes = [ctypes.c_void_p, vp, ctypes.c_uint32, ctypes.c_uint32]
        self.user32.PostThreadMessageW.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
        self.user32.SetTimer.argtypes = [vp, ctypes.c_size_t, ctypes.c_uint32, vp]
        self.user32.SetTimer.restype = ctypes.c_size_t
        self.user32.KillTimer.argtypes = [vp, ctypes.c_size_t]
        self.kernel32.GetCurrentThreadId.restype = ctypes.c_uint32

    def install(self, callback) -> int:
        handle = self.user32.SetWindowsHookExW(WH_KEYBOARD_LL, callback, None, 0)
        if not handle:
            raise NativeError(f"Windows refused the keyboard hook (error {ctypes.get_last_error()}).")
        return handle

    def remove(self, handle: int) -> None:
        self.user32.UnhookWindowsHookEx(handle)

    def call_next(self, code: int, wparam: int, lparam: int) -> int:
        return self.user32.CallNextHookEx(None, code, wparam, lparam)

    def thread_id(self) -> int:
        return int(self.kernel32.GetCurrentThreadId())

    def start_timer(self, milliseconds: int) -> int:
        return int(self.user32.SetTimer(None, 0, milliseconds, None))

    def stop_timer(self, timer: int) -> None:
        self.user32.KillTimer(None, timer)

    def next_message(self) -> int:
        """Block for the next thread message; returns its id, or WM_QUIT when the loop must end."""
        message = (ctypes.c_byte * 48)()
        result = self.user32.GetMessageW(ctypes.byref(message), None, 0, 0)
        if result <= 0:
            return WM_QUIT
        return int(ctypes.c_uint32.from_buffer(message, ctypes.sizeof(ctypes.c_void_p)).value)

    def post_quit(self, thread_id: int) -> None:
        self.user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)


class KeyHook:
    """Listen for one key: on_trigger() at key-down, on_release(seconds) at key-up,
    and on_abort() if a modifier trigger turned out to be part of a chord."""

    def __init__(self, spec: str, on_trigger: Callable[[], None],
                 on_release: Callable[[float], None] | None = None, *,
                 on_abort: Callable[[], None] | None = None, api=None,
                 accept_injected: bool = False, **_ignored) -> None:
        self.key = parse_key(spec)
        self.on_trigger, self.on_release, self.on_abort = on_trigger, on_release, on_abort
        self._api = api
        self._native = api
        # Only diagnostics set this: synthetic test keys are "injected" by definition.
        self._accept_injected = accept_injected
        self._events: queue.Queue = queue.Queue()
        self._down = False
        self._chord = False
        self._pressed_at = 0.0
        self._hook_thread: threading.Thread | None = None
        self._dispatch_thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._error: BaseException | None = None
        self._callback = None  # keeps the ctypes thunk alive while the hook is installed

    @property
    def spec(self) -> str:
        return self.key.canonical

    # Pure logic: called for every keyboard event; returns True to swallow it. --------

    def handle(self, vkey: int, up: bool, injected: bool, now: float | None = None) -> bool:
        if injected and not self._accept_injected:
            return False
        now = time.monotonic() if now is None else now
        swallow = not self.key.modifier
        if vkey == self.key.vkey:
            if not up:
                if not self._down:  # key auto-repeat sends more key-downs: ignore them
                    self._down, self._chord, self._pressed_at = True, False, now
                    self._events.put(("press", 0.0))
            elif self._down:
                self._down = False
                if not self._chord:  # a chord was already reported as aborted
                    self._events.put(("release", now - self._pressed_at))
            return swallow
        if self._down and not up and self.key.modifier and not self._chord:
            # Another key while a modifier trigger is held: the user is typing a chord.
            self._chord = True
            self._events.put(("abort", 0.0))
        return False

    # Threads -----------------------------------------------------------------------------

    def start(self) -> None:
        if self._hook_thread and self._hook_thread.is_alive():
            return
        self._ready.clear()
        self._stop.clear()
        self._error = None
        self._down = False
        self._dispatch_thread = threading.Thread(target=self._dispatch, name="whistle-key-dispatch", daemon=True)
        self._hook_thread = threading.Thread(target=self._run, name="whistle-key-hook", daemon=True)
        self._dispatch_thread.start()
        self._hook_thread.start()
        if not self._ready.wait(3.0):
            self.stop()
            raise NativeError("Timed out installing the keyboard hook.")
        if self._error is not None:
            error = self._error
            self.stop()
            raise error if isinstance(error, NativeError) else NativeError(f"Keyboard hook failed: {error}")

    def _run(self) -> None:
        handle = timer = None
        api = None
        try:
            api = self._native = self._api or _HookAPI()
            self._thread_id = api.thread_id()

            def procedure(code, wparam, lparam):
                if code == 0:
                    info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    if self.handle(info.vkCode, bool(info.flags & LLKHF_UP), bool(info.flags & LLKHF_INJECTED)):
                        return 1
                return api.call_next(code, wparam, lparam)

            self._callback = _HOOKPROC(procedure) if _HOOKPROC else procedure
            handle = api.install(self._callback)
            timer = api.start_timer(REINSTALL_MS)
            self._ready.set()
            while not self._stop.is_set():
                message = api.next_message()
                if message == WM_QUIT:
                    break
                if message == WM_TIMER and not self._down:
                    # Windows removes a hook that once answered too slowly, without telling us.
                    api.remove(handle)
                    handle = api.install(self._callback)
        except Exception as error:
            self._error = error
            _LOG.error("Keyboard hook failed (%s)", type(error).__name__)
        finally:
            if api is not None:
                if timer:
                    api.stop_timer(timer)
                if handle:
                    api.remove(handle)
            self._thread_id = 0
            self._ready.set()

    def _dispatch(self) -> None:
        while not self._stop.is_set():
            try:
                kind, held = self._events.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if kind == "press":
                    self.on_trigger()
                elif kind == "release" and self.on_release is not None:
                    self.on_release(held)
                elif kind == "abort" and self.on_abort is not None:
                    self.on_abort()
            except Exception:
                _LOG.exception("Shortcut callback failed")

    def stop(self) -> None:
        self._stop.set()
        thread_id = self._thread_id
        if thread_id and self._native is not None:
            try:
                self._native.post_quit(thread_id)
            except Exception:
                pass
        for thread in (self._hook_thread, self._dispatch_thread):
            if thread and thread is not threading.current_thread():
                thread.join(timeout=1.0)


def capture_key(timeout: float = 8.0, api=None, accept_injected: bool = False) -> int | None:
    """Wait for the next physical key press and return its virtual-key code.

    The pressed key is swallowed so it does not reach the focused application.
    Returns None on timeout. Runs its own short-lived hook; call it off the UI thread.
    """
    api = api or _HookAPI()
    captured: list[int] = []
    done = threading.Event()
    state = {"thread_id": 0, "error": None}

    def run() -> None:
        handle = None
        try:
            state["thread_id"] = api.thread_id()

            def procedure(code, wparam, lparam):
                if code == 0 and not captured:
                    info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    injected = bool(info.flags & LLKHF_INJECTED)
                    if not info.flags & LLKHF_UP and (accept_injected or not injected):
                        captured.append(int(info.vkCode))
                        done.set()
                        return 1
                return api.call_next(code, wparam, lparam)

            callback = _HOOKPROC(procedure) if _HOOKPROC else procedure
            handle = api.install(callback)
            while api.next_message() != WM_QUIT:
                pass
        except Exception as error:  # reported to the caller as "nothing captured"
            state["error"] = error
            done.set()
        finally:
            if handle:
                api.remove(handle)

    thread = threading.Thread(target=run, name="whistle-key-capture", daemon=True)
    thread.start()
    done.wait(timeout)
    deadline = time.monotonic() + 1.0
    while not state["thread_id"] and state["error"] is None and time.monotonic() < deadline:
        time.sleep(0.01)
    if state["thread_id"]:
        api.post_quit(state["thread_id"])
    thread.join(timeout=1.0)
    return captured[0] if captured else None
