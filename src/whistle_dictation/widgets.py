"""Controls that move: buttons that follow the pointer, a key that goes down, numbers that count,
ticks that draw themselves and the rows of the history list.

Each control paints itself from the palette in use and owns a few springs (see
motion.py). State changes at once; the springs only show it, so everything here
works the same with animation switched off.
"""
from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QLabel, QListWidget, QPushButton, QSizePolicy, QSpinBox, QStyle,
    QStyledItemDelegate, QWidget,
)

from . import theme
from .motion import Motion, Spring, mix


def blend(first: QColor | str, second: QColor | str, share: float) -> QColor:
    a, b, share = QColor(first), QColor(second), min(1.0, max(0.0, share))
    return QColor(round(mix(a.red(), b.red(), share)), round(mix(a.green(), b.green(), share)),
                  round(mix(a.blue(), b.blue(), share)), round(mix(a.alpha(), b.alpha(), share)))


def faded(colour: QColor | str, alpha: float) -> QColor:
    result = QColor(colour)
    result.setAlphaF(min(1.0, max(0.0, alpha)))
    return result


def display_font(pixels: float, weight: float) -> QFont:
    """Bahnschrift at any weight between light (300) and bold (700); the weight can be animated."""
    font = QFont(theme.DISPLAY_FAMILIES)
    font.setPixelSize(max(1, round(pixels)))
    font.setWeight(QFont.Weight.Light if weight < 350 else QFont.Weight.Normal if weight < 500
                   else QFont.Weight.DemiBold if weight < 650 else QFont.Weight.Bold)
    try:
        font.setVariableAxis(QFont.Tag("wght"), float(weight))  # in-between weights, where the font has them
    except (AttributeError, TypeError, ValueError):
        pass
    return font


