"""Control a running instance from the command line (and hotkey tools or launchers).

    Whistle --toggle      start or stop dictation (like a tap of the shortcut)
    Whistle --toggle-ai   the same, with AI clean-up for that dictation
    Whistle --cancel      cancel the current dictation
    Whistle               (second launch) show the running app's window

The running app listens on a local socket that only the current Windows user can
open (QLocalServer.UserAccessOption) and accepts only these fixed words. Asked for
its "version" it answers with it; a copy from before 0.7 hangs up without a word,
which is how a second launch tells that the copy with the old name is still running.

The socket keeps the name the app had before 0.7 (and so does the single-instance
lock in __main__): an older copy and this one must never run side by side, because
both would take the dictation key.
"""
from __future__ import annotations

import getpass
import hashlib
import logging
import time
from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

VERBS = {"toggle", "toggle-ai", "cancel", "show"}
_LOG = logging.getLogger("whistle_dictation")


def server_name() -> str:
    user = hashlib.sha256(getpass.getuser().encode("utf-8")).hexdigest()[:16]
    return f"WhistleDictation.Control.{user}"


class ControlServer(QObject):
    def __init__(self, handler: Callable[[str], None], name: str | None = None, parent=None):
        super().__init__(parent)
        self.handler = handler
        self.name = name or server_name()
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self.name)  # a crashed instance can leave a stale name behind
        self.listening = self.server.listen(self.name)
        if not self.listening:
            _LOG.warning("Command-line control unavailable")
        self.server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda socket=socket: self._read(socket))
            socket.disconnected.connect(socket.deleteLater)

    def _read(self, socket: QLocalSocket) -> None:
        verb = bytes(socket.read(64)).decode("ascii", errors="ignore").strip()
        if verb == "version":
            from . import __version__

            socket.write(__version__.encode("ascii"))
            socket.flush()
        socket.disconnectFromServer()  # what was written is sent first
        if verb in VERBS:
            self.handler(verb)

    def close(self) -> None:
        self.server.close()


def send_command(verb: str, name: str | None = None, timeout_ms: int = 1500) -> bool:
    """Deliver one verb to the running instance; False when none is listening."""
    if verb not in VERBS:
        raise ValueError(f"Unknown command: {verb}")
    # QLocalServer listens on \\.\pipe\<name>. A plain synchronous pipe write is used
    # here because QLocalSocket only completes writes inside an event loop, which a
    # short-lived command-line launch never runs.
    path = "\\\\.\\pipe\\" + (name or server_name())
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        try:
            with open(path, "wb", buffering=0) as pipe:
                pipe.write(verb.encode("ascii") + b"\n")
            return True
        except FileNotFoundError:
            return False  # no instance is listening
        except OSError:
            if time.monotonic() >= deadline:  # all pipe instances busy
                return False
            time.sleep(0.05)


def running_version(name: str | None = None, timeout_ms: int = 1500) -> str | None:
    """The version of the copy that is running: "" when it does not say (it is older than 0.7),
    None when no copy answers in time."""
    import threading

    path = "\\\\.\\pipe\\" + (name or server_name())
    answer: list[str] = []

    def ask() -> None:
        try:
            with open(path, "r+b", buffering=0) as pipe:
                pipe.write(b"version\n")
                try:
                    answer.append(pipe.read(32).decode("ascii", errors="ignore").strip())
                except OSError:
                    answer.append("")  # it hung up without a word
        except OSError:
            pass  # nobody is listening, or every pipe is busy

    # The read waits for the other copy, which may be busy: never longer than the timeout.
    thread = threading.Thread(target=ask, name="whistle-version", daemon=True)
    thread.start()
    thread.join(timeout_ms / 1000)
    return answer[0] if answer else None
