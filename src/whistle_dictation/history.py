"""Recent dictations: text in memory, audio in memory only, optional text-only file.

Audio is kept so an entry can be re-transcribed with another model; it never
touches the disk and is dropped oldest-first beyond AUDIO_BUDGET_BYTES. When
saving is enabled, only text and metadata are written to data/history.json; when
it is disabled that file is deleted.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .audio import CapturedAudio

AUDIO_BUDGET_BYTES = 96 * 1024 * 1024
MAX_ENTRIES = 50


@dataclass
class HistoryEntry:
    text: str
    raw_text: str
    model: str
    processing_seconds: float
    audio_seconds: float
    note: str = ""  # for example "re-transcribed" or "not inserted"
    created: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    audio: CapturedAudio | None = field(default=None, repr=False, compare=False)

    def to_json(self) -> dict:
        return {"id": self.id, "created": self.created, "text": self.text, "raw_text": self.raw_text,
                "model": self.model, "processing_seconds": self.processing_seconds,
                "audio_seconds": self.audio_seconds, "note": self.note}


class History:
    def __init__(self, limit: int = 5, path: Path | None = None):
        self.limit = limit
        self.path = path  # set only when saving to disk is enabled
        self.entries: list[HistoryEntry] = []  # newest first

    def configure(self, limit: int, path: Path | None, stale_path: Path | None = None) -> None:
        """Apply settings; deleting the file when saving is turned off."""
        self.limit = limit
        self.path = path
        self._trim()
        if path is None and stale_path is not None:
            stale_path.unlink(missing_ok=True)
        self.save()

    def add(self, entry: HistoryEntry) -> None:
        if self.limit <= 0:
            return
        self.entries.insert(0, entry)
        self._trim()
        self.save()

    def get(self, entry_id: str) -> HistoryEntry | None:
        return next((entry for entry in self.entries if entry.id == entry_id), None)

    def remove(self, entry_id: str) -> None:
        self.entries = [entry for entry in self.entries if entry.id != entry_id]
        self.save()

    def clear(self) -> None:
        self.entries = []
        self.save()

    def _trim(self) -> None:
        del self.entries[max(0, self.limit):]
        used = 0
        for entry in self.entries:
            if entry.audio is None:
                continue
            size = entry.audio.samples.nbytes
            if used + size > AUDIO_BUDGET_BYTES:
                entry.audio = None
            else:
                used += size

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                json.dump([entry.to_json() for entry in self.entries], handle, ensure_ascii=False, indent=1)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def load(self) -> None:
        """Read saved text entries; a damaged file is ignored rather than fatal."""
        if self.path is None or not self.path.is_file():
            return
        try:
            items = json.loads(self.path.read_text(encoding="utf-8"))
            entries = [HistoryEntry(text=str(item["text"]), raw_text=str(item.get("raw_text", "")),
                                    model=str(item.get("model", "")),
                                    processing_seconds=float(item.get("processing_seconds", 0)),
                                    audio_seconds=float(item.get("audio_seconds", 0)),
                                    note=str(item.get("note", "")), created=float(item.get("created", 0)),
                                    id=str(item.get("id") or uuid.uuid4().hex))
                       for item in items if isinstance(item, dict) and isinstance(item.get("text"), str)]
        except (OSError, ValueError, TypeError, KeyError):
            return
        self.entries = entries[:max(0, self.limit)]