class GlowButton(QPushButton):
    """A button with a light that follows the pointer and a face that gives when pressed.

    The object name picks the look, as in the style sheet: "primary", "ghost" or none.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fixed_palette: theme.Palette | None = None  # set for buttons that sit on the always-dark plate
        self._keyboard = False
        self._motion = Motion(self, hover=Spring(0.0, 300, 30), press=Spring(0.0, 620, 24), light=Spring(0.0, 200, 22))

    def _palette(self) -> theme.Palette:
        return self.fixed_palette or theme.active()

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        metrics = QFontMetricsF(self._font())
        side = 11 if self.objectName() == "ghost" else 19
        return QSize(round(metrics.horizontalAdvance(self.text()) + 2 * side), max(38, round(metrics.height() + 18)))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _font(self) -> QFont:
        font = QFont(self.font())
        if self.objectName() == "primary":
            font.setWeight(QFont.Weight.DemiBold)
        return font

    def enterEvent(self, event) -> None:
        self._motion.to("hover", 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._motion.to("hover", 0.0)
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._motion.to("light", event.position().x())
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._motion.to("press", 1.0)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._motion.to("press", 0.0)
        super().mouseReleaseEvent(event)

    def focusInEvent(self, event) -> None:
        self._keyboard = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                            Qt.FocusReason.ShortcutFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._keyboard = False
        super().focusOutEvent(event)

    def paintEvent(self, _event) -> None:
        p, look = self._palette(), self.objectName()
        hover = self._motion["hover"] if self.isEnabled() else 0.0
        press = self._motion["press"]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        centre = rect.center()
        painter.translate(centre)
        painter.scale(1 - 0.04 * press, 1 - 0.04 * press)
        painter.translate(-centre)
        radius = min(12.0, rect.height() / 2)
        if not self.isEnabled():
            fill = QColor(p.raised if look == "primary" else p.window)
            edge, text = QColor(p.border), QColor(p.faint)
        elif self.isCheckable() and self.isChecked():
            fill, edge, text = QColor(p.accent_soft), QColor(p.accent), QColor(p.accent)
        elif look == "primary":
            fill, edge, text = blend(p.accent, p.accent_hover, hover), None, QColor(p.accent_text)
        elif look == "ghost":
            fill, edge, text = faded(p.raised, 0.85 * hover), None, blend(p.muted, p.text, hover)
        else:
            fill = blend(p.raised, p.border, 0.35 * hover)
            edge, text = blend(p.border, p.accent, 0.75 * hover), QColor(p.text)
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        painter.fillPath(shape, fill)
        if hover > 0.01:  # the light under the pointer
            light = QRadialGradient(QPointF(self._motion["light"], centre.y()), rect.height() * 1.7)
            glow = QColor(255, 255, 255) if look == "primary" else QColor(p.accent)
            light.setColorAt(0.0, faded(glow, (0.42 if look == "primary" else 0.26) * hover))
            light.setColorAt(1.0, faded(glow, 0.0))
            painter.fillPath(shape, light)
        if edge is not None:
            painter.setPen(QPen(edge, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)
        if self._keyboard and self.hasFocus():
            painter.setPen(QPen(QColor(p.accent if look != "primary" else p.text), 1.6))
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), radius + 1, radius + 1)
        painter.setPen(text)
        painter.setFont(self._font())
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        painter.end()


class NavButton(QPushButton):
    """An entry in the rail: the words lean in and grow heavier under the pointer."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setObjectName("nav")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)
        self._motion = Motion(self, hover=Spring(0.0, 260, 26), chosen=Spring(0.0, 220, 26))
        self.toggled.connect(lambda on: self._motion.to("chosen", 1.0 if on else 0.0))

    def enterEvent(self, event) -> None:
        self._motion.to("hover", 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._motion.to("hover", 0.0)
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        p = theme.active()
        hover, chosen = self._motion["hover"], self._motion["chosen"]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        if hover > 0.01 and chosen < 0.99:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(faded(p.raised, 0.9 * hover * (1 - chosen)))
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 11, 11)
        if self.hasFocus() and not self.underMouse():
            painter.setPen(QPen(faded(p.accent, 0.8), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 2, -1, -2), 10, 10)
        painter.setPen(blend(blend(p.muted, p.text, hover), p.accent, chosen))
        painter.setFont(display_font(16, 400 + 240 * max(hover * 0.7, chosen)))
        painter.drawText(rect.adjusted(16 + 5 * hover + 6 * chosen, 0, -6, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.end()


class NavRail(QFrame):
    """The side rail. A marker of light slides to whichever page is open."""

    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self._pages: list[QPushButton] = []
        self._motion = Motion(self, at=Spring(0.0, 210, 21))
        self._placed = False

    def follow(self, buttons: list[QPushButton]) -> None:
        self._pages = list(buttons)
        for button in buttons:
            button.toggled.connect(lambda on, b=button: on and self._go(b))

    def _go(self, button: QPushButton) -> None:
        if self._placed:
            self._motion.to("at", float(button.geometry().top()))
        else:
            self._motion.set("at", float(button.geometry().top()))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._place()
        self._placed = True

    def _place(self) -> None:
        for button in self._pages:
            if button.isChecked():
                self._motion.set("at", float(button.geometry().top()))

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        chosen = next((button for button in self._pages if button.isChecked()), None)
        if chosen is None:
            return
        p = theme.active()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(chosen.geometry())
        box.moveTop(self._motion["at"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.accent_soft))
        painter.drawRoundedRect(box.adjusted(0, 1, 0, -1), 11, 11)
        glow = QRadialGradient(QPointF(box.left() + 4, box.center().y()), 34)
        glow.setColorAt(0.0, faded(p.accent, 0.38))
        glow.setColorAt(1.0, faded(p.accent, 0.0))
        painter.setBrush(glow)
        painter.drawRoundedRect(box.adjusted(0, 1, 0, -1), 11, 11)
        painter.setBrush(QColor(p.accent))
        painter.drawRoundedRect(QRectF(box.left() + 5, box.top() + 11, 3, box.height() - 22), 1.5, 1.5)
        painter.end()


class Choice(QComboBox):
    """A drop-down that looks like one: a small chevron at the right, in the accent colour while it has the pointer."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = theme.active()
        if not self.isEnabled():
            colour = faded(p.faint, 0.5)
        else:
            colour = QColor(p.accent if self.underMouse() or self.hasFocus() else p.muted)
        x, y = self.width() - 17.0, self.height() / 2.0 + 0.5
        chevron = QPainterPath()
        chevron.moveTo(x - 4.5, y - 2.5)
        chevron.lineTo(x, y + 2.5)
        chevron.lineTo(x + 4.5, y - 2.5)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(colour, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(chevron)
        painter.end()


class Tick(QCheckBox):
    """A checkbox that paints itself: the box fills with the accent and the tick is drawn in."""

    BOX, GAP = 18.0, 9.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._keyboard = False
        self._motion = Motion(self, hover=Spring(0.0, 300, 30), on=Spring(0.0, 380, 28))
        self.toggled.connect(lambda checked: self._motion.to("on", 1.0 if checked else 0.0))

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        metrics = self.fontMetrics()
        return QSize(round(self.BOX + self.GAP + metrics.horizontalAdvance(self.text()) + 6),
                     max(26, metrics.height() + 8))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def hitButton(self, position) -> bool:
        return self.rect().contains(position)  # the words tick the box as well

    def enterEvent(self, event) -> None:
        self._motion.to("hover", 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._motion.to("hover", 0.0)
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self._keyboard = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                            Qt.FocusReason.ShortcutFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._keyboard = False
        super().focusOutEvent(event)

    def paintEvent(self, _event) -> None:
        p = theme.active()
        on = min(1.0, max(0.0, self._motion["on"]))
        hover = self._motion["hover"] if self.isEnabled() else 0.0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(1.0, (self.height() - self.BOX) / 2, self.BOX, self.BOX)
        if self.isEnabled():
            fill = blend(p.surface, p.accent, on)
            edge = blend(blend(p.border_strong, p.accent, hover), p.accent, on)
            mark, words = QColor(p.accent_text), QColor(p.text)
        else:
            fill, edge = blend(p.window, p.border, on), QColor(p.border)
            mark, words = QColor(p.faint), QColor(p.faint)
        painter.setPen(QPen(edge, 1.2))
        painter.setBrush(fill)
        painter.drawRoundedRect(box, 5.5, 5.5)
        if on > 0.02:  # two strokes, drawn as far as the spring has come
            start = QPointF(box.left() + 4.4, box.center().y() + 0.6)
            corner = QPointF(box.left() + 7.7, box.bottom() - 5.0)
            end = QPointF(box.right() - 4.2, box.top() + 5.4)
            down, up = min(1.0, on / 0.4), max(0.0, (on - 0.4) / 0.6)
            tick = QPainterPath(start)
            tick.lineTo(start + (corner - start) * down)
            if up > 0:
                tick.lineTo(corner + (end - corner) * up)
            painter.setPen(QPen(mark, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
        if self._keyboard and self.hasFocus():
            painter.setPen(QPen(QColor(p.accent), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(-2.5, -2.5, 2.5, 2.5), 7.5, 7.5)
        painter.setPen(words)
        painter.setFont(self.font())
        left = self.BOX + self.GAP + 1
        painter.drawText(QRectF(left, 0, self.width() - left, self.height()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.end()


class HistoryRows(QStyledItemDelegate):
    """One dictation in the history list: when it was said, its words, and under them the model
    that wrote them. What went differently (not inserted, re-transcribed) is a small label."""

    ROW = 62
    DETAILS = Qt.ItemDataRole.UserRole + 1  # {"when", "text", "meta", "note", "alert", "spoken"}

    def sizeHint(self, _option, _index) -> QSize:
        return QSize(240, self.ROW)

    def paint(self, painter, option, index) -> None:
        p = theme.active()
        details = index.data(self.DETAILS) or {}
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(1, 2, -1, -2)
        painter.setPen(Qt.PenStyle.NoPen)
        if selected:
            painter.setBrush(QColor(p.accent_soft))
            painter.drawRoundedRect(rect, 11, 11)
            painter.setBrush(QColor(p.accent))
            painter.drawRoundedRect(QRectF(rect.left() + 5, rect.top() + 13, 3, rect.height() - 26), 1.5, 1.5)
        elif hovered:
            painter.setBrush(QColor(p.raised))
            painter.drawRoundedRect(rect, 11, 11)
        when_width = 64.0
        left, right = rect.left() + 18 + when_width, rect.right() - 14
        painter.setPen(QColor(p.accent if selected else p.muted))
        painter.setFont(display_font(15, 500))
        painter.drawText(QRectF(rect.left() + 18, rect.top() + 9, when_width, 22),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, details.get("when", ""))
        words = QFont(option.font)
        painter.setFont(words)
        painter.setPen(QColor(p.text if details.get("spoken", True) else p.muted))
        text = details.get("text") or str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        painter.drawText(QRectF(left, rect.top() + 9, right - left, 22),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetricsF(words).elidedText(text, Qt.TextElideMode.ElideRight, right - left))
        small = QFont(option.font)
        small.setPixelSize(12)
        metrics = QFontMetricsF(small)
        painter.setFont(small)
        note, taken = details.get("note", ""), 0.0
        if note:
            taken = metrics.horizontalAdvance(note) + 18
            label = QRectF(right - taken, rect.bottom() - 28, taken, 20)
            tone = QColor(p.warning if details.get("alert") else p.accent)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(blend(p.surface, tone, 0.14))  # the same on a plain, hovered or selected row
            painter.drawRoundedRect(label, 10, 10)
            painter.setPen(tone)
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, note)
            taken += 10
        painter.setPen(QColor(p.muted))
        room = max(0.0, right - left - taken)
        painter.drawText(QRectF(left, rect.bottom() - 28, room, 20),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(details.get("meta", ""), Qt.TextElideMode.ElideRight, room))
        painter.restore()


class HistoryList(QListWidget):
    """The history as two-line rows. While it is empty it says what will appear here."""

    def __init__(self):
        super().__init__()
        self.empty_text = ""
        self.setItemDelegate(HistoryRows(self))
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.count() or not self.empty_text:
            return
        painter = QPainter(self.viewport())
        painter.setPen(QColor(theme.active().muted))
        painter.drawText(QRectF(self.viewport().rect()).adjusted(28, 20, -28, -20),
                         int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), self.empty_text)
        painter.end()


class Number(QSpinBox):
    """A number to type, or to change with the arrow keys and the wheel; no tiny stepper buttons."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)


class OneLine(QLabel):
    """A line of text that ends in an ellipsis when there is no room for all of it.

    `text()` stays whole, and the whole text is the tooltip while it is cut short."""

    def __init__(self, colour: str, text: str = ""):
        super().__init__(text)
        self._colour = QColor(colour)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(self.text()) + 2, metrics.height() + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.fontMetrics().height() + 2)

    def paintEvent(self, _event) -> None:
        metrics = self.fontMetrics()
        shown = metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        hint = self.text() if shown != self.text() else ""
        if hint != self.toolTip():
            self.setToolTip(hint)
        painter = QPainter(self)
        painter.setPen(self._colour)
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)
        painter.end()


