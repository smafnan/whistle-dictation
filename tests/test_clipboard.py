"""Paste delivery: clipboard snapshot, history exclusion, focus checks and restore."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from test_win32 import FakeAPI

from whistle_dictation import clipboard, win32


class FakeClipboard:
    def __init__(self):
        self.data = {13: "previous".encode("utf-16-le") + b"\0\0", 2: b"bitmap-handle", 0xC123: b"rich"}
        self.seq = 10
        self.owners = []
        self.destroyed = []
        self.registered = {}
        self.events = []

    def create_owner(self):
        self.owners.append(77)
        return 77

    def destroy_owner(self, hwnd):
        self.destroyed.append(hwnd)

    def open(self, hwnd):
        self.events.append("open")

    def close(self):
        self.events.append("close")

    def empty(self):
        self.data = {}
        self.seq += 1

    def formats(self):
        return list(self.data)

    def read(self, fmt):
        return self.data.get(fmt)

    def write(self, fmt, data):
        self.data[fmt] = data
        self.seq += 1

    def sequence(self):
        return self.seq

    def register(self, name):
        return self.registered.setdefault(name, 0xD000 + len(self.registered))


class PasteTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeAPI()
        patcher = patch.object(win32, "_api", self.api)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.board = FakeClipboard()
        self.target = win32.FocusTarget(100, 101, 42)

    def keys(self):
        return [[(vk, flags) for _, vk, _, flags in batch] for batch in self.api.sent]

    def test_paste_marks_text_private_sends_ctrl_v_and_restores_previous_formats(self):
        restore = clipboard.paste_text("Hello there", self.target, api=self.board)
        self.assertEqual(self.board.data[13], "Hello there".encode("utf-16-le") + b"\0\0")
        excluded = {self.board.registered[name]: data for name, data in clipboard.EXCLUSION_FORMATS}
        for fmt, data in excluded.items():
            self.assertEqual(self.board.data[fmt], data)
        self.assertEqual(self.keys(), [[(0x11, 0), (0x56, 0), (0x56, 2), (0x11, 2)]])
        self.assertTrue(restore())
        self.assertEqual(self.board.data, {13: "previous".encode("utf-16-le") + b"\0\0", 0xC123: b"rich"})
        self.assertEqual(self.board.destroyed, [77])

    def test_a_newer_copy_is_never_overwritten(self):
        restore = clipboard.paste_text("Hello", self.target, api=self.board)
        self.board.write(13, b"user copied this")
        self.assertFalse(restore())
        self.assertEqual(self.board.data[13], b"user copied this")
        self.assertEqual(self.board.destroyed, [77])

    def test_focus_change_before_paste_leaves_clipboard_untouched(self):
        self.api.foreground_hwnd = 200
        with self.assertRaisesRegex(win32.NativeError, "active window changed"):
            clipboard.paste_text("Hello", self.target, api=self.board)
        self.assertEqual(self.board.data[13], "previous".encode("utf-16-le") + b"\0\0")
        self.assertEqual(self.board.owners, [])

    def test_failed_keystroke_puts_the_previous_clipboard_back_immediately(self):
        self.api.partial_count = 0
        with self.assertRaisesRegex(win32.NativeError, "rejected the keystroke"):
            clipboard.paste_text("Hello", self.target, api=self.board)
        self.assertEqual(self.board.data[13], "previous".encode("utf-16-le") + b"\0\0")
        self.assertEqual(self.board.destroyed, [77])

    def test_multiline_text_is_rejected_before_the_clipboard_changes(self):
        with self.assertRaisesRegex(win32.NativeError, "single line"):
            clipboard.paste_text("two\nlines", self.target, api=self.board)
        self.assertEqual(self.board.owners, [])

    def test_held_shortcut_modifiers_are_waited_out_before_ctrl_v(self):
        self.api.pressed = True
        with patch.object(win32.time, "sleep", side_effect=lambda _: setattr(self.api, "pressed", False)):
            clipboard.paste_text("Hello", self.target, api=self.board)
        self.assertEqual(len(self.api.sent), 1)

    def test_send_keys_checks_focus_and_reports_rejection(self):
        clipboard.send_keys(self.target, ((0x0D, 0), (0x0D, 2)))
        self.assertEqual(self.keys(), [[(0x0D, 0), (0x0D, 2)]])
        self.api.focused_hwnd = 102
        with self.assertRaisesRegex(win32.NativeError, "focused text field changed"):
            clipboard.send_keys(self.target, ((0x0D, 0), (0x0D, 2)))
