"""Start-with-Windows registry value, Core Audio GUIDs, and the local control socket."""
from __future__ import annotations

import os
import threading
import time
import uuid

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
    registry = FakeRegistry()
    assert not system.autostart_enabled(registry)
    system.set_autostart(True, '"C:\\App\\Run.cmd" -Hidden', registry)
    assert system.autostart_enabled(registry)
    assert registry.values == {"WhistleDictation": '"C:\\App\\Run.cmd" -Hidden'}
    system.set_autostart(False, "", registry)
    system.set_autostart(False, "", registry)  # already off: no error
    assert registry.values == {} and not system.autostart_enabled(registry)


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
