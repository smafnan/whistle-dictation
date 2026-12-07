"""Short start/stop cues, synthesized here so no third-party sound files are shipped.

Themes: "chime" (two clean notes), "pop" (short percussive blips), "soft" (low,
slow-fading notes) and "custom" (your own data/sounds/custom-start.wav and
custom-stop.wav, 16-bit PCM; the chime is used if a file is missing or unreadable).
"""
from __future__ import annotations

import io
import logging
import sys
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100
NOTE_SECONDS = 0.06
# (frequencies for start, frequencies for stop, seconds per note, decay rate per second)
THEMES = {
    "chime": ((587.33, 880.0), (880.0, 587.33), NOTE_SECONDS, 0.0),
    "pop": ((1046.5,), (659.25,), 0.045, 60.0),
    "soft": ((392.0, 523.25), (523.25, 392.0), 0.09, 18.0),
}
CUES = {"start": 0, "stop": 1}
_LOG = logging.getLogger("whistle_dictation")


def _encode(samples: np.ndarray, sample_rate: int = SAMPLE_RATE, channels: int = 1) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as target:
        target.setnchannels(channels)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(np.clip(samples, -32768, 32767).astype("<i2").tobytes())
    return buffer.getvalue()


def cue_wav(name: str, theme: str = "chime", volume: int = 60) -> bytes:
    """Mono 16-bit WAV bytes for a synthesized cue; volume is 0–100."""
    starts, stops, seconds, decay = THEMES[theme]
    length = int(seconds * SAMPLE_RATE)
    time_axis = np.arange(length) / SAMPLE_RATE
    fade = np.minimum(1.0, np.minimum(np.arange(length), np.arange(length)[::-1]) / (0.005 * SAMPLE_RATE))
    envelope = fade * np.exp(-decay * time_axis)
    notes = [np.sin(2 * np.pi * frequency * time_axis) * envelope
             for frequency in (starts, stops)[CUES[name]]]
    # 60 matches the original fixed level (a quarter of full scale).
    return _encode(np.concatenate(notes) * (volume / 60) * 0.25 * 32767)


def _custom_wav(root: Path, name: str, volume: int) -> bytes | None:
    path = root / "data" / "sounds" / f"custom-{name}.wav"
    try:
        with wave.open(str(path), "rb") as source:
            if source.getsampwidth() != 2 or source.getnframes() > 10 * source.getframerate():
                return None
            samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
            channels, rate = source.getnchannels(), source.getframerate()
    except (OSError, EOFError, wave.Error):
        return None
    return _encode(samples.astype(np.float64) * (volume / 100), rate, channels)


def cue_bytes(root: Path, name: str, theme: str = "chime", volume: int = 60) -> bytes:
    if theme == "custom":
        custom = _custom_wav(root, name, volume)
        if custom is not None:
            return custom
        theme = "chime"
    return cue_wav(name, theme, volume)


def cue_path(root: Path, name: str, theme: str = "chime", volume: int = 60) -> Path:
    """Write the playable cue under data/sounds once; rewrite only when it changes."""
    path = root / "data" / "sounds" / f"{name}.wav"
    content = cue_bytes(root, name, theme, volume)
    if not path.is_file() or path.read_bytes() != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return path


def play_cue(root: Path, name: str, theme: str = "chime", volume: int = 60) -> None:
    """Play asynchronously; a missing audio device must never affect dictation."""
    if sys.platform != "win32" or volume <= 0:
        return
    try:
        import winsound

        winsound.PlaySound(str(cue_path(root, name, theme, volume)),
                           winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception as exc:
        _LOG.warning("Sound cue failed (%s)", type(exc).__name__)
