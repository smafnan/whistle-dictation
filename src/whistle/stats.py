"""Local usage statistics: counts and durations only, never a word of what was said.

Kept in data/stats.json so the home page can show words dictated and time saved.
Nothing here leaves the computer; deleting the file resets the numbers.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

TYPING_WPM = 40  # an ordinary typing speed, used to estimate the time dictation saved


@dataclass
class Stats:
    words_total: int = 0
    seconds_total: float = 0.0  # time spent speaking
    dictations: int = 0
    day: str = ""               # local date the "today" count belongs to
    words_today: int = 0

    @classmethod
    def load(cls, path: Path | None) -> Stats:
        """Saved numbers, or zeros when the file is missing or unreadable (never an error)."""
        stats = cls()
        if path is None or not path.exists():
            return stats
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            words, seconds, count = value["words_total"], value["seconds_total"], value["dictations"]
            day, today = value["day"], value["words_today"]
            if (type(words) is int and type(count) is int and type(today) is int and isinstance(day, str)
                    and isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
                    and words >= 0 and count >= 0 and 0 <= today <= words and 0 <= seconds < 1e9):
                stats = cls(words, float(seconds), count, day, today)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return stats

    def add(self, text: str, audio_seconds: float, now: float | None = None) -> None:
        """Count one dictation. Only the number of words is kept."""
        words = len(text.split())
        if words == 0:
            return
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        if today != self.day:
            self.day, self.words_today = today, 0
        self.words_total += words
        self.words_today += words
        self.seconds_total += max(0.0, float(audio_seconds))
        self.dictations += 1

    def summary(self, now: float | None = None) -> dict:
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        minutes = self.seconds_total / 60
        return {
            "words_today": self.words_today if today == self.day else 0,
            "words_total": self.words_total,
            "wpm": self.words_total / minutes if minutes > 0 else 0.0,
            "minutes_saved": max(0.0, self.words_total / TYPING_WPM - minutes),
        }

    def save(self, path: Path | None) -> None:
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(asdict(self), handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
