"""The mark: a W that is a standing wave, and the full stop it ends in.

A whistle is an open pipe, and the air in an open pipe swings in a standing wave. Its
fourth harmonic, drawn from one end of the pipe to the other, is the letter W. Half a
swing later the same wave is an M; the eye sees both and the blur between them. Sand
strewn into the pipe settles on the wave, and at its end lies a full stop: sound, then
writing.

The mark is drawn three ways, as type is cut for different sizes. Small, it is the bold
letter and the stop. Larger, the other half of the swing shows behind it. Large, it is
the sand itself. Everything here is geometry and painting and depends on nothing else in
the app, so the tray, the program file's icon and the sand on the plate share one mark.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

NIGHT_TOP, NIGHT_BOTTOM, NIGHT_EDGE = "#141B4D", "#060819", "#2A3470"
SAND_REST, GOLD, GOLD_HOT = "#B97F2A", "#FFC55A", "#FFF1CF"

# The mark in a square 64 units wide: where the wave runs, and where the full stop sits.
WAVE = (10.5, 44.5, 19.5, 44.5)  # left, right, top, bottom
STOP_X, STOP_RADIUS = 52.5, 3.5
STROKE, STROKE_SMALL = 4.5, 5.6  # the letter is cut bolder for the smallest sizes
SHARPEN = 0.85  # 0 is a pure cosine; 1 adds a triangle wave's whole third harmonic, which reads more as a letter
SMALL, LARGE = 40, 96  # pixels: below SMALL only the letter and the stop, from LARGE on the sand


def _swing(angle: float) -> float:
    """Height of the wave, from -1 to 1: a cosine with part of a triangle wave's third harmonic."""
    return (math.cos(angle) + SHARPEN * math.cos(3 * angle) / 9) / (1 + SHARPEN / 9)


def wave_points(phase: float = 1.0, count: int = 129) -> np.ndarray:
    """`count` points along the wave in the 64-unit square; `phase` 1 is the W, -1 the M half a swing later."""
    left, right, top, bottom = WAVE
    t = np.linspace(0.0, 1.0, count)
    height = np.array([_swing(4 * math.pi * value) for value in t])
    return np.column_stack((left + (right - left) * t, (top + bottom) / 2 - phase * (bottom - top) / 2 * height))


def stop_centre(stroke: float = STROKE) -> tuple[float, float]:
    """Middle of the full stop: it stands on the line the letter stands on."""
    return STOP_X, WAVE[3] + stroke / 2 - STOP_RADIUS


def _path(points: np.ndarray, scale: float, dx: float, dy: float) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(dx + points[0, 0] * scale, dy + points[0, 1] * scale)
    for x, y in points[1:]:
        path.lineTo(dx + x * scale, dy + y * scale)
    return path


