"""Small state machine shared by the tray app and its tests."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any
from uuid import uuid4


class State(str, Enum):
    LOADING = "loading"
    READY = "ready"
    RECORDING = "recording"
    PROCESSING = "processing"
    ERROR = "error"
    CLOSED = "closed"
    SLEEPING = "sleeping"  # model unloaded after idle time; reloads when dictation starts


@dataclass
class Session:
    state: State = State.LOADING
    request_id: str | None = None
    target: Any = None

    def ready(self) -> None:
        if self.state in (State.LOADING, State.ERROR, State.SLEEPING):
            self.state = State.READY

    def sleep(self) -> None:
        if self.state == State.READY:
            self.state = State.SLEEPING

    def start(self, target: Any = None, *, early: bool = False) -> str:
        """Begin recording. ``early`` also allows it while the model loads or sleeps;
        the caller then queues the audio until the engine reports ready."""
        allowed = (State.READY, State.LOADING, State.SLEEPING) if early else (State.READY,)
        if self.state not in allowed:
            raise RuntimeError("Dictation is not ready.")
        self.request_id = uuid4().hex
        self.target = target
        self.state = State.RECORDING
        return self.request_id

    def process(self) -> None:
        if self.state != State.RECORDING:
            raise RuntimeError("No recording to transcribe.")
        self.state = State.PROCESSING

    def accepts(self, request_id: str | None) -> bool:
        return self.state == State.PROCESSING and self.request_id == request_id

    def complete(self, request_id: str) -> bool:
        if not self.accepts(request_id):
            return False
        self.state = State.READY
        return True

    def reset(self, *, reload: bool = False) -> None:
        self.request_id = None
        self.target = None
        if self.state != State.CLOSED:
            self.state = State.LOADING if reload else State.READY

    def fail(self) -> None:
        if self.state != State.CLOSED:
            self.state = State.ERROR
            self.request_id = None
            self.target = None

    def close(self) -> None:
        self.state = State.CLOSED
        self.request_id = None
        self.target = None
