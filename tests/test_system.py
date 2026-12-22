"""Start-with-Windows registry value, Core Audio GUIDs, and the local control socket."""
from __future__ import annotations

import os
import sys
import threading
import time
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from whistle_dictation import control, system  # noqa: E402


class FakeKey:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeRegistry:
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    def OpenKey(self, root, path):
        assert (root, path) == ("HKCU", system.RUN_KEY)
        return FakeKey(self.values)

    def CreateKeyEx(self, root, path, reserved, access):
        assert (root, path, access) == ("HKCU", system.RUN_KEY, 2)
        return FakeKey(self.values)

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_autostart_adds_and_removes_one_current_user_run_value():
    registry, here = FakeRegistry(), Path("C:/App")
    assert not system.autostart_enabled(here, registry)
    system.set_autostart(True, system.autostart_command(here), registry)
    assert system.autostart_enabled(here, registry)
    assert registry.values == {"WhistleDictation": '"C:\\App\\Run.cmd" -Hidden'}
    system.set_autostart(False, "", registry)
    system.set_autostart(False, "", registry)  # already off: no error
    assert registry.values == {} and not system.autostart_enabled(here, registry)


def test_autostart_left_by_a_copy_in_another_folder_is_not_this_copys():
    registry, old, new = FakeRegistry(), Path("C:/Old place"), Path("D:/New place")
    system.set_autostart(True, system.autostart_command(old), registry)
    assert system.autostart_enabled(old, registry) and not system.autostart_enabled(new, registry)
    system.set_autostart(True, system.autostart_command(new), registry)  # ticking it again here replaces it
    assert system.autostart_enabled(new, registry) and not system.autostart_enabled(old, registry)
    assert system.autostart_enabled(Path("d:/new PLACE"), registry)  # Windows paths ignore case


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")


@windows_only
def test_a_shortcut_written_by_the_shell_starts_the_given_program(tmp_path):
    program = tmp_path / "Wörter & Töne" / "WhistleDictation.exe"  # a folder name with spaces and umlauts
    program.parent.mkdir()
    program.write_bytes(b"MZ")
    shortcut = tmp_path / "menu" / "Programs" / system.SHORTCUT_NAME
    system.create_shortcut(shortcut, str(program), folder=str(program.parent), arguments="--hidden",
                           icon=str(program), description="Dictate into any text field with one key")
    assert shortcut.is_file() and shortcut.stat().st_size > 100
    target, arguments = system.read_shortcut(shortcut)
    assert Path(target) == program and arguments == "--hidden"


@windows_only
def test_start_menu_entry_points_at_this_copy_and_can_be_removed(tmp_path, monkeypatch):
    shortcut = tmp_path / "Programs" / system.SHORTCUT_NAME
    assert not system.start_menu_enabled(tmp_path, shortcut)
    system.set_start_menu(True, tmp_path, shortcut)  # run from source: Run.cmd in the project folder
    assert system.start_menu_enabled(tmp_path, shortcut)
    assert system.read_shortcut(shortcut) == (str(tmp_path / "Run.cmd"), "")
    monkeypatch.setattr(system.sys, "frozen", True, raising=False)
    monkeypatch.setattr(system.sys, "executable", str(tmp_path / "WhistleDictation.exe"))
    system.set_start_menu(True, tmp_path, shortcut)  # the portable build: the exe itself, replacing the old entry
    assert system.read_shortcut(shortcut) == (str(tmp_path / "WhistleDictation.exe"), "")
    system.set_start_menu(False, tmp_path, shortcut)
    system.set_start_menu(False, tmp_path, shortcut)  # already gone: no error
    assert not system.start_menu_enabled(tmp_path, shortcut)


@windows_only
def test_a_start_menu_entry_for_another_folder_is_not_this_copys(tmp_path):
    shortcut, old, new = tmp_path / "Programs" / system.SHORTCUT_NAME, tmp_path / "old", tmp_path / "Neu & groß"
    system.set_start_menu(True, old, shortcut)
    assert system.start_menu_enabled(old, shortcut) and not system.start_menu_enabled(new, shortcut)
    system.set_start_menu(True, new, shortcut)  # the app was moved: ticking it again points it here
    assert system.start_menu_enabled(new, shortcut) and not system.start_menu_enabled(old, shortcut)
    shortcut.write_bytes(b"not a shortcut")  # unreadable: simply "no", and ticking writes a good one
    assert not system.start_menu_enabled(new, shortcut)
    system.set_start_menu(True, new, shortcut)
    assert system.start_menu_enabled(new, shortcut)


def test_start_menu_entry_lives_in_the_users_own_programs_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert system.start_menu_shortcut() == (tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"
                                            / "Whistle Dictation.lnk")
    monkeypatch.delenv("APPDATA")
    with pytest.raises(OSError):
        system.start_menu_shortcut()
    assert system.start_menu_enabled(tmp_path) is False  # asked without a Start menu: simply "no"


def test_autostart_command_points_at_exe_or_run_script(tmp_path, monkeypatch):
    assert system.autostart_command(tmp_path) == f'"{tmp_path / "Run.cmd"}" -Hidden'
    monkeypatch.setattr(system.sys, "frozen", True, raising=False)
    monkeypatch.setattr(system.sys, "executable", "C:\\Apps\\WhistleDictation.exe")
    assert system.autostart_command(tmp_path) == '"C:\\Apps\\WhistleDictation.exe" --hidden'


def test_guid_structure_matches_uuid_text():
    guid = system._GUID.parse(system.IID_IAUDIO_ENDPOINT_VOLUME)
    value = uuid.UUID(system.IID_IAUDIO_ENDPOINT_VOLUME)
    assert (guid.data1, guid.data2, guid.data3) == (value.time_low, value.time_mid, value.time_hi_version)
    assert bytes(guid.data4) == value.bytes[8:]


@pytest.fixture(scope="module")
def qt():
    return QApplication.instance() or QApplication(["control-tests"])


def deliver(name, payload_or_verb, received, expected_count):
    """Client on a worker thread (like a second process); server events on this thread."""
    outcome = {}

    def client():
        if payload_or_verb in control.VERBS:
            outcome["sent"] = control.send_command(payload_or_verb, name=name)
        else:
            socket = control.QLocalSocket()
            socket.connectToServer(name)
            outcome["sent"] = socket.waitForConnected(2000)
            socket.write(payload_or_verb)
            socket.waitForBytesWritten(2000)
            socket.disconnectFromServer()

    worker = threading.Thread(target=client)
    worker.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and (worker.is_alive() or len(received) < expected_count):
        QCoreApplication.processEvents()
        time.sleep(0.005)
    worker.join(2)
    return outcome.get("sent")


def test_control_socket_delivers_known_commands_only(qt):
    received = []
    name = f"WhistleDictationTest.{uuid.uuid4().hex}"
    server = control.ControlServer(received.append, name=name)
    try:
        assert server.listening
        assert deliver(name, "toggle", received, 1) is True
        assert received == ["toggle"]
        # An unknown word is delivered but ignored: wait out the short window, nothing arrives.
        assert deliver(name, b"format-disk\n", received, 1) is True
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            QCoreApplication.processEvents()
        assert received == ["toggle"]
    finally:
        server.close()


def test_send_command_reports_when_no_instance_is_running(qt):
    assert control.send_command("show", name=f"WhistleDictationTest.{uuid.uuid4().hex}", timeout_ms=200) is False
    with pytest.raises(ValueError):
        control.send_command("format-disk")
