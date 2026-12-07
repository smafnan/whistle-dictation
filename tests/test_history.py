"""History storage and the side runner used for re-transcription and the voice check."""
from __future__ import annotations

import json

import numpy as np
import pytest

from whistle_dictation import history as history_module
from whistle_dictation.audio import CapturedAudio
from whistle_dictation.config import Settings
from whistle_dictation.history import History, HistoryEntry
from whistle_dictation.sidecar import SideRunner


def entry(text, seconds=1.0, model="turbo"):
    audio = CapturedAudio(np.zeros(int(seconds * 16000), np.float32), 16000)
    return HistoryEntry(text=text, raw_text=text.lower(), model=model, processing_seconds=0.5,
                        audio_seconds=seconds, audio=audio)


def test_history_keeps_newest_first_within_limit():
    store = History(limit=2)
    for text in ("one", "two", "three"):
        store.add(entry(text))
    assert [item.text for item in store.entries] == ["three", "two"]


def test_zero_limit_disables_history():
    store = History(limit=0)
    store.add(entry("one"))
    assert store.entries == []


def test_audio_beyond_the_memory_budget_is_dropped_oldest_first(monkeypatch):
    monkeypatch.setattr(history_module, "AUDIO_BUDGET_BYTES", 16000 * 4 * 2)
    store = History(limit=5)
    for text in ("old", "middle", "new"):
        store.add(entry(text))
    assert [item.audio is not None for item in store.entries] == [True, True, False]


def test_saved_history_contains_text_but_never_audio(tmp_path):
    path = tmp_path / "data" / "history.json"
    store = History(limit=5, path=path)
    store.add(entry("Send the report."))
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved[0]["text"] == "Send the report." and "audio" not in saved[0]
    reloaded = History(limit=5, path=path)
    reloaded.load()
    assert reloaded.entries[0].text == "Send the report." and reloaded.entries[0].audio is None


def test_turning_saving_off_deletes_the_file(tmp_path):
    path = tmp_path / "history.json"
    store = History(limit=5, path=path)
    store.add(entry("private"))
    assert path.is_file()
    store.configure(5, None, stale_path=path)
    assert not path.exists() and store.entries[0].text == "private"


def test_damaged_history_file_is_ignored(tmp_path):
    path = tmp_path / "history.json"
    path.write_text("{not json", encoding="utf-8")
    store = History(limit=5, path=path)
    store.load()
    assert store.entries == []


def test_remove_and_clear(tmp_path):
    store = History(limit=5)
    first, second = entry("a"), entry("b")
    store.add(first)
    store.add(second)
    store.remove(first.id)
    assert [item.text for item in store.entries] == ["b"]
    store.clear()
    assert store.entries == []


class FakeEngine:
    instances: list = []

    def __init__(self, root):
        self.root = root
        self.recognizer = None
        self.events: list[dict] = []
        self.submitted: list[str] = []
        self.closed = False
        self.start_error = None
        FakeEngine.instances.append(self)

    def start(self):
        if self.start_error:
            raise self.start_error

    def submit(self, request_id, captured, settings):
        self.submitted.append((request_id, settings.recognizer))

    def poll(self):
        events, self.events = self.events, []
        return events

    def close(self):
        self.closed = True


@pytest.fixture
def runner():
    FakeEngine.instances = []
    side = SideRunner("root", FakeEngine)
    side.results, side.finished = [], []
    side.on_result = lambda job, tag, message: side.results.append((job.model, tag, message["text"]))
    side.on_job_done = lambda job, error: side.finished.append((job.model, error))
    return side


def audio():
    return CapturedAudio(np.zeros(16000, np.float32), 16000)


def test_side_runner_runs_models_one_at_a_time_and_closes_each_worker(runner):
    recordings = [("0", audio()), ("1", audio())]
    runner.run("parakeet", recordings, Settings())
    runner.run("turbo", recordings, Settings())
    assert len(FakeEngine.instances) == 1 and FakeEngine.instances[0].recognizer == "parakeet"
    first = FakeEngine.instances[0]
    first.events = [{"kind": "ready"}]
    runner.poll()
    assert first.submitted == [("side-parakeet-0", "parakeet")]
    first.events = [{"kind": "result", "text": "a", "seconds": 0.1}]
    runner.poll()
    first.events = [{"kind": "result", "text": "b", "seconds": 0.1}]
    runner.poll()
    assert first.closed and runner.finished == [("parakeet", None)]
    assert runner.job.model == "turbo" and FakeEngine.instances[1].recognizer == "turbo"
    assert runner.results == [("parakeet", "0", "a"), ("parakeet", "1", "b")]
    assert runner.job is not None and runner.busy


def test_side_runner_reports_errors_and_moves_on(runner):
    runner.run("turbo", [("0", audio())], Settings())
    runner.run("whistle", [("0", audio())], Settings())
    FakeEngine.instances[0].events = [{"kind": "error", "request_id": None, "message": "not installed"}]
    runner.poll()
    assert runner.finished == [("turbo", "not installed")]
    assert FakeEngine.instances[0].closed and runner.job.model == "whistle"


def test_side_runner_ignores_messages_after_a_job_finishes(runner):
    runner.run("turbo", [("0", audio())], Settings())
    runner.run("parakeet", [("0", audio())], Settings())
    first = FakeEngine.instances[0]
    first.events = [{"kind": "ready"}]
    runner.poll()
    first.events = [{"kind": "result", "text": "x", "seconds": 0.1},
                    {"kind": "result", "text": "stale", "seconds": 0.1}]
    runner.poll()
    assert runner.results == [("turbo", "0", "x")]
    assert FakeEngine.instances[1].submitted == []


def test_side_runner_cancel_closes_the_worker_and_clears_the_queue(runner):
    runner.run("turbo", [("0", audio())], Settings())
    runner.run("parakeet", [("0", audio())], Settings())
    runner.cancel()
    assert FakeEngine.instances[0].closed and not runner.busy
    runner.poll()


def test_side_runner_start_failure_is_reported(runner, monkeypatch):
    original = FakeEngine.__init__

    def failing(self, root):
        original(self, root)
        self.start_error = RuntimeError("spawn failed")

    monkeypatch.setattr(FakeEngine, "__init__", failing)
    runner.run("turbo", [("0", audio())], Settings())
    assert runner.finished == [("turbo", "spawn failed")] and not runner.busy
