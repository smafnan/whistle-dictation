"""Small painting helpers the designs share: fonts by pixel size, text on a baseline, wrapping."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

UI = "Segoe UI Variable Text"
DISPLAY = "Segoe UI Variable Display"
BLACK = "Segoe UI Black"
DIN = "Bahnschrift"
ELLIPSIS = "…"


@lru_cache(maxsize=256)
def _font(family: str, pixels: int, weight: int, width: float | None, spacing: float) -> QFont:
    font = QFont([family, "Segoe UI"])
    font.setPixelSize(max(1, pixels))
    font.setWeight(QFont.Weight(min(900, max(100, weight))))
    try:  # the in-between weights and widths of the variable fonts, where the font has them
        if family == DIN or family.startswith("Segoe UI Variable"):
            font.setVariableAxis(QFont.Tag("wght"), float(weight))
        if width is not None:
            font.setVariableAxis(QFont.Tag("wdth"), float(width))
    except (AttributeError, TypeError, ValueError):
        pass
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def font(family: str, pixels: float, weight: int = 400, width: float | None = None, spacing: float = 0.0) -> QFont:
    return QFont(_font(family, int(round(pixels)), int(weight), width, round(float(spacing), 2)))


def advance(words: str, face: QFont) -> float:
    return QFontMetricsF(face).horizontalAdvance(words)


def text(painter: QPainter, x: float, baseline: float, words: str, face: QFont, colour, align: str = "l") -> float:
    """Draw `words` with their baseline at `baseline`; `align` is "l", "c" or "r". Returns their width."""
    width = advance(words, face)
    if align == "r":
        x -= width
    elif align == "c":
        x -= width / 2
    painter.setFont(face)
    painter.setPen(QColor(colour))
    painter.drawText(QPointF(x, baseline), words)
    return width


def elide(words: str, face: QFont, limit: float) -> str:
    return QFontMetricsF(face).elidedText(words, Qt.TextElideMode.ElideRight, max(0.0, limit))


def wrap(words: str, face: QFont, limit: float, lines: int | None = None) -> list[str]:
    """Break `words` into lines no wider than `limit`; with `lines`, the last one ends in an ellipsis."""
    result, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if advance(trial, face) <= limit or not line:
            line = trial
        else:
            result.append(line)
            line = word
    if line:
        result.append(line)
    if lines is not None and len(result) > lines:
        rest = " ".join(result[lines - 1:])
        result = result[:lines - 1] + [elide(rest, face, limit)]
    return [elide(row, face, limit) for row in result]


def rounded(painter: QPainter, rect: QRectF, radius: float, fill=None, pen=None, pen_width: float = 1.0) -> None:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    if fill is not None:
        painter.fillPath(path, QColor(fill) if isinstance(fill, str) else fill)
    if pen is not None:
        painter.setPen(QPen(QColor(pen), pen_width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


def tone(colour, alpha: float) -> QColor:
    result = QColor(colour)
    result.setAlphaF(min(1.0, max(0.0, alpha)))
    return result


def blend(first, second, share: float) -> QColor:
    a, b, share = QColor(first), QColor(second), min(1.0, max(0.0, share))
    return QColor(round(a.red() + (b.red() - a.red()) * share), round(a.green() + (b.green() - a.green()) * share),
                  round(a.blue() + (b.blue() - a.blue()) * share), round(a.alpha() + (b.alpha() - a.alpha()) * share))


def focus_ring(painter: QPainter, rect: QRectF, radius: float, colour) -> None:
    painter.setPen(QPen(QColor(colour), 2.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)
