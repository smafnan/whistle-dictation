"""Control a running instance from the command line (and hotkey tools or launchers).

    WhistleDictation --toggle      start or stop dictation (like a tap of the shortcut)
    WhistleDictation --toggle-ai   the same, with AI clean-up for that dictation
    WhistleDictation --cancel      cancel the current dictation
    WhistleDictation               (second launch) show the running app's window

The running app listens on a local socket that only the current Windows user can
open (QLocalServer.UserAccessOption) and accepts only these fixed words.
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
        socket.disconnectFromServer()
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
