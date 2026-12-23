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
    assert registry.values == {"Whistle": '"C:\\App\\Run.cmd" -Hidden'}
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
    program = tmp_path / "Wörter & Töne" / "Whistle.exe"  # a folder name with spaces and umlauts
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
    monkeypatch.setattr(system.sys, "executable", str(tmp_path / "Whistle.exe"))
    system.set_start_menu(True, tmp_path, shortcut)  # the portable build: the exe itself, replacing the old entry
    assert system.read_shortcut(shortcut) == (str(tmp_path / "Whistle.exe"), "")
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
                                            / "Whistle.lnk")
    assert system.start_menu_shortcut(system.OLD_SHORTCUT_NAME).name == "Whistle Dictation.lnk"
    monkeypatch.delenv("APPDATA")
    with pytest.raises(OSError):
        system.start_menu_shortcut()
    assert system.start_menu_enabled(tmp_path) is False  # asked without a Start menu: simply "no"


def test_autostart_command_points_at_exe_or_run_script(tmp_path, monkeypatch):
    assert system.autostart_command(tmp_path) == f'"{tmp_path / "Run.cmd"}" -Hidden'
    monkeypatch.setattr(system.sys, "frozen", True, raising=False)
    monkeypatch.setattr(system.sys, "executable", "C:\\Apps\\Whistle.exe")
    assert system.autostart_command(tmp_path) == '"C:\\Apps\\Whistle.exe" --hidden'


# ---- what the app left in Windows while it was called Whistle Dictation -----------------


def test_old_startup_entry_of_this_copy_is_renamed(tmp_path):
    registry = FakeRegistry()
    (tmp_path / "Run.cmd").write_text("rem", encoding="ascii")
    registry.values[system.OLD_RUN_VALUE] = f'"{tmp_path / "Run.cmd"}" -Hidden'
    missing = tmp_path / "no" / "old.lnk"
    done = system.adopt_old_name(tmp_path, registry, shortcut=tmp_path / "new.lnk", old_shortcut=missing)
    assert done == ["start with Windows: renamed"]
    assert registry.values == {system.RUN_VALUE: system.autostart_command(tmp_path)}
    assert system.autostart_enabled(tmp_path, registry)
    assert system.adopt_old_name(tmp_path, registry, shortcut=tmp_path / "new.lnk", old_shortcut=missing) == []


def test_old_startup_entry_of_the_built_app_follows_the_renamed_program(tmp_path, monkeypatch):
    registry = FakeRegistry()
    monkeypatch.setattr(system.sys, "frozen", True, raising=False)
    monkeypatch.setattr(system.sys, "executable", str(tmp_path / "Whistle.exe"))
    registry.values[system.OLD_RUN_VALUE] = f'"{tmp_path / system.OLD_PROGRAM}" --hidden'  # the same folder
    done = system.adopt_old_name(tmp_path, registry, old_shortcut=tmp_path / "none.lnk")
    assert done == ["start with Windows: renamed"]
    assert registry.values == {system.RUN_VALUE: f'"{tmp_path / "Whistle.exe"}" --hidden'}


def test_old_startup_entry_of_another_copy_is_left_alone_while_that_copy_exists(tmp_path):
    registry, other = FakeRegistry(), tmp_path / "other" / system.OLD_PROGRAM
    other.parent.mkdir()
    other.write_bytes(b"MZ")
    command = f'"{other}" --hidden'
    registry.values[system.OLD_RUN_VALUE] = command
    here = tmp_path / "here"
    assert system.adopt_old_name(here, registry, old_shortcut=tmp_path / "none.lnk") == []
    assert registry.values == {system.OLD_RUN_VALUE: command}  # it is that copy's
    other.unlink()  # that copy was deleted: its entry starts nothing and is cleared away
    assert system.adopt_old_name(here, registry, old_shortcut=tmp_path / "none.lnk") == [
        "start with Windows: removed, its program is gone"]
    assert registry.values == {}


