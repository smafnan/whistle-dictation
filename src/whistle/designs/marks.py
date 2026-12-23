"""The whistle and the pictograms, drawn as paths so that they are sharp at any size.

Every pictogram is drawn into a square `rect` in one colour, with one stroke weight
relative to the square, so a row of them reads as one set.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QTransform


def whistle(rect: QRectF, tilt: float = -24.0, simple: bool = False) -> QPainterPath:
    """A pea whistle from the side: round barrel, straight mouthpiece, the sound slot, the ring.

    `simple` leaves the ring out and widens the slot, for sizes where they would only be noise.
    The shapes are joined in a 1000-unit square, so their curves stay smooth."""
    u = 1000.0
    body = QPainterPath()
    body.addEllipse(QPointF(0.37 * u, 0.62 * u), 0.27 * u, 0.27 * u)
    mouth = QPainterPath()
    mouth.moveTo(0.37 * u, 0.35 * u)
    mouth.lineTo(0.90 * u, 0.385 * u)
    mouth.quadTo(0.955 * u, 0.39 * u, 0.955 * u, 0.445 * u)
    mouth.lineTo(0.955 * u, 0.50 * u)
    mouth.quadTo(0.955 * u, 0.548 * u, 0.90 * u, 0.55 * u)
    mouth.lineTo(0.50 * u, 0.58 * u)
    mouth.closeSubpath()
    shape = body.united(mouth)
    slot = QPainterPath()
    slot.addRoundedRect(QRectF(0.525 * u, 0.30 * u, (0.125 if simple else 0.10) * u, 0.15 * u), 0.02 * u, 0.02 * u)
    shape = shape.subtracted(slot)
    if not simple:
        ring = QPainterPath()
        ring.addEllipse(QPointF(0.125 * u, 0.80 * u), 0.095 * u, 0.095 * u)
        hole = QPainterPath()
        hole.addEllipse(QPointF(0.125 * u, 0.80 * u), 0.046 * u, 0.046 * u)
        shape = shape.united(ring.subtracted(hole))
    turn = QTransform()
    turn.translate(rect.x() + rect.width() * 0.5, rect.y() + rect.height() * 0.5)
    turn.rotate(tilt)
    turn.scale(rect.width() / u, rect.height() / u)
    turn.translate(-0.5 * u, -0.56 * u)
    return turn.map(shape)


def _pen(colour, width: float) -> QPen:
    return QPen(QColor(colour), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin)


def arrow(painter: QPainter, rect: QRectF, colour, angle: float = 0.0) -> None:
    """A sign arrow: shaft and open head. It points right at angle 0 and turns clockwise."""
    side = rect.width()
    painter.save()
    painter.translate(rect.center())
    painter.rotate(angle)
    painter.setPen(_pen(colour, side * 0.115))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    reach = side * 0.27
    painter.drawLine(QPointF(-reach, 0), QPointF(reach * 0.86, 0))
    head = QPainterPath()
    head.moveTo(reach * 0.05, -reach * 0.95)
    head.lineTo(reach, 0)
    head.lineTo(reach * 0.05, reach * 0.95)
    painter.drawPath(head)
    painter.restore()


def check(painter: QPainter, rect: QRectF, colour) -> None:
    side = rect.width()
    painter.setPen(_pen(colour, side * 0.12))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(rect.x() + side * 0.24, rect.y() + side * 0.52)
    path.lineTo(rect.x() + side * 0.43, rect.y() + side * 0.70)
    path.lineTo(rect.x() + side * 0.77, rect.y() + side * 0.31)
    painter.drawPath(path)


def mic(painter: QPainter, rect: QRectF, colour) -> None:
    side, x, y = rect.width(), rect.x(), rect.y()
    head = QPainterPath()
    head.addRoundedRect(QRectF(x + side * 0.39, y + side * 0.18, side * 0.22, side * 0.40), side * 0.11, side * 0.11)
    painter.fillPath(head, QColor(colour))
    painter.setPen(_pen(colour, side * 0.075))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(x + side * 0.27, y + side * 0.22, side * 0.46, side * 0.46), 180 * 16, 180 * 16)
    painter.drawLine(QPointF(x + side * 0.5, y + side * 0.68), QPointF(x + side * 0.5, y + side * 0.80))
    painter.drawLine(QPointF(x + side * 0.36, y + side * 0.82), QPointF(x + side * 0.64, y + side * 0.82))


def keypress(painter: QPainter, rect: QRectF, colour) -> None:
    """A key seen from the front with an arrow pressing it."""
    side, x, y = rect.width(), rect.x(), rect.y()
    painter.setPen(_pen(colour, side * 0.075))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(x + side * 0.20, y + side * 0.52, side * 0.60, side * 0.30), side * 0.05, side * 0.05)
    painter.drawLine(QPointF(x + side * 0.5, y + side * 0.14), QPointF(x + side * 0.5, y + side * 0.40))
    head = QPainterPath()
    head.moveTo(x + side * 0.37, y + side * 0.29)
    head.lineTo(x + side * 0.5, y + side * 0.42)
    head.lineTo(x + side * 0.63, y + side * 0.29)
    painter.drawPath(head)


def lock(painter: QPainter, rect: QRectF, colour) -> None:
    side, x, y = rect.width(), rect.x(), rect.y()
    painter.fillRect(QRectF(x + side * 0.26, y + side * 0.46, side * 0.48, side * 0.36), QColor(colour))
    painter.setPen(_pen(colour, side * 0.085))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(x + side * 0.34, y + side * 0.18, side * 0.32, side * 0.36), 0, 180 * 16)
    painter.drawLine(QPointF(x + side * 0.34, y + side * 0.36), QPointF(x + side * 0.34, y + side * 0.48))
    painter.drawLine(QPointF(x + side * 0.66, y + side * 0.36), QPointF(x + side * 0.66, y + side * 0.48))


def dots(painter: QPainter, rect: QRectF, colour, lit: float | None = None) -> None:
    """Three dots: work in progress. `lit` (0..3) makes the dot at that place stronger, for a running light."""
    side = rect.width()
    painter.setPen(Qt.PenStyle.NoPen)
    for index in range(3):
        ink = QColor(colour)
        if lit is not None:
            near = min(abs(lit - index), abs(lit - index - 3), abs(lit - index + 3))
            ink.setAlphaF(ink.alphaF() * (0.35 + 0.65 * max(0.0, 1.0 - near)))
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(rect.x() + side * (0.28 + 0.22 * index), rect.center().y()), side * 0.07, side * 0.07)


def warning(painter: QPainter, rect: QRectF, colour) -> None:
    """An exclamation mark: something stopped."""
    side, x, y = rect.width(), rect.x(), rect.y()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colour))
    painter.drawRect(QRectF(x + side * 0.44, y + side * 0.20, side * 0.12, side * 0.40))
    painter.drawRect(QRectF(x + side * 0.44, y + side * 0.68, side * 0.12, side * 0.12))
