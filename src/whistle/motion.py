"""One clock, springs and easing for every animation in the app.

Motion is decoration: a widget's state changes at once and the animation only shows
the change. With motion off (Windows "Animation effects" switched off, or the tests'
offscreen platform) every spring jumps straight to its target, so the same code runs
with and without animation. The clock ticks only while something is moving and only
for widgets that are on screen.
"""
from __future__ import annotations

import math
import os
import sys
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QTimer

FRAME_MS = 16
SNAP = math.inf  # a time step that means "finish now"


def system_animations() -> bool:
    """False when Windows has "Animation effects" switched off (Accessibility > Visual effects)."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        value = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0):  # SPI_GETCLIENTAREAANIMATION
            return bool(value.value)
    except (OSError, AttributeError):
        pass
    return True


def wanted() -> bool:
    if os.environ.get("WHISTLE_MOTION", "").lower() in ("off", "0", "no"):
        return False
    return os.environ.get("QT_QPA_PLATFORM") != "offscreen" and system_animations()


class Clock(QObject):
    """Calls each subscriber with the seconds since the last frame until it returns False."""

    def __init__(self):
        super().__init__()
        self.enabled = wanted()
        self.manual = False  # True: only advance() moves time (frame-by-frame rendering)
        self.seconds = 0.0   # time the animations have seen; drives slow idle movement
        self._steps: list[Callable[[float], bool]] = []
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)

    def add(self, step: Callable[[float], bool]) -> None:
        if not self.enabled:
            step(SNAP)
            return
        if step not in self._steps:
            self._steps.append(step)
        if not self.manual and not self._timer.isActive():
            self._last = time.perf_counter()
            self._timer.start()

    def remove(self, step: Callable[[float], bool]) -> None:
        if step in self._steps:
            self._steps.remove(step)

    def _tick(self) -> None:
        now = time.perf_counter()
        elapsed, self._last = now - self._last, now
        self.advance(min(0.05, max(0.001, elapsed)))  # a stall never becomes one huge jump

    def advance(self, seconds: float) -> None:
        self.seconds += seconds
        for step in list(self._steps):
            try:
                alive = step(seconds)
            except RuntimeError:  # the widget behind it was deleted
                alive = False
            if not alive:
                self.remove(step)
        if not self._steps:
            self._timer.stop()

    @property
    def busy(self) -> bool:
        return bool(self._steps)


_clock: Clock | None = None


def clock() -> Clock:
    global _clock
    if _clock is None:
        _clock = Clock()
    return _clock


class Spring:
    """A value pulled to its target by a damped spring: it starts fast and settles softly."""

    __slots__ = ("value", "target", "velocity", "stiffness", "damping")

    def __init__(self, value: float = 0.0, stiffness: float = 260.0, damping: float = 26.0):
        self.value = self.target = float(value)
        self.velocity = 0.0
        self.stiffness, self.damping = stiffness, damping

    def snap(self, value: float | None = None) -> None:
        if value is not None:
            self.target = float(value)
        self.value, self.velocity = self.target, 0.0

    @property
    def moving(self) -> bool:
        return self.value != self.target or self.velocity != 0.0

    def step(self, seconds: float) -> bool:
        """Advance; True while it is still moving."""
        if not math.isfinite(seconds):
            self.snap()
            return False
        remaining = seconds
        while remaining > 0:  # small steps keep a stiff spring stable
            part = min(0.004, remaining)
            self.velocity += (self.stiffness * (self.target - self.value) - self.damping * self.velocity) * part
            self.value += self.velocity * part
            remaining -= part
        if abs(self.target - self.value) < 0.0015 and abs(self.velocity) < 0.02:
            self.snap()
            return False
        return True


class Motion:
    """The springs of one widget. Moving any of them repaints the widget until all have settled."""

    def __init__(self, widget, on_frame: Callable[[], None] | None = None, **springs: Spring):
        self.widget = widget
        self.springs = springs
        self._on_frame = on_frame

    def __getitem__(self, name: str) -> float:
        return self.springs[name].value

    def target(self, name: str) -> float:
        return self.springs[name].target

    def to(self, name: str, target: float) -> None:
        spring = self.springs[name]
        if spring.target == target and spring.value == target:
            return
        spring.target = float(target)
        clock().add(self._step)

    def kick(self, name: str, velocity: float) -> None:
        """Push a spring without changing where it rests (a press, a bump)."""
        self.springs[name].velocity += velocity
        clock().add(self._step)

    def set(self, name: str, value: float) -> None:
        self.springs[name].snap(value)
        self._frame()

    def _frame(self) -> None:
        if self._on_frame is not None:
            self._on_frame()
        self.widget.update()

    def _step(self, seconds: float) -> bool:
        if math.isfinite(seconds) and not self.widget.isVisible():
            seconds = SNAP  # nothing to show: finish quietly and stop the clock
        moving = False
        for spring in self.springs.values():
            moving = spring.step(seconds) or moving
        self._frame()
        return moving


def ease_out(t: float) -> float:
    """Fast start, soft landing (cubic)."""
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def mix(a: float, b: float, t: float) -> float:
    return a + (b - a) * t