class KeyCap(QLabel):
    """The user's own shortcut drawn as a key. It goes down when the real key does."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setObjectName("keycap")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pressed = False
        self._motion = Motion(self, down=Spring(0.0, 700, 26), hover=Spring(0.0, 280, 28))

    def set_pressed(self, pressed: bool) -> None:
        self.pressed = bool(pressed)
        self._motion.to("down", 1.0 if pressed else 0.0)

    def enterEvent(self, event) -> None:
        self._motion.to("hover", 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._motion.to("hover", 0.0)
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:
        metrics = QFontMetricsF(display_font(18, 600))
        return QSize(round(metrics.horizontalAdvance(self.text()) + 34), 46)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event) -> None:
        p = theme.active()
        down, hover = self._motion["down"], self._motion["hover"]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        whole = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        travel = 4.0  # how far the key goes down
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(blend(p.border_strong, p.accent, 0.5 * down))
        painter.drawRoundedRect(whole.adjusted(0, travel, 0, 0), 10, 10)  # the body the face sits on
        face = whole.adjusted(0, travel * down, 0, -travel + travel * down)
        painter.setBrush(blend(p.surface, p.raised, 0.6 * hover + 0.4 * down))
        painter.setPen(QPen(blend(blend(p.border_strong, p.accent, 0.7 * hover), p.accent, down), 1.2))
        painter.drawRoundedRect(face, 10, 10)
        painter.setPen(blend(p.text, p.accent, down))
        painter.setFont(display_font(18, 600))
        painter.drawText(face, Qt.AlignmentFlag.AlignCenter, self.text())
        painter.end()


class StatNumber(QLabel):
    """A large number with its caption. It counts up to a new value and thickens under the pointer."""

    def __init__(self, caption: str, show: Callable[[float], str]):
        super().__init__("0")
        self.setObjectName("statValue")
        self.caption = caption
        self._show = show
        self._from = self._to = 0.0
        self._motion = Motion(self, count=Spring(1.0, 60, 15), hover=Spring(0.0, 240, 24))
        self.setMinimumSize(110, 76)

    def set_number(self, value: float) -> None:
        """The label's text is the final number at once; what is painted counts its way there."""
        value = float(value)
        text = self._show(value)
        if text == self.text():
            return
        self._from = mix(self._from, self._to, min(1.0, self._motion["count"]))
        self._to = value
        self.setText(text)
        self._motion.set("count", 0.0)
        self._motion.to("count", 1.0)

    def enterEvent(self, event) -> None:
        self._motion.to("hover", 1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._motion.to("hover", 0.0)
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(150, 76)

    def paintEvent(self, _event) -> None:
        p = theme.active()
        count, hover = min(1.0, self._motion["count"]), self._motion["hover"]
        text = self.text() if count >= 0.999 else self._show(mix(self._from, self._to, count))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = display_font(38, 300 + 300 * hover)
        painter.setFont(font)
        painter.setPen(blend(p.text, p.accent, 0.9 * hover))
        painter.drawText(QRectF(2, 0, self.width() - 2, 46), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        line_y = 50.0
        painter.setPen(QPen(QColor(p.border), 1))
        painter.drawLine(QPointF(2, line_y), QPointF(self.width() - 10, line_y))
        if hover > 0.01:  # the rule under the number lights up from the left
            painter.setPen(QPen(QColor(p.accent), 1.6))
            painter.drawLine(QPointF(2, line_y), QPointF(2 + (self.width() - 12) * hover, line_y))
        caption = QFont(self.font())
        caption.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
        caption.setPixelSize(12)
        caption.setWeight(QFont.Weight.Normal)
        painter.setFont(caption)
        painter.setPen(blend(p.muted, p.text, hover))
        painter.drawText(QRectF(2, 55, self.width() - 2, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         self.caption)
        painter.end()


class Curtain(QWidget):
    """Covers its parent in the page colour and fades away: how a page arrives."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._motion = Motion(self, cover=Spring(0.0, 90, 19), on_frame=self._frame)
        self.hide()

    def sweep(self) -> None:
        parent = self.parentWidget()
        if parent is None or not parent.isVisible():
            return
        self.setGeometry(parent.rect())
        self.raise_()
        self.show()
        self._motion.set("cover", 1.0)
        self._motion.to("cover", 0.0)

    def _frame(self) -> None:
        if self._motion["cover"] <= 0.004 and self._motion.target("cover") == 0.0:
            self.hide()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), faded(theme.active().window, self._motion["cover"]))
        painter.end()


def tint_title_bar(window: QWidget, palette: theme.Palette) -> None:
    """Colour a window's title bar like the page under it (Windows 11; older systems ignore it)."""
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    if (window.windowType() not in (Qt.WindowType.Window, Qt.WindowType.Dialog)
            or window.windowFlags() & Qt.WindowType.FramelessWindowHint):
        return
    try:
        import ctypes

        handle = int(window.winId())

        def put(attribute: int, value: int) -> None:
            number = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(number), ctypes.sizeof(number))

        def colour(name: str) -> int:
            c = QColor(name)
            return c.red() | (c.green() << 8) | (c.blue() << 16)

        put(20, 1 if palette.name == "dark" else 0)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        put(35, colour(palette.window))               # DWMWA_CAPTION_COLOR
        put(36, colour(palette.text))                 # DWMWA_TEXT_COLOR
        put(34, colour(palette.border))               # DWMWA_BORDER_COLOR
    except (OSError, AttributeError, ValueError):
        pass