@windows_only
def test_old_start_menu_entry_of_this_copy_is_renamed(tmp_path):
    old, new = tmp_path / "Programs" / system.OLD_SHORTCUT_NAME, tmp_path / "Programs" / system.SHORTCUT_NAME
    (tmp_path / "Run.cmd").write_text("rem", encoding="ascii")
    system.create_shortcut(old, str(tmp_path / "Run.cmd"), folder=str(tmp_path))
    done = system.adopt_old_name(tmp_path, FakeRegistry(), shortcut=new, old_shortcut=old)
    assert done == ["Start menu: renamed"]
    assert not old.exists() and system.start_menu_enabled(tmp_path, new)


@windows_only
def test_old_start_menu_entry_of_another_copy_stays_until_that_copy_is_gone(tmp_path):
    old, new = tmp_path / "Programs" / system.OLD_SHORTCUT_NAME, tmp_path / "Programs" / system.SHORTCUT_NAME
    other = tmp_path / "other" / system.OLD_PROGRAM
    other.parent.mkdir()
    other.write_bytes(b"MZ")
    system.create_shortcut(old, str(other), folder=str(other.parent))
    here = tmp_path / "here"
    assert system.adopt_old_name(here, FakeRegistry(), shortcut=new, old_shortcut=old) == []
    assert old.is_file() and not new.exists()
    other.unlink()
    assert system.adopt_old_name(here, FakeRegistry(), shortcut=new, old_shortcut=old) == [
        "Start menu: removed, its program is gone"]
    assert not old.exists() and not new.exists()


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


def ask_version(name: str) -> str | None:
    """Ask from another thread, as a second launch would, while this thread runs the server."""
    outcome = {}
    worker = threading.Thread(target=lambda: outcome.setdefault("version", control.running_version(name, 3000)))
    worker.start()
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline and worker.is_alive():
        QCoreApplication.processEvents()
        time.sleep(0.005)
    worker.join(2)
    settle = time.monotonic() + 0.25  # the server finishes hanging up before the test lets go of it
    while time.monotonic() < settle:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    return outcome.get("version")


def test_running_copy_says_its_version_and_an_old_copy_says_nothing(qt):
    from whistle_dictation import __version__

    received = []
    name = f"WhistleDictationTest.{uuid.uuid4().hex}"
    assert control.running_version(name, 300) is None  # nobody is running
    server = control.ControlServer(received.append, name=name)
    try:
        assert ask_version(name) == __version__
        assert received == []  # asking is not a command
    finally:
        server.close()

    class Before07(control.ControlServer):
        """A copy from before 0.7 does not know the question: it reads it and hangs up without a word."""

        def _read(self, socket) -> None:
            socket.read(64)
            socket.disconnectFromServer()

    old = Before07(received.append, name=name)
    try:
        assert ask_version(name) == ""
    finally:
        old.close()
    assert "WhistleDictation" in control.server_name()  # the old name on purpose: one copy at a time, old or new


def test_second_launch_names_the_old_copy_or_hands_over_to_the_new_one(monkeypatch):
    from whistle_dictation import __main__ as main_module

    answers, sent, told = [], [], []
    monkeypatch.setattr(control, "running_version", lambda *args, **kwargs: answers.pop(0))
    monkeypatch.setattr(control, "send_command", lambda verb, *args, **kwargs: sent.append(verb) or True)

    answers[:] = ["", ""]  # a copy from before 0.7 hangs up without a word, both times
    assert main_module.hand_over(None, told.append) is True
    assert told == [main_module.OLD_COPY] and sent == [] and answers == []
    assert "Whistle Dictation" in told[0] and "Quit it from its tray menu" in told[0]

    told.clear()
    answers[:] = ["0.7.0"]  # this version: its window is shown
    assert main_module.hand_over(None, told.append) is True
    assert told == [] and sent == ["show"]

    sent.clear()
    answers[:] = ["", "0.7.0"]  # one lost answer is not an old copy
    assert main_module.hand_over(None, told.append) is True
    assert told == [] and sent == ["show"] and answers == []

    sent.clear()
    answers[:] = []  # a command is passed on without asking who is there
    assert main_module.hand_over("toggle", told.append) is True
    assert told == [] and sent == ["toggle"]

    monkeypatch.setattr(control, "send_command", lambda verb, *args, **kwargs: False)
    answers[:] = [None]  # the lock is held, but nobody answers: the caller reports that
    assert main_module.hand_over(None, told.append) is False and told == []
