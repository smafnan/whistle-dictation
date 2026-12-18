"""Usage statistics hold numbers only and survive a damaged file."""
from __future__ import annotations

import json
import time

from whistle_dictation.stats import TYPING_WPM, Stats

DAY = time.mktime((2026, 3, 10, 12, 0, 0, 0, 0, -1))
NEXT_DAY = DAY + 86400


def test_counts_words_time_and_today():
    stats = Stats()
    stats.add("Hello there, how are you?", 2.0, now=DAY)
    stats.add("  ", 5.0, now=DAY)  # nothing said: not counted
    stats.add("Guten Morgen zusammen.", 1.0, now=DAY)
    summary = stats.summary(now=DAY)
    assert (summary["words_today"], summary["words_total"], stats.dictations) == (8, 8, 2)
    assert round(summary["wpm"]) == 160  # 8 words in 3 seconds of speech
    assert summary["minutes_saved"] == 8 / TYPING_WPM - 3 / 60


def test_today_starts_again_each_day_and_totals_stay():
    stats = Stats()
    stats.add("one two three", 1.5, now=DAY)
    assert stats.summary(now=NEXT_DAY)["words_today"] == 0
    stats.add("four five", 1.0, now=NEXT_DAY)
    summary = stats.summary(now=NEXT_DAY)
    assert (summary["words_today"], summary["words_total"]) == (2, 5)


def test_slow_dictation_never_reports_negative_time_saved():
    stats = Stats()
    stats.add("one", 600.0, now=DAY)
    assert stats.summary(now=DAY)["minutes_saved"] == 0.0
    assert Stats().summary() == {"words_today": 0, "words_total": 0, "wpm": 0.0, "minutes_saved": 0.0}


def test_file_holds_numbers_only_and_round_trips(tmp_path):
    path = tmp_path / "data" / "stats.json"
    stats = Stats()
    stats.add("A private sentence nobody should find on disk.", 3.0, now=DAY)
    stats.save(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert set(saved) == {"words_total", "seconds_total", "dictations", "day", "words_today"}
    assert "private" not in path.read_text(encoding="utf-8")
    assert Stats.load(path) == stats
    assert not path.with_suffix(".json.tmp").exists()
    Stats().save(None)  # no path: nothing is written


def test_damaged_or_implausible_files_start_from_zero(tmp_path):
    path = tmp_path / "stats.json"
    for content in ("", "{broken", "[]", '{"words_total": 5}',
                    '{"words_total": -1, "seconds_total": 1, "dictations": 1, "day": "", "words_today": 0}',
                    '{"words_total": 1, "seconds_total": "x", "dictations": 1, "day": "", "words_today": 0}',
                    '{"words_total": 1, "seconds_total": 1, "dictations": 1, "day": "", "words_today": 9}',
                    '{"words_total": true, "seconds_total": 1, "dictations": 1, "day": "", "words_today": 0}'):
        path.write_text(content, encoding="utf-8")
        assert Stats.load(path) == Stats()
    assert Stats.load(tmp_path / "missing.json") == Stats() and Stats.load(None) == Stats()
