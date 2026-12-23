"""Optional paste delivery: put text on the clipboard, press Ctrl+V, then restore.

Used only when "Insert by pasting" is chosen; typing (win32.insert_text) remains
the default and never touches the clipboard. Pasting is faster for long text and
works in some applications that ignore simulated typing.

Safety rules:
- The same focus checks as typing run before the clipboard changes and again
  right before Ctrl+V, and held shortcut modifiers are waited out first so the
  keystroke cannot become Ctrl+Alt+Shift+V.
- The transcript is marked so Windows keeps it out of clipboard history (Win+V)
  and cloud clipboard sync.
- Every memory-based clipboard format is snapshotted and restored afterwards, but
  only if nothing else wrote to the clipboard in between (sequence number check),
  so a copy you make meanwhile is never overwritten. GDI handle formats cannot be
  copied; Windows regenerates bitmaps from the restored DIB formats.
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Callable

from . import win32
from .win32 import INPUT, INPUT_KEYBOARD, KEYBDINPUT, KEYEVENTF_KEYUP, NativeError

CF_UNICODETEXT = 13
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_INSERT = 0x2D
VK_V = 0x56
KEYEVENTF_EXTENDEDKEY = 0x0001
# The keystroke that pastes. Ctrl+V suits nearly every application; some terminals want
# Ctrl+Shift+V or Shift+Insert (Insert is an extended key, or it would be numeric-pad 0).
PASTE_KEYS = {
    "paste": ((VK_CONTROL, 0), (VK_V, 0), (VK_V, KEYEVENTF_KEYUP), (VK_CONTROL, KEYEVENTF_KEYUP)),
    "paste_ctrl_shift_v": ((VK_CONTROL, 0), (VK_SHIFT, 0), (VK_V, 0), (VK_V, KEYEVENTF_KEYUP),
                           (VK_SHIFT, KEYEVENTF_KEYUP), (VK_CONTROL, KEYEVENTF_KEYUP)),
    "paste_shift_insert": ((VK_SHIFT, 0), (VK_INSERT, KEYEVENTF_EXTENDEDKEY),
                           (VK_INSERT, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP), (VK_SHIFT, KEYEVENTF_KEYUP)),
}
# Handle-based formats (bitmaps, palettes, metafiles, owner display, private GDI).
_HANDLE_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E, *range(0x300, 0x400)}
# Microsoft "Cloud Clipboard and Clipboard History Formats".
EXCLUSION_FORMATS = (("ExcludeClipboardContentFromMonitorProcessing", b"\x00"),
                     ("CanIncludeInClipboardHistory", (0).to_bytes(4, "little")),
                     ("CanUploadToCloudClipboard", (0).to_bytes(4, "little")))
RESTORE_DELAY_MS = 600


class _ClipboardAPI:
    """Typed user32/kernel32 clipboard bindings with a fakeable surface."""

    GMEM_MOVEABLE = 0x0002
    HWND_MESSAGE = -3

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise NativeError("Clipboard paste requires Windows.")
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        vp, uint, sz, boolean = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_int32
        for library, name, argtypes, restype in (
            (user32, "OpenClipboard", [vp], boolean), (user32, "CloseClipboard", [], boolean),
            (user32, "EmptyClipboard", [], boolean), (user32, "EnumClipboardFormats", [uint], uint),
            (user32, "GetClipboardData", [uint], vp), (user32, "SetClipboardData", [uint, vp], vp),
            (user32, "GetClipboardSequenceNumber", [], uint),
            (user32, "RegisterClipboardFormatW", [ctypes.c_wchar_p], uint),
            (user32, "CreateWindowExW", [uint, ctypes.c_wchar_p, ctypes.c_wchar_p, uint, ctypes.c_int,
                                         ctypes.c_int, ctypes.c_int, ctypes.c_int, vp, vp, vp, vp], vp),
            (user32, "DestroyWindow", [vp], boolean),
            (kernel32, "GlobalAlloc", [uint, sz], vp), (kernel32, "GlobalFree", [vp], vp),
            (kernel32, "GlobalLock", [vp], vp), (kernel32, "GlobalUnlock", [vp], boolean),
            (kernel32, "GlobalSize", [vp], sz),
        ):
            function = getattr(library, name)
            function.argtypes, function.restype = argtypes, restype
        self.user32, self.kernel32 = user32, kernel32

    def create_owner(self) -> int:
        # With a NULL owner, EmptyClipboard leaves no owner and SetClipboardData fails.
        hwnd = self.user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, self.HWND_MESSAGE, None, None, None)
        if not hwnd:
            raise NativeError("Could not create the clipboard owner window.")
        return int(hwnd)

    def destroy_owner(self, hwnd: int) -> None:
        self.user32.DestroyWindow(hwnd)

    def open(self, hwnd: int) -> None:
        for _ in range(25):  # another application may hold the clipboard briefly
            if self.user32.OpenClipboard(hwnd):
                return
            time.sleep(0.02)
        if ctypes.get_last_error() == 5:  # ERROR_ACCESS_DENIED: a restricted session or policy
            raise NativeError("Windows denied clipboard access to this app; use typing instead.")
        raise NativeError("The clipboard is busy in another application.")

    def close(self) -> None:
        self.user32.CloseClipboard()

    def empty(self) -> None:
        if not self.user32.EmptyClipboard():
            raise NativeError("Could not take over the clipboard.")

    def formats(self) -> list[int]:
        found, current = [], 0
        while True:
            current = self.user32.EnumClipboardFormats(current)
            if not current:
                return found
            found.append(int(current))

    def read(self, fmt: int) -> bytes | None:
        handle = self.user32.GetClipboardData(fmt)
        if not handle:
            return None
        size = self.kernel32.GlobalSize(handle)
        pointer = self.kernel32.GlobalLock(handle) if size else None
        if not pointer:
            return None
        try:
            return ctypes.string_at(pointer, size)
        finally:
            self.kernel32.GlobalUnlock(handle)

    def write(self, fmt: int, data: bytes) -> None:
        handle = self.kernel32.GlobalAlloc(self.GMEM_MOVEABLE, max(1, len(data)))
        if not handle:
            raise NativeError("Out of memory for the clipboard.")
        pointer = self.kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, data, len(data))
        self.kernel32.GlobalUnlock(handle)
        if not self.user32.SetClipboardData(fmt, handle):
            self.kernel32.GlobalFree(handle)
            raise NativeError("Could not place text on the clipboard.")

    def sequence(self) -> int:
        return int(self.user32.GetClipboardSequenceNumber())

    def register(self, name: str) -> int:
        return int(self.user32.RegisterClipboardFormatW(name))


_clipboard: _ClipboardAPI | None = None


def _get_clipboard() -> _ClipboardAPI:
    global _clipboard
    if _clipboard is None:
        _clipboard = _ClipboardAPI()
    return _clipboard


def _snapshot(api) -> list[tuple[int, bytes]]:
    saved = []
    for fmt in api.formats():
        if fmt in _HANDLE_FORMATS:
            continue
        data = api.read(fmt)
        if data is not None:
            saved.append((fmt, data))
    return saved


def _key_inputs(keys: tuple[tuple[int, int], ...]) -> ctypes.Array[INPUT]:
    inputs = (INPUT * len(keys))()
    for item, (vkey, flags) in zip(inputs, keys, strict=True):
        item.type = INPUT_KEYBOARD
        item.ki = KEYBDINPUT(vkey, 0, flags, 0, 0)
    return inputs


def send_keys(target: win32.FocusTarget, keys: tuple[tuple[int, int], ...]) -> None:
    """Send virtual-key events to an unchanged target (used for Ctrl+V and auto-submit)."""
    win32._wait_for_modifiers(target, 1.5)
    win32.ensure_target(target)
    inputs = _key_inputs(keys)
    api = win32._get_api()
    if api.send_inputs(inputs) != len(inputs):
        raise NativeError(f"Windows rejected the keystroke: {api.input_error()}.")


def paste_text(text: str, target: win32.FocusTarget, api=None, keys=None) -> Callable[[], None]:
    """Paste text into the original field; returns a restore() to call after a short delay.

    `keys` is the paste keystroke (one of PASTE_KEYS); Ctrl+V when omitted.
    """
    list(win32._unicode_chunks(text))  # same single-line validation as typing
    api = api or _get_clipboard()
    win32._wait_for_modifiers(target, 1.5)
    win32.ensure_target(target)
    owner = api.create_owner()
    saved: list[tuple[int, bytes]] = []
    replaced = False
    try:
        api.open(owner)
        try:
            saved = _snapshot(api)
            api.empty()
            replaced = True
            api.write(CF_UNICODETEXT, text.encode("utf-16-le") + b"\x00\x00")
            for name, data in EXCLUSION_FORMATS:
                api.write(api.register(name), data)
        finally:
            api.close()
        ours = api.sequence()
        send_keys(target, keys or PASTE_KEYS["paste"])
    except Exception:
        if replaced:  # never leave the transcript in place of the user's clipboard
            try:
                api.open(owner)
                try:
                    api.empty()
                    for fmt, data in saved:
                        api.write(fmt, data)
                finally:
                    api.close()
            except NativeError:
                pass
        api.destroy_owner(owner)
        raise

    def restore() -> bool:
        """Put the previous clipboard back unless something else has replaced ours."""
        try:
            if api.sequence() != ours:
                return False
            api.open(owner)
            try:
                api.empty()
                for fmt, data in saved:
                    try:
                        api.write(fmt, data)
                    except NativeError:
                        continue
            finally:
                api.close()
            return True
        finally:
            api.destroy_owner(owner)

    return restore
