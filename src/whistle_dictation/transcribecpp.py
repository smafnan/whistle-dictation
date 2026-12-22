"""Speech models in GGUF form through transcribe.cpp on a graphics processor.

transcribe.cpp (MIT) is the engine of the Handy dictation app; its Windows package
runs on any GPU with a Vulkan driver. Measured on this app's development laptop
(Intel Arc 140V): Cohere Transcribe 2 Nano answers in about 0.1 to 0.2 s per
dictation, and Cohere Transcribe 2 in 0.2 to 0.5 s with half the German errors of
Whisper large-v3-turbo (docs/BENCHMARKS.md).

These models take no vocabulary prompt, so personal dictionary words are applied
after recognition by near-miss correction (see correction.py). They also do not say
which language they heard; with several languages ticked the app decides from the
text (see language.py). Apart from its own libraries and the graphics driver, the
engine opens only the local model file, after models.py has checked its SHA256; it
makes no network request.

Only the speech worker loads a model. The tray app asks which GPUs exist through
models.gpus(), which runs gpu_devices() in a short-lived process so the graphics
driver never loads into the tray app itself.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path

import numpy as np

from . import vad

# A separate graphics card first, then one built into the processor. Other device types
# the engine may list ("accel", "unknown") are not used.
_RANK = {"gpu": 0, "igpu": 1}
# Working space on top of the weights while a model runs (measured: Nano about 558 MB for
# 528 MB of weights, Cohere Transcribe 2 about 2,380 MB for 2,352 MB).
HEADROOM = 1.2
WARM_SECONDS = 28  # audio.split_audio cuts a dictation into pieces of at most this length


@contextlib.contextmanager
def _stderr_muted():
    """Nothing reaches stderr inside: the native library lists its devices there while it loads."""
    try:
        saved = os.dup(2)
    except OSError:  # a windowed app has no stderr to mute
        yield
        return
    try:
        with open(os.devnull, "w") as nowhere:
            os.dup2(nowhere.fileno(), 2)
            yield
    finally:
        os.dup2(saved, 2)
        os.close(saved)


def _engine():
    with _stderr_muted():
        import transcribe_cpp

        transcribe_cpp.set_log_callback(None)  # and it would report every later step as well
        transcribe_cpp.backends()  # the devices are listed (and logged) on first use
    return transcribe_cpp


def gpu_devices() -> list:
    """GPUs transcribe.cpp can run on, best first; empty when there is none or the engine is missing."""
    try:
        devices = _engine().backends()
    except Exception:
        return []
    found = [device for device in devices if getattr(device, "device_type", None) in _RANK]
    return sorted(found, key=lambda device: (_RANK[device.device_type], -(device.memory_total or 0)))


def fits(memory_total: int | None, need_bytes: int) -> bool:
    """Whether a device's memory (None or 0 when the driver does not say) can hold a model."""
    return not need_bytes or not memory_total or memory_total >= need_bytes


def gpu_device(need_bytes: int = 0):
    """The best GPU with room for `need_bytes`, or None."""
    return next((device for device in gpu_devices() if fits(device.memory_total, need_bytes)), None)


def gpu_name(need_bytes: int = 0) -> str | None:
    device = gpu_device(need_bytes)
    return None if device is None else str(device.description)


class GgufRecognizer:
    supports_translation = False

    def __init__(self, path: Path, smaller: str | None = None):
        """`smaller` names a smaller model to suggest when this one does not fit in graphics memory."""
        engine = self._engine = _engine()
        from .models import cpu_models

        self._instead = f"{smaller} or a CPU model" if smaller else f"a CPU model ({cpu_models()})"
        need = int(path.stat().st_size * HEADROOM)
        device = gpu_device(need)
        if device is None:
            if gpu_device() is not None:
                raise RuntimeError(f"This model needs about {need / 1e9:.1f} GB of graphics memory, more than the "
                                   f"graphics processor here has. Choose {self._instead} under Settings → General → Speech model.")
            raise RuntimeError("This model needs a graphics processor with a Vulkan driver, which was not found "
                               f"on this computer. Choose {cpu_models()} under Settings → General → Speech model.")
        try:
            self.model = engine.Model(path, device=device)
            self.languages = frozenset(getattr(self.model.capabilities, "languages", ()) or ())
            self.session = self.model.session()
            # The first run prepares the GPU programs (several seconds the very first time on a
            # computer); spend it here, during loading, so the user's first dictation is already fast.
            self.session.run(np.zeros(16000, dtype=np.float32), language="en")
            try:
                # A second run as long as the longest piece a dictation is cut into. Without it the
                # first dictation after loading took about 1.5 s longer with the large model
                # (measured on an Intel Arc 140V); with it, about half a second more loading.
                self.session.run(np.zeros(WARM_SECONDS * 16000, dtype=np.float32), language=None)
            except engine.OutOfMemory:
                pass  # room for short dictations only; a long one says so when it comes
        except engine.OutOfMemory as exc:
            raise RuntimeError(f"{device.description} has too little free graphics memory for this model "
                               f"(about {need / 1e9:.1f} GB). Close other programs that use the graphics "
                               f"processor, or choose {self._instead} under Settings → General → Speech model.") from exc
        vad.speech_only(np.zeros(16000, dtype=np.float32))  # loads the voice-activity model too

    def transcribe(self, samples, *, language: str | None, keywords: list[str],
                   task: str = "transcribe") -> dict:
        # keywords and task are accepted for interface parity and unused. For silence the
        # model writes a stock phrase ("I'm not sure."), so decode voiced audio only.
        speech = vad.speech_only(np.asarray(samples, dtype=np.float32))
        if speech is None:
            return {"text": ""}
        # A language the model does not know is left to its own detection.
        known = language if language and (not self.languages or language in self.languages) else None
        try:
            result = self.session.run(speech, language=known)
        except self._engine.OutOfMemory as exc:  # a long dictation needs more working memory than loading
            raise RuntimeError("The graphics processor ran out of free memory while writing this dictation. "
                               "Close other programs that use the graphics processor, "
                               f"or choose {self._instead} under Settings → General → Speech model.") from exc
        except self._engine.OutputTruncated as exc:  # also a run stopped for repeating itself
            # Keep what was recognised before the engine stopped rather than lose the dictation.
            if exc.partial_result is None:
                raise
            result = exc.partial_result
        heard = getattr(result, "language", None)
        return {"text": str(result.text).strip(), **({"language": str(heard)} if heard else {})}