def _pen(colour: str | QColor, width: float, strength: float = 1.0) -> QPen:
    ink = QColor(colour)
    ink.setAlphaF(ink.alphaF() * strength)
    return QPen(ink, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def sand_points(count: int, seed: int = 7, loose: float = 0.07) -> tuple[np.ndarray, np.ndarray]:
    """Where `count` grains lie once they have settled on the mark, in the 64-unit square.

    Returns the places and, for each grain, how far it lies from the line (0 on it, 1 a
    stroke's edge away, more for the few grains strewn about). The last grains are the stop."""
    rng = np.random.default_rng(seed)
    line = wave_points(count=513)
    in_stop = max(1, count // 14)
    on_wave = count - in_stop
    places = line[rng.integers(0, len(line), on_wave)] + rng.standard_normal((on_wave, 2)) * (STROKE * 0.27)
    astray = rng.random(on_wave) < loose
    places[astray] += rng.standard_normal((int(astray.sum()), 2)) * (STROKE * 1.9)
    nearest = np.min(np.hypot(places[:, None, 0] - line[None, ::8, 0], places[:, None, 1] - line[None, ::8, 1]), axis=1)
    angle, radius = rng.random(in_stop) * math.tau, np.sqrt(rng.random(in_stop)) * STOP_RADIUS
    centre = stop_centre()
    stop = np.column_stack((centre[0] + radius * np.cos(angle), centre[1] + radius * np.sin(angle)))
    return (np.vstack((places, stop)).astype(np.float32),
            np.concatenate((nearest / (STROKE * 0.5), np.zeros(in_stop))).astype(np.float32))


def paint_mark(painter: QPainter, rect: QRectF, colour: str | QColor = GOLD, hot: str | QColor | None = None,
               pixels: float | None = None) -> None:
    """Draw the mark, without a ground, into the square `rect`.

    `pixels` is how large that square is on the screen, when the painter is scaled; it picks the cut."""
    side = min(rect.width(), rect.height())
    scale, dx, dy = side / 64, rect.x(), rect.y()
    pixels = side if pixels is None else pixels
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    stroke = STROKE_SMALL if pixels < SMALL else STROKE
    letter = _path(wave_points(), scale, dx, dy)
    if pixels >= SMALL:
        other = wave_points(-1.0)
        # The blur between the two ends of the swing, a chain of lenses, and the far end itself.
        between = _path(np.vstack((wave_points(), other[::-1])), scale, dx, dy)
        between.closeSubpath()
        between.setFillRule(Qt.FillRule.WindingFill)
        blur = QColor(colour)
        blur.setAlphaF(blur.alphaF() * 0.13)
        painter.fillPath(between, blur)
        painter.setPen(_pen(colour, stroke * 0.5 * scale, 0.42))
        painter.drawPath(_path(other, scale, dx, dy))
    painter.setPen(_pen(colour, max(stroke * scale, 1.35 * side / pixels)))
    painter.drawPath(letter)
    centre = stop_centre(stroke)
    radius = max(STOP_RADIUS * scale, 1.0 * side / pixels)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(hot or colour))
    painter.drawEllipse(QPointF(dx + centre[0] * scale, dy + centre[1] * scale), radius, radius)
    painter.restore()


def paint_sand_mark(painter: QPainter, rect: QRectF, pixels: float | None = None) -> None:
    """The mark as settled sand: grains on the wave, a few strewn about, and the stop in one piece."""
    side = min(rect.width(), rect.height())
    scale, dx, dy = side / 64, rect.x(), rect.y()
    pixels = side if pixels is None else pixels
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for width, strength in ((3.4, 0.028), (2.2, 0.04), (1.3, 0.05)):  # the light the sand throws on the plate
        painter.setPen(_pen(GOLD, STROKE * width * scale, strength))
        painter.drawPath(_path(wave_points(), scale, dx, dy))
    places, distance = sand_points(int(min(3800, 320 + pixels * pixels / 16)))
    grain = max(0.85, pixels / 256 * 1.45) * side / pixels
    painter.setPen(Qt.PenStyle.NoPen)
    on_wave = len(places) - max(1, len(places) // 14)
    for (x, y), far in zip(places[:on_wave], distance[:on_wave], strict=True):
        ink = QColor(GOLD_HOT if far < 0.55 else GOLD if far < 1.5 else SAND_REST)
        ink.setAlphaF(0.95 if far < 1.5 else 0.6)
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(dx + x * scale, dy + y * scale), grain, grain)
    centre = stop_centre()
    painter.setBrush(QColor(GOLD_HOT))
    painter.drawEllipse(QPointF(dx + centre[0] * scale, dy + centre[1] * scale), STOP_RADIUS * scale, STOP_RADIUS * scale)
    painter.restore()


def icon_pixmap(size: int = 64, colour: str = GOLD) -> QPixmap:
    """The mark on the night plate, at `size` pixels. Another `colour` draws the letter in it (the tray's states)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = size / 64
    ground = QLinearGradient(0, 2 * scale, 0, 62 * scale)
    ground.setColorAt(0.0, QColor(NIGHT_TOP))
    ground.setColorAt(1.0, QColor(NIGHT_BOTTOM))
    painter.setBrush(ground)
    painter.setPen(QPen(QColor(NIGHT_EDGE), max(1.0, scale)) if size >= SMALL else Qt.PenStyle.NoPen)
    plate = QPainterPath()
    plate.addRoundedRect(QRectF(2 * scale, 2 * scale, 60 * scale, 60 * scale), 17 * scale, 17 * scale)
    painter.drawPath(plate)
    square = QRectF(0, 0, size, size)
    if size >= LARGE and colour == GOLD:
        painter.setClipPath(plate)  # no grain lies beside the plate
        paint_sand_mark(painter, square)
    else:
        paint_mark(painter, square, colour, hot=GOLD_HOT if colour == GOLD else colour)
    painter.end()
    return pixmap


def app_icon(colour: str = GOLD) -> QIcon:
    """The app's icon, drawn at the sizes the tray, the title bar and the taskbar ask for."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(icon_pixmap(size, colour))
    return icon
