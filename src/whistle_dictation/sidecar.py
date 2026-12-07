"""Run recordings through other models without touching the dictation worker.

Re-transcribing a history entry and the voice check both need a model other than
the one loaded for dictation. Swapping the dictation worker would put its session,
cancellation and insertion guarantees at risk, so each job here gets its own
short-lived EngineService: load the model, transcribe the recordings in order,
close. Jobs run one model at a time; the owner calls poll() from a Qt timer.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import Callable

from .audio import CapturedAudio
from .config import Settings
from .engine import EngineService


@dataclass
class SideJob:
    model: str
    recordings: list[tuple[str, CapturedAudio]]
    settings: Settings
    started: float = 0.0
    load_seconds: float | None = None
    index: int = 0
    results: dict[str, dict] = field(default_factory=dict)


class SideRunner:
    def __init__(self, root, engine_factory=EngineService):
        self.root = root
        self.engine_factory = engine_factory
        self.queue: list[SideJob] = []
        self.job: SideJob | None = None
        self.engine = None
        self.on_result: Callable[[SideJob, str, dict], None] | None = None
        self.on_job_done: Callable[[SideJob, str | None], None] | None = None

    @property
    def busy(self) -> bool:
        return self.job is not None or bool(self.queue)

    def run(self, model: str, recordings: list[tuple[str, CapturedAudio]], settings: Settings) -> None:
        self.queue.append(SideJob(model, list(recordings), replace(settings, recognizer=model)))
        if self.job is None:
            self._next()

    def _next(self) -> None:
        self._close_engine()
        self.job = self.queue.pop(0) if self.queue else None
        if self.job is None:
            return
        engine = self.engine_factory(self.root)
        engine.recognizer = self.job.model
        self.engine = engine
        self.job.started = time.monotonic()
        try:
            engine.start()
        except Exception as exc:
            self._finish(str(exc))

    def _submit(self) -> None:
        job = self.job
        if job.index >= len(job.recordings):
            self._finish(None)
            return
        tag, audio = job.recordings[job.index]
        self.engine.submit(f"side-{job.model}-{tag}", audio, job.settings)

    def _finish(self, error: str | None) -> None:
        job = self.job
        self._close_engine()
        self.job = None
        if self.on_job_done:
            self.on_job_done(job, error)
        self._next()

    def poll(self) -> None:
        if self.engine is None or self.job is None:
            return
        engine = self.engine
        try:
            messages = engine.poll()
        except Exception as exc:
            self._finish(f"Speech engine communication failed: {exc}")
            return
        for message in messages:
            job = self.job
            # A finished job closes its worker; later messages belong to nobody.
            if job is None or self.engine is not engine:
                return
            kind = message["kind"]
            if kind == "ready":
                job.load_seconds = time.monotonic() - job.started
                self._submit()
            elif kind == "result":
                tag = job.recordings[job.index][0]
                job.results[tag] = message
                if self.on_result:
                    self.on_result(job, tag, message)
                job.index += 1
                self._submit()
            elif kind == "error":
                self._finish(message.get("message") or "Speech engine error.")

    def cancel(self) -> None:
        self.queue.clear()
        self.job = None
        self._close_engine()

    def _close_engine(self) -> None:
        engine, self.engine = self.engine, None
        if engine is not None:
            engine.close()
