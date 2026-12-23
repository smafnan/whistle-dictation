"""Qt widgets; microphone and inference coordination lives in app.py."""
from __future__ import annotations

import math
import re
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QProcess, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGraphicsOpacityEffect, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QHeaderView, QScrollArea, QSlider, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from . import brand, designs, models
from .audio import input_devices
from .config import Settings
from .designs import Facts, PillFacts
from .keyhook import canonical_shortcut, capture_key, is_single_key, key_from_vkey, parse_key
from . import motion
from .plate import Plate
from .theme import DARK, ICE, stylesheet
from . import theme as _theme
from .widgets import (Choice, Curtain, GlowButton, HistoryList, HistoryRows, KeyCap, Number, OneLine, StatNumber,
                      StringNav, StringTabs, Tick, blend, faded, tint_title_bar)

VK_ESCAPE = 0x1B

STYLE = stylesheet(DARK)  # default sheet; the controller applies the theme chosen in Settings


def icon_pixmap(size: int = 64, color: str = brand.GOLD) -> QPixmap:
    """The mark on the night plate, at `size` pixels (see brand.py)."""
    return brand.icon_pixmap(size, color)


def tray_icon(color: str = brand.GOLD) -> QIcon:
    """The app's icon, drawn at the sizes the tray, the title bar and the taskbar ask for."""
    return brand.app_icon(color)


class LevelMeter(QWidget):
    """The pill's ribbon of sand: grains thrown about by the voice, like the plate in the window.

    "level" follows the microphone, "dots" sends a wave along the row while the text is
    written, and "check" lets the grains settle into a tick.
    """

    GRAINS = 26

    def __init__(self, palette=None):
        super().__init__()
        self.setFixedSize(66, 28)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._level = 0.0
        self._clipping = False
        self._phase = 0.0
        self._tick = 0.0  # 0: a row of grains, 1: the grains have formed a tick
        self.mode = "level"  # "level", "dots" or "check"
        palette = palette or DARK  # the pill is night in every theme; a dialog may stand on other ground
        self.color = QColor(palette.accent)
        self.rest = QColor(palette.border_strong)
        self.alarm = QColor(palette.danger)  # too loud
        # Every grain swings at its own pace, so the ribbon looks like sand and not like a drawn curve.
        self._pace = [5.0 + 6.0 * ((index * 7919) % 97) / 97 for index in range(self.GRAINS)]
        self._start = [math.tau * ((index * 104729) % 89) / 89 for index in range(self.GRAINS)]

    @staticmethod
    def scale(rms: float) -> float:
        """Map block RMS to 0..1 on a -60..0 dBFS scale."""
        if rms <= 0:
            return 0.0
        return min(1.0, max(0.0, (20 * math.log10(rms) + 60) / 60))

    def set_level(self, rms: float, clipping: bool = False) -> None:
        target = self.scale(rms)
        # Rise instantly, fall gently, so the sand reads as a meter rather than flicker.
        self._level = target if target > self._level else self._level * 0.6 + target * 0.4
        self._clipping = clipping
        self.update()

    def advance(self, seconds: float = 0.04) -> None:
        """One animation step; called by the pill's timer while it is visible."""
        self._phase += seconds
        goal = 1.0 if self.mode == "check" else 0.0
        self._tick += (goal - self._tick) * min(1.0, 14.0 * seconds)
        self.update()

    def _tick_point(self, along: float, width: float, middle: float) -> QPointF:
        """The point `along` (0..1) the tick's two strokes."""
        start, corner, end = (QPointF(width * 0.30, middle + 1), QPointF(width * 0.44, middle + 7),
                              QPointF(width * 0.72, middle - 7))
        if along < 0.36:
            return start + (corner - start) * (along / 0.36)
        return corner + (end - corner) * ((along - 0.36) / 0.64)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        width, middle = self.width(), self.height() / 2
        reach = middle - 3.0
        lit = self.alarm if self._clipping and self.mode == "level" else self.color
        tick = self._tick if motion.clock().enabled else (1.0 if self.mode == "check" else 0.0)
        for index in range(self.GRAINS):
            along = index / (self.GRAINS - 1)
            x, y, heat = 3.0 + along * (width - 6.0), middle, 0.0
            if self.mode == "dots":  # a swell travels along the row; without animation it stands in the middle
                head = (self._phase * 0.9) % 1.3 - 0.15 if motion.clock().enabled else 0.5
                heat = math.exp(-((along - head) / 0.14) ** 2)
                y = middle - heat * reach * 0.85
            elif self.mode == "level":  # loops and still points, like a string that sounds
                loop = 0.28 + 0.72 * abs(math.sin(math.pi * 2.5 * along))
                swing = math.sin(self._phase * self._pace[index] + self._start[index])
                y = middle + swing * loop * reach * self._level
                heat = min(1.0, abs(swing) * self._level * 1.4 + (0.35 if self._level > 0.04 else 0.0))
            if tick > 0.001:
                goal = self._tick_point(along, width, middle)
                x, y, heat = motion.mix(x, goal.x(), tick), motion.mix(y, goal.y(), tick), max(heat, tick)
            painter.setBrush(blend(self.rest, lit, heat))
            size = 1.25 + 0.85 * heat
            painter.drawEllipse(QPointF(x, y), size, size)
        painter.end()


class Indicator(QWidget):
    """The floating pill: quiet, never focused, placed by the text cursor or at a screen edge.

    It floats over other applications, so the sand design keeps it dark, whatever theme the
    windows use. A design with a pill of its own (`designs.PillLook`) paints all of it from
    `facts()`; the label, the meter and the badge then only hold what there is to show.
    `activity` reports what the pill is showing, so the window can show the same.
    """

    activity = Signal(str)  # "listening", "handsfree", "working", "done", "problem" or "idle"

    STATES = {  # state -> (rim colour, ribbon mode)
        "listening": (DARK.accent, "level"), "handsfree": (ICE, "level"),
        "working": (DARK.faint, "dots"), "done": (DARK.success, "check"), "info": (DARK.faint, "level"),
        "problem": (DARK.danger, "level"),
    }

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedHeight(48)
        self.label = QLabel()
        self.label.setStyleSheet(f"color: {DARK.text}; background: transparent; font-size: 14px; font-weight: 600;")
        self.chip = QLabel()
        self.chip.setStyleSheet(f"color: {DARK.accent}; background: rgba(255, 197, 90, 0.14);"
                                " border: 1px solid rgba(255, 197, 90, 0.5); border-radius: 10px; padding: 0 8px;"
                                " font-size: 11px; font-weight: 700;")
        self.chip.setFixedHeight(20)
        self.chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chip.hide()
        self._chip_on = False
        self._meter_on = True
        self.meter = LevelMeter()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 18, 0)
        layout.setSpacing(11)
        layout.addWidget(self.meter)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.position = "bottom"  # "caret", "bottom", "top" or "off"
        self.state = "info"
        self._border = QColor(DARK.faint)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(motion.FRAME_MS)
        self._timer.timeout.connect(self._frame)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._expire)
        self._after = None
        self._screen = None
        self._anchor: QPoint | None = None
        self._home: QPoint | None = None  # where the pill rests; it slides the last few pixels there
        self._pop = motion.Spring(1.0, stiffness=330, damping=26)
        self._last_frame = 0.0
        self._announced = "idle"

    def facts(self) -> PillFacts:
        """What is on show, for a design that paints the pill."""
        meter, moving = self.meter, motion.clock().enabled
        return PillFacts(text=self.label.text(), state=self.state, mode=meter.mode, meter=self._meter_on,
                         level=meter._level, clipping=meter._clipping, phase=meter._phase if moving else 0.0,
                         tick=meter._tick if moving else (1.0 if meter.mode == "check" else 0.0),
                         chip=self.chip.text() if self._chip_on else "")

    def _sync_parts(self) -> None:
        """The pill's own label, meter and badge are on show only while it draws itself."""
        own = designs.active().pill is None
        self.label.setVisible(own)
        self.meter.setVisible(own and self._meter_on)
        self.chip.setVisible(own and self._chip_on)

    def restyle(self) -> None:
        """Another design is on: wear its pill."""
        self._sync_parts()
        if self.isVisible():
            self._fit()
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        look = designs.active().pill
        if look is not None:
            look.paint(painter, QRectF(self.rect()), self.facts())
            painter.end()
            return
        rect = QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
        round_ = rect.height() / 2
        ground = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        ground.setColorAt(0.0, QColor(16, 23, 66, 246))
        ground.setColorAt(1.0, QColor(6, 8, 26, 246))
        heard = self.meter._level if self.meter.mode == "level" and self.meter.isVisible() else 0.0
        painter.setBrush(ground)
        painter.setPen(QPen(faded(self._border, 0.16 + 0.5 * heard), 4.0))  # the rim swells with the voice
        painter.drawRoundedRect(rect, round_, round_)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._border, 1.3))
        painter.drawRoundedRect(rect, round_, round_)
        painter.end()

    def set_state(self, state: str) -> None:
        self.state = state if state in self.STATES else "info"
        border, mode = self.STATES[self.state]
        self._border = QColor(border)
        self.meter.mode = mode
        self.meter.color = QColor(border if self.state in ("done", "handsfree") else DARK.accent)
        self.update()

    def _announce(self, state: str) -> None:
        state = "idle" if state == "info" else state
        if state != self._announced:
            self._announced = state
            self.activity.emit(state)

    @property
    def shown(self) -> str:
        """What the pill last reported: "idle" while it shows nothing or only a hint."""
        return self._announced

    def hide(self) -> None:
        super().hide()
        self._hide_timer.stop()  # also when the pill is switched off and was never on screen
        self._after = None
        self._announce("idle")

    def _frame(self) -> None:
        now = time.perf_counter()
        seconds, self._last_frame = min(0.05, max(0.0, now - self._last_frame)), now
        self.meter.advance(seconds)
        if self._pop.value != self._pop.target or self._pop.velocity:
            self._pop.step(seconds)
            self._show_pop()
        self.update()

    def _show_pop(self) -> None:
        """The pill fades in and slides the last few pixels into place."""
        arrived = min(1.0, max(0.0, self._pop.value))
        self.setWindowOpacity(arrived)
        if self._home is not None:
            rise = round((1.0 - self._pop.value) * (-12 if self.position == "top" else 12))
            self.move(self._home.x(), self._home.y() + rise)

    def _rest_at(self, x: int, y: int) -> None:
        self._home = QPoint(x, y)
        rise = round((1.0 - self._pop.value) * (-12 if self.position == "top" else 12))
        self.move(x, y + rise)

    @property
    def temporary(self) -> bool:
        """True while a short-lived message (such as the "inserted" tick) is on screen."""
        return self._hide_timer.isActive()

    def set_language(self, code: str | None) -> None:
        """The small badge: the language just written, or the languages being listened for."""
        changed = (code or "").upper() != self.chip.text()
        self.chip.setText((code or "").upper())
        self._chip_on = bool(code)
        self._sync_parts()
        if changed and self.isVisible():
            self._fit()

    def display(self, text: str, screen, *, meter: bool = False, state: str | None = None,
                anchor: QPoint | None = None, language: str | None = None, hide_after_ms: int = 0,
                after=None) -> None:
        """Show the pill without taking focus; position "off" keeps it hidden.

        With hide_after_ms the pill is temporary: when the time is up it calls
        `after` (for example to go back to the hands-free state) or hides.
        """
        self.label.setText(text)
        self.set_state(state or ("listening" if meter else "info"))
        self._meter_on = meter or self.state in ("working", "done")
        self._sync_parts()
        if not meter:
            self.meter.set_level(0.0)
        self.set_language(language)
        self._hide_timer.stop()
        self._after = after if hide_after_ms else None
        self._screen, self._anchor = screen, anchor
        self._announce(self.state)
        if self.position == "off":
            QWidget.hide(self)
            if hide_after_ms:  # nothing to see, but the message still ends, and the plate follows it
                self._after = after
                self._hide_timer.start(hide_after_ms)
            return
        arriving = not self.isVisible()
        if arriving:
            self._pop.snap(1.0)
            if motion.clock().enabled:
                self._pop.value = 0.0
        self._fit()
        self.show()
        self._show_pop()
        self._last_frame = time.perf_counter()
        if motion.clock().enabled:  # without animation the ribbon still shows the level, but nothing moves by itself
            self._timer.start()
        if hide_after_ms:
            self._hide_timer.start(hide_after_ms)

    def set_text(self, text: str) -> None:
        """Change the words of a pill that is already showing, keeping it the right width and place."""
        if text == self.label.text():
            return
        self.label.setText(text)
        if self.isVisible():
            self._fit()

    def _fit(self) -> None:
        look = designs.active().pill
        if look is not None:
            facts = self.facts()
            width = max(150, min(620, look.width(facts)))
            self.setFixedWidth(width)
            self.setFixedHeight(look.height(facts, width))
        else:
            self.setFixedHeight(48)
            self.layout().activate()
            self.setFixedWidth(max(150, min(620, self.sizeHint().width() + 8)))
        if self._screen is not None:
            self._place(self._screen, self._anchor)

    def _expire(self) -> None:
        after, self._after = self._after, None
        if after is not None:
            after()
        else:
            self.hide()

    def _place(self, screen, anchor: QPoint | None) -> None:
        if anchor is not None and self.position == "caret":
            area = (QGuiApplication.screenAt(anchor) or screen).availableGeometry()
            x = min(max(area.left() + 8, anchor.x() + 14), area.right() - self.width() - 8)
            y = anchor.y() + 12
            if y + self.height() > area.bottom() - 8:  # no room below the caret: go above the line
                y = anchor.y() - self.height() - 30
            self._rest_at(x, max(area.top() + 8, y))
            return
        cursor_screen = QGuiApplication.screenAt(QCursor.pos()) if QGuiApplication.instance() else None
        area = (cursor_screen or screen).availableGeometry()
        top = area.top() + 28 if self.position == "top" else area.bottom() - self.height() - 28
        self._rest_at(area.center().x() - self.width() // 2, top)

    def hideEvent(self, event) -> None:
        self._timer.stop()  # no animation work while nothing is on screen
        self._hide_timer.stop()
        self._after = None
        super().hideEvent(event)


def pretty_key(spec: str) -> str:
    """ "RightCtrl" reads better as "Right Ctrl"; chords such as Ctrl+Alt+D stay as they are."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", spec) if "+" not in spec else spec


def _restyle(widget: QWidget, name: str) -> None:
    """Switch a widget to another named style from the theme (colours live in theme.py only)."""
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def compact_number(value: float) -> str:
    """412, 18.2k, 1.28M: statistics that still fit a small tile."""
    value = float(value)
    if value >= 999_500:
        return f"{value / 1_000_000:.2f}".rstrip("0").rstrip(".") + "M"
    if value >= 10_000:
        return f"{value / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    return f"{value:,.0f}"


class _WhenEnabledButton(GlowButton):
    """A button that is only on screen while it can be used (Cancel, Retry engine)."""

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.setVisible(self.isEnabled())


class _PracticeBox(QPlainTextEdit):
    """A text box that asks for its minimum height and takes whatever room is left.

    A plain text box prefers about 190 px, which pushed the first-run guide below the
    fold of the default window.
    """

    def sizeHint(self):
        hint = super().sizeHint()
        hint.setHeight(max(self.minimumHeight(), 60))
        return hint


def _dialog_meter() -> LevelMeter:
    """The level row of a dialog. Sand keeps its night row in both themes; another design's row wears its colours."""
    return LevelMeter(None if designs.active().appearances else _theme.active())


class _Foot(QWidget):
    """The last line of the window under the first-run guide, drawn by the design in use (Design.paint_foot)."""

    def __init__(self, host):
        super().__init__()
        self.host = host

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        designs.active().paint_foot(painter, QRectF(self.rect()), self.host.facts())
        painter.end()


class _Dialog(QDialog):
    """A dialog whose title bar takes the colour of its page."""

    def showEvent(self, event) -> None:
        super().showEvent(event)
        tint_title_bar(self, _theme.active())


def _card() -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(6)
    return card, layout


class _Stage(QWidget):
    """What the main window stands on. Its three parts are placed by the window, not by a layout,
    because the plate changes its height from page to page and slides there."""

    def __init__(self, arrange):
        super().__init__()
        self._arrange = arrange

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(_theme.active().window))
        painter.end()


def _clear() -> QWidget:
    """A container that paints nothing, so what lies behind it shows through."""
    widget = QWidget()
    widget.setObjectName("clear")
    return widget


class MainWindow(QMainWindow):
    """The hub. The window is the plate, and the dictation key drives it.

    A string runs across the top: it swings where you are. Below it the sand fills the
    window from edge to edge. In the middle of the plate stands the key, in a clearing
    whose edge the sand draws itself; a real Chladni plate is driven at its middle too.
    Under the plate come what the app is doing, the last dictation and a few figures.

    The plate changes its height with the page: tall at home, a ribbon above the history
    and above the first-run guide, and the sand is squeezed or poured out as it does.
    Until the guide is finished the home page shows it in place of the key and the
    figures: the key, the languages and a box to try dictation in.

    That is the sand design. Any other design brings a painted scene (`designs.Scene`) that
    takes the plate's place: at home it is the whole page and the three buttons stand in it;
    above the history and the guide it is a ribbon. The window keeps every word and control
    either way, and tells the scene what there is to say with `facts()`.
    """

    languages_chosen = Signal(list)  # language codes ticked in the first-run guide

    LAST_EMPTY = "Your latest dictation appears here."
    LOCAL = "Nothing leaves this computer."
    STAYS = "Voice and text stay on this computer."  # while a model is fetched from the internet
    # What the first-run guide says about a model this computer's GPU could run, after its name.
    OFFERS = {"cohere": "is the most accurate model this PC can run",
              "cohere_nano": "is the fastest model this PC can run",
              "turbo_gpu": "runs many times faster on the graphics processor of this PC"}
    LAST_LIMIT = 240  # characters shown on the home page; History keeps the full text
    PAGE_WIDTH = 1120  # words keep to this width, in the middle of a very wide window
    RIBBON, GUIDE_RIBBON = 84, 104  # the plate's height above the history, and above the first-run guide
    HORIZON = 9  # the sand comes to rest on a line this far above the plate's lower edge
    GRAINS = 9000

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Whistle")
        self.setWindowIcon(designs.active().icon())
        self.resize(980, 720)
        self.setMinimumSize(820, 600)
        self._onboarding = False
        self._mode = "hold_or_double_tap"
        self._last_words = 0       # in the last dictation, before it was shortened for this page
        self.copied = False        # the last dictation was put on the clipboard, not written into a field
        self.ends = "release"      # how the recording that is on ends: letting go of the key, or a "press"
        self._escape = True        # Escape cancels a dictation
        self.activity = "idle"     # what is happening now; the plate or the scene shows it
        self.scene = None          # the painted home of the design in use; None while the plate is on
        self._seated = False       # the home page's buttons stand in the scene
        self._opened = False       # the sand has drawn the mark, which it does once
        self._hero_waits = False   # the key is kept back while the sand draws the mark
        self._hero_light = motion.Spring(1.0, stiffness=60, damping=16)
        self._plate_height = motion.Spring(0.0, stiffness=150, damping=21)
        self.stage = _Stage(self._arrange)
        self.foot = _Foot(self)  # the design's own last line under the first-run guide
        self.foot.setParent(self.stage)
        self.foot.hide()

        self.nav = StringNav()
        self.nav.setParent(self.stage)
        self.nav_home = self.nav.add_place("Home")
        self.nav_history = self.nav.add_place("History")
        self.nav.add_gap()
        self.settings_button = self.nav.add_tool("Settings")
        self.check_button = self.nav.add_tool("Quick check")
        self.check_button.setToolTip("Test your key, the microphone and writing into a text field.")
        self.voice_button = self.nav.add_tool("Compare models")
        self.voice_button.setToolTip("Read a few sentences and see which speech model hears you best.")
        self.design_button = self.nav.add_tool("Design")
        self.design_button.setToolTip("Choose how Whistle looks.")

        self.plate = Plate(self.GRAINS, framed=False)
        self.plate.setParent(self.stage)
        self.plate.setMinimumHeight(0)
        self.hero = self._hero()

        self.pages = QStackedWidget(self.stage)
        self.pages.addWidget(self._home_page())
        self.pages.addWidget(self._history_page())
        self.nav_home.clicked.connect(lambda: self.pages.setCurrentIndex(0))
        self.nav_history.clicked.connect(lambda: self.pages.setCurrentIndex(1))
        self.nav_home.setChecked(True)
        self._curtain = Curtain(self.pages)  # a page arrives by fading in
        self.pages.currentChanged.connect(self._page_changed)
        self.setCentralWidget(self.stage)
        self.set_onboarding(False)
        self.quitting = False
        self.keycap.moved.connect(lambda _down: self.refresh())
        self.wear_design()

    # ---- what the application calls -----------------------------------------------------

    def show_activity(self, state: str) -> None:
        """What is happening now, drawn by the sand: idle, loading, listening, handsfree, working, done, problem."""
        self.plate.set_state(state)
        self.activity = self.plate.state
        if self.scene is not None:
            self.scene.set_state(self.activity)

    def show_level(self, level: float) -> None:
        """Microphone level, 0..1: how hard the voice shakes the plate."""
        self.plate.set_level(level)
        if self.scene is not None:
            self.scene.set_level(level)

    def show_status(self, text: str) -> None:
        """The app's sentence about now."""
        self.status.setText(text)
        self.refresh()

    def facts(self) -> Facts:
        """What the home page says, for a scene to draw. The controls hold the words."""
        last = self.last_text.text()
        page = "history" if self.pages.currentIndex() != 0 else "guide" if self._onboarding else "home"
        return Facts(
            verb=self.hint_before.text(), key=self.keycap.text(), tail=self.hint_after.text(),
            hint=self.subtitle.text(), status=self.status.text(), line=self._line, fetch=self._fetch_words(),
            last="" if last == self.LAST_EMPTY else last, last_words=self._last_words, copied=self.copied,
            figures=tuple((value.text(), value.caption) for value in self.stat_values.values()),
            privacy_title=self.privacy_title.text().lstrip("● "), privacy=self.privacy.text(),
            local=self.privacy_title.objectName() == "success", mode=self._mode, pressed=self.keycap.pressed,
            ends=self.ends, escape=self._escape, page=page)

    def refresh(self) -> None:
        """Something the home page says has changed: tell the scene, if a design has one on."""
        if self.scene is not None:
            self.scene.refresh()
        self.foot.update()

    def wear_design(self) -> None:
        """Put on the design in use (designs.active()): its scene takes the plate's place, or gives it back."""
        design = designs.active()
        if self.scene is not None:
            self._seat(False)
            self.scene.hide()
            self.scene.setParent(None)
            self.scene.deleteLater()
            self.scene = None
        scene = design.scene(self)
        if scene is not None:
            scene.setParent(self.stage)
            scene.set_state(self.activity)
            scene.show()
            self.scene = scene
        self.plate.setVisible(scene is None)
        self.status.setVisible(scene is None)  # a scene says the sentence itself, in its ribbon too
        self.foot_words.setVisible(scene is None)  # and a design with a scene draws the last line (_Foot)
        self.setWindowIcon(design.icon())
        self.nav.restyle()
        self._follow_theme()
        self._arrange()
        self.refresh()
        self._open_with_the_mark()

    def _seat(self, in_scene: bool) -> None:
        """The home page's buttons stand in the scene while it is the page, and beside the status line otherwise."""
        if in_scene == self._seated:
            return
        self._seated = in_scene
        for button in (self.cancel_button, self.retry_button, self.preview_button):
            shown = not button.isHidden()
            self._now.removeWidget(button)
            if in_scene:
                button.setParent(self.scene)
            else:
                self._now.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
            button.setVisible(shown)
        if self.scene is not None:
            self.scene.seat((self.preview_button, self.cancel_button, self.retry_button) if in_scene else ())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._follow_theme()
        self._arrange()
        self._curtain.sweep()
        self._open_with_the_mark()

    # ---- the plate and what stands on it ------------------------------------------------

    def _hero(self) -> QWidget:
        """The sentence in the middle of the plate: Hold, the key itself, and speak."""
        hero = _clear()
        hero.setParent(self.plate)
        column = QVBoxLayout(hero)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.hint_before = QLabel("Hold")
        self.keycap = KeyCap("Right Ctrl", scale=1.9)
        self.hint_after = QLabel("and speak.")
        for label in (self.hint_before, self.hint_after):
            label.setObjectName("hero")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle = QLabel()
        self.subtitle.setObjectName("muted")
        self.subtitle.setWordWrap(True)
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setFixedWidth(470)
        column.addWidget(self.hint_before, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(4)
        column.addWidget(self.keycap, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(2)
        column.addWidget(self.hint_after, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(8)
        column.addWidget(self.subtitle, 0, Qt.AlignmentFlag.AlignHCenter)
        # The pointer pushes the sand wherever it is on the plate, over these words as well.
        for widget in (hero, *hero.findChildren(QWidget)):
            widget.setMouseTracking(True)
        return hero

    def _hero_wanted(self) -> bool:
        return self.pages.currentIndex() == 0 and not self._onboarding

    def _plate_target(self) -> float:
        """How high the plate should be for the page on show."""
        available = max(0, self.stage.height() - self.nav.height())
        if self.scene is not None:  # the scene is the home page; elsewhere it is a ribbon
            return float(available if self._hero_wanted() else min(self.scene.RIBBON, available))
        if self.pages.currentIndex() != 0:
            return float(min(self.RIBBON, available))
        if self._onboarding:
            return float(min(self.GUIDE_RIBBON, available))
        below = self.home_page.layout().totalHeightForWidth(min(self.stage.width(), self.PAGE_WIDTH))
        least = self.hero.sizeHint().height() + 2 * 46  # the key, its clearing and some sand around that
        return float(max(least, available - below))

    def _arrange(self, animated: bool = False) -> None:
        """Place the string, the plate and the page under it; `animated` slides the plate to its new height."""
        self._seat(self.scene is not None and self._hero_wanted())
        if animated and self.scene is None and motion.clock().enabled and self.isVisible():
            self._plate_height.target = self._plate_target()
            motion.clock().add(self._slide)
        else:
            self._plate_height.snap(self._plate_target())
        self._place()

    def _slide(self, seconds: float) -> bool:
        moving = self._plate_height.step(seconds)
        self._place()
        return moving

    def _place(self) -> None:
        width, height, top = self.stage.width(), self.stage.height(), self.nav.height()
        plate = max(0, min(round(self._plate_height.value), height - top))
        self.nav.setGeometry(0, 0, width, top)
        (self.scene or self.plate).setGeometry(0, top, width, plate)
        guide = self.scene is not None and self._onboarding and self.pages.currentIndex() == 0
        foot = min(designs.active().FOOT if guide else 0, max(0, height - top - plate))
        self.foot.setGeometry(0, height - foot, width, foot)
        self.foot.setVisible(foot > 0)
        self.pages.setGeometry(0, top + plate, width, max(0, height - top - plate - foot))
        if self.scene is None:
            self._clear_the_way()

    def _clear_the_way(self, animated: bool = False) -> None:
        """Tell the plate where words stand on it, so that the sand keeps away and draws their edge."""
        plate = self.plate
        # Along the lower edge the sand comes to rest on one line: the horizon above the words below.
        clearings = [(QRectF(-90, plate.height() - self.HORIZON, plate.width() + 180, 90), 0.0)]
        shown = self._hero_wanted() and not self._hero_waits
        if shown:
            size = self.hero.sizeHint()
            self.hero.setGeometry((plate.width() - size.width()) // 2, (plate.height() - size.height()) // 2 - 3,
                                  size.width(), size.height())
            box = QRectF(self.hero.geometry()).adjusted(-54, -26, 54, 26)
            clearings.append((box, min(box.height() / 2, 150.0)))
        self.hero.setVisible(shown)
        plate.set_clearings(clearings, animated)

    def _open_with_the_mark(self) -> None:
        """Once, the first time the key is on show: the sand draws the mark, lets go, and makes room for the key.

        That is when the window first opens, or when the first-run guide is finished. The speech
        model may still be loading; anything else the plate has to show comes first, and then
        there is no mark."""
        if self._opened or self.scene is not None or not self.isVisible() or not self._hero_wanted():
            return
        self._opened = True
        if not motion.clock().enabled or self.plate.state not in ("idle", "loading"):
            return
        self._hero_waits = True
        self._clear_the_way()
        self.plate.mark_done = self._bring_the_hero
        if not self.plate.show_mark(brand.sand_points(int(self.GRAINS * 0.55))[0] / 64.0, side=0.82):
            self.plate.mark_done = None
            self._bring_the_hero()

    def _bring_the_hero(self) -> None:
        self._hero_waits = False
        self._clear_the_way(animated=True)
        if not self.hero.isVisible() or not motion.clock().enabled:
            return
        effect = QGraphicsOpacityEffect(self.hero)
        effect.setOpacity(0.0)
        self.hero.setGraphicsEffect(effect)
        self._hero_light.snap(0.0)
        self._hero_light.target = 1.0
        motion.clock().add(self._light_the_hero)

    def _light_the_hero(self, seconds: float) -> bool:
        moving = self._hero_light.step(seconds)
        effect = self.hero.graphicsEffect()
        if effect is None:
            return False
        if not moving:
            self.hero.setGraphicsEffect(None)  # fully there: nothing stands between the key and the screen
            return False
        effect.setOpacity(min(1.0, max(0.0, self._hero_light.value)))
        return True

    def _page_changed(self, _index: int) -> None:
        self._curtain.sweep()
        self._arrange(animated=True)
        self.refresh()

    def _follow_theme(self) -> None:
        palette = _theme.active()
        self.plate.set_day(palette.name == "light", palette.window)
        tint_title_bar(self, palette)
        self.stage.update()
        if self.scene is not None:
            self.scene.update()

    # ---- the home page ------------------------------------------------------------------

    def _home_page(self) -> QWidget:
        page = _clear()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 8, 36, 14)
        layout.setSpacing(12)

        # Two plain widgets, one shown at a time. A stacked widget would stay as tall
        # as the hidden guide and make the everyday page scroll for nothing.
        self.welcome = self._welcome_guide()
        layout.addWidget(self.welcome)

        now = self._now = QHBoxLayout()
        now.setSpacing(10)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.status = QLabel("Preparing speech engine…")
        self.status.setObjectName("heading")
        self.status.setWordWrap(True)
        self.shortcut = OneLine("muted")
        self._line = ""  # the languages and the model in use (apply_settings)
        self._local = True  # no online AI service is set up
        words.addWidget(self.status)
        words.addWidget(self.shortcut)
        now.addLayout(words, 1)
        self.cancel_button = _WhenEnabledButton("Cancel")
        self.retry_button = _WhenEnabledButton("Retry engine")
        self.preview_button = GlowButton("Test microphone")
        self.preview_button.setObjectName("primary")
        self.preview_button.setProperty("sign", "mic")  # a pictogram of designs/marks.py for a design that draws one
        for button in (self.cancel_button, self.retry_button, self.preview_button):
            now.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(now)

        self.usual = _clear()
        usual = QHBoxLayout(self.usual)
        usual.setContentsMargins(0, 4, 0, 0)
        usual.setSpacing(28)
        last = QVBoxLayout()
        last.setSpacing(3)
        last.addWidget(_section("Last dictation"))
        self.last_text = QLabel(self.LAST_EMPTY)
        self.last_text.setObjectName("muted")
        self.last_text.setWordWrap(True)
        self.last_text.setTextFormat(Qt.TextFormat.PlainText)  # dictated text is never markup
        self.last_text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.last_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        last.addWidget(self.last_text)
        last.addStretch(1)
        usual.addLayout(last, 1)
        # Figures to glance at, set as part of a line: numbers only, never text.
        figures = QGridLayout()
        figures.setContentsMargins(0, 0, 0, 0)
        figures.setHorizontalSpacing(26)
        figures.setVerticalSpacing(2)
        self.stat_values: dict[str, StatNumber] = {}
        for index, (key, caption) in enumerate((("today", "words today"), ("total", "words so far"),
                                                ("wpm", "words a minute"), ("saved", "minutes saved"))):
            value = StatNumber(caption, compact_number, inline=True)
            self.stat_values[key] = value
            figures.addWidget(value, index // 2, index % 2, Qt.AlignmentFlag.AlignLeft)
        column = QVBoxLayout()
        column.addLayout(figures)
        column.addStretch(1)
        usual.addLayout(column)
        layout.addWidget(self.usual)

        self.foot_words = _clear()
        foot = QHBoxLayout(self.foot_words)
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(8)
        self.privacy_title = QLabel("● On this PC")
        self.privacy_title.setObjectName("success")
        self.privacy = QLabel(self.LOCAL)
        self.privacy.setObjectName("faint")
        for label in (self.privacy_title, self.privacy):
            label.setTextFormat(Qt.TextFormat.PlainText)
            foot.addWidget(label)
        foot.addStretch(1)
        note = QLabel("Closing this window keeps dictation in the tray. Use the tray menu to quit.")
        note.setObjectName("faint")
        foot.addWidget(note)
        layout.addWidget(self.foot_words)
        layout.addStretch(1)  # a tall window leaves room below; the words keep their shape

        # In a very wide window the words stay this wide, in the middle: lines of text
        # would get too long to read. The plate above them still runs from edge to edge.
        page.setMaximumWidth(self.PAGE_WIDTH)
        self.home_page = page
        holder = _clear()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addStretch(1)
        row.addWidget(page, 10000)
        row.addStretch(1)
        area = QScrollArea()  # a small window scrolls what is under the plate; nothing is squashed or cut off
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(holder)
        return area

    def _welcome_guide(self) -> QFrame:
        from .language import LANGUAGE_NAMES

        guide = QFrame()
        guide.setObjectName("guide")
        layout = QVBoxLayout(guide)
        layout.setContentsMargins(0, 4, 0, 6)
        layout.setSpacing(10)
        heading = QLabel("Three things and you are set")
        heading.setObjectName("display")
        layout.addWidget(heading)

        def step(number: int, text: str) -> QHBoxLayout:
            row = QHBoxLayout()
            row.setSpacing(10)
            badge = QLabel(str(number))
            badge.setObjectName("step")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(badge)
            label = QLabel(text)
            label.setWordWrap(True)
            row.addWidget(label, 1)
            return row

        key_row = step(1, "This is your dictation key. Hold it and speak; let go and the words are written.")
        self.welcome_key = KeyCap("Right Ctrl")
        self.welcome_change = GlowButton("Change…")
        key_row.insertWidget(1, self.welcome_key)
        key_row.addWidget(self.welcome_change)
        layout.addLayout(key_row)

        layout.addLayout(step(2, "Tick every language you dictate in. With several, just speak: "
                                 "each dictation is written in the language you used."))
        grid = QGridLayout()
        grid.setContentsMargins(32, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        self.welcome_languages: dict[str, QCheckBox] = {}
        for index, (code, name) in enumerate(LANGUAGE_NAMES.items()):
            box = Tick(name)
            box.clicked.connect(self._welcome_languages_clicked)
            self.welcome_languages[code] = box
            grid.addWidget(box, index // 4, index % 4)
        layout.addLayout(grid)

        layout.addLayout(step(3, "Try it: click in the box, hold your key and say a sentence."))
        self.practice = _PracticeBox()
        self.practice.setPlaceholderText("Your words appear here. It works the same in any other application.")
        self.practice.setMinimumHeight(84)
        layout.addWidget(self.practice, 1)
        # Shown only when this computer could run a better model than the one in use (show_offer).
        # It then takes the place of the quick-check button, which the string has as well, so the
        # guide still fits the window without scrolling.
        self.offer = QFrame()
        self.offer.setObjectName("offer")
        offer_row = QHBoxLayout(self.offer)
        offer_row.setContentsMargins(14, 4, 4, 4)
        offer_row.setSpacing(12)
        self.offer_text = QLabel()
        self.offer_text.setWordWrap(True)
        self.offer_button = GlowButton("Download…")
        offer_row.addWidget(self.offer_text, 1)
        offer_row.addWidget(self.offer_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.offered_model: str | None = None
        self.fetching: str | None = None  # the model being downloaded now (show_fetch)
        self._fetch_percent = 0
        self.offer.setVisible(False)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.welcome_check = GlowButton("Run a quick check…")
        self.welcome_done = GlowButton("Done")
        self.welcome_done.setObjectName("primary")
        self.welcome_done.setProperty("sign", "check")
        buttons.addWidget(self.welcome_check)
        buttons.addWidget(self.offer, 1)
        buttons.addStretch()
        buttons.addWidget(self.welcome_done, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(buttons)
        self.welcome_check.clicked.connect(lambda: self.check_button.click())
        self.welcome_change.clicked.connect(lambda: self.settings_button.click())
        return guide

    def _welcome_languages_clicked(self) -> None:
        chosen = [code for code, box in self.welcome_languages.items() if box.isChecked()]
        if not chosen:  # at least one language: put the tick back
            self.sender().setChecked(True)
            return
        self.languages_chosen.emit(chosen)

    def show_offer(self, model_id: str | None) -> None:
        """Offer the better model this computer could run, in the first-run guide; None takes it away."""
        self.offered_model = model_id
        self._say_offer()

    def show_fetch(self, model_id: str | None, percent: int = 0) -> None:
        """A model is being downloaded: say so, with how far it is, in the first-run guide (where
        the button stops it) and beside the model in use on every page. None when it has ended."""
        if (model_id, percent) == (self.fetching, self._fetch_percent):
            return
        self.fetching, self._fetch_percent = model_id, percent
        self._say_offer()
        self._say_line()
        self.refresh()

    def _say_offer(self) -> None:
        """The one line of the first-run guide about a better model: its download, or the offer."""
        model_id = self.fetching or self.offered_model
        if model_id:
            spec = models.get(model_id)
            name = spec.label.split(" · ")[0]
            self.offer.setToolTip(f"{spec.summary} {spec.languages}.")
            if self.fetching:
                self.offer_text.setText(f"Downloading {name}: {self._fetch_percent} % of "
                                        f"{spec.size_mb / 1000:.1f} GB. Dictation works meanwhile.")
                self.offer_button.setText("Stop")
            else:
                self.offer_text.setText(
                    f"{name} {self.OFFERS.get(model_id, 'runs on the graphics processor of this PC')}.")
                self.offer_button.setText(f"Download {spec.size_mb / 1000:.1f} GB…")
        if self.offer.isHidden() == bool(model_id):
            self.offer.setVisible(bool(model_id))
            self._fit_guide()

    def _fetch_words(self) -> str:
        """A model that is on its way, and how far it is; "" when none is. The number comes
        first: it is what stays when a narrow window cuts the line short."""
        if not self.fetching:
            return ""
        name = models.get(self.fetching).label.split(" · ")[0]
        return f"{self._fetch_percent} % of {name} downloaded"

    def _say_line(self) -> None:
        """The languages and the model in use; a model that is on its way takes the place of the
        model in use. While one is, the sentence about what leaves this computer says exactly
        what stays."""
        fetch = self._fetch_words()
        separator = "   ·   "
        self.shortcut.setText(self._line.partition(separator)[0] + separator + fetch if fetch else self._line)
        if self._local:
            self.privacy.setText(self.STAYS if fetch else self.LOCAL)

    def _fit_guide(self) -> None:
        """The guide fits the default window without scrolling, with the offer as well."""
        self.welcome_check.setVisible(not (self.offered_model or self.fetching))

    def set_onboarding(self, active: bool) -> None:
        """Show the first-run guide in place of the key and the figures, or put those back."""
        changed = bool(active) != self._onboarding
        self._onboarding = bool(active)
        self.welcome.setVisible(self._onboarding)
        self.usual.setVisible(not self._onboarding)
        self._fit_guide()
        # The guide needs the room the plate has on other days. When the guide is finished and the
        # sand has yet to draw the mark, the plate is at its full height at once, for the mark.
        first = changed and not self._onboarding and not self._opened and self.isVisible()
        self._arrange(animated=changed and not first)
        self.refresh()
        self._open_with_the_mark()

    @property
    def onboarding(self) -> bool:
        return self._onboarding

    # ---- the history page ---------------------------------------------------------------

    def _history_page(self) -> QWidget:
        page = _clear()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 10, 36, 22)
        layout.setSpacing(12)
        title = QLabel("History")
        title.setObjectName("title")
        layout.addWidget(title)
        layout.addWidget(_note("Recent dictations stay in memory until you quit, unless you choose to save "
                               "their text in Settings. Select one to copy it or run it through another model."))
        self.history_list = HistoryList()
        layout.addWidget(self.history_list, 1)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText("Select a dictation to see its text.")
        self.transcript.setMaximumHeight(150)
        layout.addWidget(self.transcript)
        self.details = QLabel("")
        self.details.setObjectName("faint")
        self.details.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.details)
        footer = QHBoxLayout()
        self.copy_button = GlowButton("Copy transcript")
        self.delete_button = GlowButton("Delete")
        self.clear_button = GlowButton("Clear all")
        self.rerun_model = Choice()
        self.rerun_model.setMinimumWidth(200)
        self.rerun_model.setPlaceholderText("No speech model installed")  # shown while the list is empty
        self.rerun_button = GlowButton("Re-transcribe")
        for widget in (self.copy_button, self.delete_button, self.clear_button):
            footer.addWidget(widget)
        footer.addStretch()
        footer.addWidget(self.rerun_model)
        footer.addWidget(self.rerun_button)
        layout.addLayout(footer)
        page.setMaximumWidth(self.PAGE_WIDTH)
        holder = _clear()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addStretch(1)
        row.addWidget(page, 10000)
        row.addStretch(1)
        return holder

    def show_last(self, text: str) -> None:
        """The home page shows what was last dictated, not whichever history row is selected."""
        text = " ".join(text.split())
        self._last_words = len(text.split())
        if len(text) > self.LAST_LIMIT:
            text = text[:self.LAST_LIMIT].rsplit(" ", 1)[0] + "…"
        self.last_text.setText(text or self.LAST_EMPTY)
        _restyle(self.last_text, "" if text else "muted")
        self._arrange()  # more or fewer lines of text: the plate takes what is left
        self.refresh()

    def closeEvent(self, event) -> None:
        if self.quitting:
            event.accept()
        else:
            self.hide()
            event.ignore()

    def apply_settings(self, settings: Settings) -> None:
        from .language import LANGUAGE_NAMES

        self.keycap.setText(pretty_key(settings.hotkey))
        self.welcome_key.setText(pretty_key(settings.hotkey))
        self.history_list.empty_text = (
            f"Nothing dictated yet.\n{'Press' if settings.shortcut_mode == 'toggle' else 'Hold'} "
            f"{pretty_key(settings.hotkey)} and speak: what you say is listed here, newest first.")
        self.history_list.viewport().update()
        chosen = settings.spoken_languages if settings.language is None else [settings.language]
        for code, box in self.welcome_languages.items():
            box.setChecked(code in chosen)
        mode = self._mode = settings.shortcut_mode
        self._escape = settings.cancel_with_escape
        self.hint_before.setText("Press" if mode == "toggle" else "Hold")
        self.hint_after.setText("and speak.")
        self.subtitle.setText({
            "hold_or_double_tap": "Let go and your words are written where the cursor is.\n"
                                  "Double-tap for hands-free. Escape cancels.",
            "hold_or_toggle": "Let go to finish, or tap once to keep recording until the next press.\n"
                              "Escape cancels.",
            "toggle": "Press again to finish. Escape cancels.",
            "push_to_talk": "Let go and your words are written where the cursor is. Escape cancels.",
        }[mode])
        spoken = settings.spoken_languages if settings.language is None else [settings.language]
        languages = " + ".join(LANGUAGE_NAMES.get(code, code) for code in spoken)
        self._line = f"{languages}   ·   {models.get(settings.recognizer).label}"
        local = self._local = settings.ai_cleanup == "off" or self._is_local(settings.ai_base_url)
        self.privacy_title.setText("● On this PC" if local else "● AI clean-up is online")
        _restyle(self.privacy_title, "success" if local else "warning")
        if not local:
            self.privacy.setText("Transcript text, never audio, is sent to your AI service.")
        self._say_line()
        self._follow_theme()
        self._arrange()  # another key or sentence: the clearing follows the words
        self.refresh()

    @staticmethod
    def _is_local(url: str) -> bool:
        from .postprocess import is_local_url

        return is_local_url(url)

    def show_stats(self, summary: dict) -> None:
        """Fill the four figures from Stats.summary(); numbers only, never text."""
        for key, name in (("today", "words_today"), ("total", "words_total"), ("wpm", "wpm"),
                          ("saved", "minutes_saved")):
            self.stat_values[key].set_number(summary.get(name, 0))
        self.refresh()

    def show_history(self, entries, selected_id: str | None = None) -> None:
        """Fill the list newest first; selection drives the transcript pane."""
        self.history_list.blockSignals(True)
        self.history_list.clear()
        today = time.strftime("%Y-%m-%d")
        for entry in entries:
            created = time.localtime(entry.created)
            stamp = time.strftime("%H:%M", created)
            # A dictation kept from an earlier day shows its date; the tooltip has both.
            when = stamp if time.strftime("%Y-%m-%d", created) == today else time.strftime("%d %b", created).lstrip("0")
            label = models.CATALOG[entry.model].label if entry.model in models.CATALOG else entry.model
            preview = " ".join(entry.text.split())
            meta = label
            if entry.audio_seconds > 0:
                meta += f"   {entry.audio_seconds:.0f} s spoken, written in {entry.processing_seconds:.1f} s"
            note = f"{entry.note}  ·  " if entry.note else ""
            shown = preview if len(preview) <= 110 else preview[:107] + "…"
            item = QListWidgetItem(f"{stamp}   {note}{shown or '(no speech)'}")  # what a screen reader reads
            item.setToolTip(f"{time.strftime('%d %b %Y, %H:%M', created).lstrip('0')}   {label}")
            item.setData(Qt.ItemDataRole.UserRole, entry.id)
            item.setData(HistoryRows.DETAILS, {
                "when": when, "text": preview or "No speech was heard", "spoken": bool(preview), "meta": meta,
                "note": entry.note, "alert": entry.note == "not inserted"})
            self.history_list.addItem(item)
            if entry.id == selected_id:
                self.history_list.setCurrentItem(item)
        self.history_list.blockSignals(False)

    def selected_history_id(self) -> str | None:
        item = self.history_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None


def _section(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("eyebrow")
    return label


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


def _lines(edit: QPlainTextEdit) -> list[str]:
    return list(dict.fromkeys(line.strip() for line in edit.toPlainText().splitlines() if line.strip()))


def _combo(options, current) -> QComboBox:
    combo = Choice()
    for label, value in options:
        combo.addItem(label, value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


# Spoken prompts for the voice check. No digits: the scorer counts "30" against
# "thirty" as an error, which would measure formatting instead of recognition.
VOICE_PROMPTS = (
    "Please send the updated proposal to the whole team before the meeting.",
    "I checked the server logs and the error appears only after the latest update.",
    "Could you move our call to Thursday afternoon and invite the design team?",
    "The customer asked for a short summary of the changes and the next steps.",
    "Let me know if the shared folder is missing any of the signed documents.",
)
VOICE_PROMPTS_DE = (
    "Bitte schicken Sie den aktualisierten Vorschlag vor der Besprechung an das ganze Team.",
    "Ich habe die Protokolle geprüft, und der Fehler tritt erst nach dem letzten Update auf.",
    "Können wir unseren Termin auf Donnerstagnachmittag verschieben und die Kollegen einladen?",
    "Der Kunde wünscht eine kurze Zusammenfassung der Änderungen und der nächsten Schritte.",
    "Geben Sie mir Bescheid, falls im gemeinsamen Ordner unterschriebene Unterlagen fehlen.",
)


def voice_prompts(settings: Settings) -> tuple[str, ...]:
    """Sentences to read for the voice check, in the languages this person dictates in.

    German only: the German sentences. German and English: three of each, in turn, so
    the comparison also shows whether a model keeps the two languages apart.
    """
    spoken = settings.spoken_languages if settings.language is None else [settings.language]
    if "de" not in spoken:
        return VOICE_PROMPTS
    if "en" not in spoken:
        return VOICE_PROMPTS_DE
    return tuple(sentence for pair in zip(VOICE_PROMPTS[:3], VOICE_PROMPTS_DE[:3], strict=True) for sentence in pair)


class VoiceCheckDialog(_Dialog):
    """Record a few sentences, run every installed model on them, compare the errors.

    Recordings stay in memory and are discarded when the dialog closes. Each model
    runs in its own short-lived worker (SideRunner), never the dictation worker.
    Scores use the raw recognizer text, before any clean-up.
    """

    def __init__(self, root: Path, settings: Settings, parent=None, *, recorder_factory=None,
                 runner=None, prompts=None):
        super().__init__(parent)
        from .audio import MicrophoneRecorder
        from .sidecar import SideRunner

        self.root, self.settings, self.prompts = root, settings, prompts or voice_prompts(settings)
        self.recorder_factory = recorder_factory or MicrophoneRecorder
        self.runner = runner or SideRunner(root)
        self.runner.on_job_done = self._model_done
        self.recorder = None
        self.recordings: list = []
        self.rows: list[dict] = []
        self.chosen_model: str | None = None
        self.setWindowTitle("Compare models")
        self.resize(780, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(12)
        title = QLabel("Which model understands you best?")
        title.setObjectName("display")
        layout.addWidget(title)
        layout.addWidget(_note("Read each sentence aloud in your normal voice, with the microphone you "
                               "dictate with. The recordings stay in memory and are deleted when this "
                               "window closes. Every downloaded model then transcribes them."))
        self.progress = QLabel()
        self.progress.setObjectName("eyebrow")
        layout.addWidget(self.progress)
        self.prompt = QLabel()
        self.prompt.setWordWrap(True)
        self.prompt.setObjectName("prompt")
        layout.addWidget(self.prompt)
        controls = QHBoxLayout()
        self.meter = _dialog_meter()
        self.record_button = GlowButton("Record")
        self.record_button.setObjectName("primary")
        self.record_button.setProperty("sign", "mic")
        self.redo_button = GlowButton("Record previous again")
        self.compare_button = GlowButton("Compare models")
        controls.addWidget(self.meter)
        for button in (self.record_button, self.redo_button, self.compare_button):
            controls.addWidget(button)
        controls.addStretch()
        layout.addLayout(controls)
        self.status = _note("")
        layout.addWidget(self.status)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Model", "Words wrong", "Error rate", "Sec / sentence",
                                              "Load (s)"])
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the row is the selection; no cell outline
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox()
        buttons.addButton(GlowButton("Close"), QDialogButtonBox.ButtonRole.RejectRole)
        self.use_button = GlowButton("Use selected model")
        self.use_button.setObjectName("primary")
        self.use_button.setProperty("sign", "check")
        buttons.addButton(self.use_button, QDialogButtonBox.ButtonRole.AcceptRole)
        self.use_button.setEnabled(False)
        buttons.rejected.connect(self.reject)
        self.use_button.clicked.connect(self._use_selected)
        layout.addWidget(buttons)
        self.record_button.clicked.connect(self.toggle_recording)
        self.redo_button.clicked.connect(self.redo_previous)
        self.compare_button.clicked.connect(self.compare)
        self.table.itemSelectionChanged.connect(
            lambda: self.use_button.setEnabled(bool(self.table.selectedItems()) and not self.runner.busy))
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._show_prompt()

    def _show_prompt(self) -> None:
        done = len(self.recordings)
        total = len(self.prompts)
        recording = self.recorder is not None
        if done < total:
            self.progress.setText(f"Sentence {done + 1} of {total}")
            self.prompt.setText(self.prompts[done])
        else:
            self.progress.setText("All sentences recorded")
            self.prompt.setText("Compare the models, then pick the one that made the fewest mistakes.")
        self.record_button.setText("Stop" if recording else "Record")
        self.record_button.setEnabled(recording or (done < total and not self.runner.busy))
        self.redo_button.setEnabled(bool(self.recordings) and not recording and not self.runner.busy)
        self.compare_button.setEnabled(done >= 2 and not recording and not self.runner.busy)

    def toggle_recording(self) -> None:
        if self.recorder is None:
            try:
                self.recorder = self.recorder_factory(device=self.settings.microphone, max_seconds=30)
                self.recorder.start()
                self.status.setText("Listening… click Stop when you finish the sentence.")
            except Exception as exc:
                self._close_recorder()
                self.status.setText(f"Could not start the microphone: {exc}")
        else:
            recorder, self.recorder = self.recorder, None
            try:
                captured = recorder.stop()
            except Exception as exc:
                self.status.setText(f"Recording failed: {exc}")
                captured = None
            if captured is not None and captured.duration >= 0.5:
                self.recordings.append(captured)
                self.status.setText("")
            elif captured is not None:
                self.status.setText("That was too short. Record the sentence again.")
        self._show_prompt()

    def redo_previous(self) -> None:
        if self.recordings and self.recorder is None:
            self.recordings.pop()
            self._show_prompt()

    def compare(self) -> None:
        installed = [spec.id for spec in models.CATALOG.values() if models.installed(self.root, spec.id)]
        if not installed:
            self.status.setText("Download at least one model in Settings → Models first.")
            return
        self.rows = []
        self.table.setRowCount(0)
        settings = replace(self.settings, translate_to_english=False)
        recordings = [(str(index), audio) for index, audio in enumerate(self.recordings)]
        for model_id in installed:
            self.runner.run(model_id, recordings, settings)
        self.status.setText(f"Comparing {len(installed)} model(s)… loading each takes a few seconds.")
        self._show_prompt()

    def _model_done(self, job, error: str | None) -> None:
        from .evaluation import score_words

        spec = models.get(job.model)
        if error:
            self.rows.append({"model": job.model, "label": spec.label, "error": error})
        else:
            totals = [0, 0]
            seconds = []
            for tag, message in job.results.items():
                errors = score_words(self.prompts[int(tag)], message.get("raw_text", message["text"]))
                totals[0] += errors.errors
                totals[1] += errors.reference_words
                seconds.append(message["seconds"])
            self.rows.append({"model": job.model, "label": spec.label, "errors": totals[0],
                              "words": totals[1], "rate": totals[0] / max(1, totals[1]),
                              "seconds": sum(seconds) / max(1, len(seconds)),
                              "load": job.load_seconds or 0.0})
        self._fill_table()
        if not self.runner.busy:
            failed = "".join(f" {row['label']} could not run: {row['error']}" for row in self.rows if "error" in row)
            self.status.setText("Done. Fewer words wrong is better; results differ a little from day to day, "
                                "so check again after you change the microphone or the room." + failed)
        self._show_prompt()

    def _fill_table(self) -> None:
        ordered = sorted(self.rows, key=lambda row: (row.get("rate", 2.0), row.get("seconds", 1e9)))
        self.table.setRowCount(len(ordered))
        for index, row in enumerate(ordered):
            if "error" in row:
                values = [row["label"], "failed", "", "", ""]
            else:
                values = [row["label"], f"{row['errors']} of {row['words']}", f"{row['rate']:.1%}",
                          f"{row['seconds']:.2f}", f"{row['load']:.1f}"]
            best = index == 0 and "error" not in row and not self.runner.busy
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, row["model"])
                item.setTextAlignment((Qt.AlignmentFlag.AlignRight if column else Qt.AlignmentFlag.AlignLeft)
                                      | Qt.AlignmentFlag.AlignVCenter)
                if "error" in row:
                    item.setForeground(QColor(_theme.active().danger if column == 1 else _theme.active().muted))
                    item.setToolTip(row["error"])
                elif best:  # the one that made the fewest mistakes, once every model has answered
                    font = item.font()
                    font.setWeight(QFont.Weight.DemiBold)
                    item.setFont(font)
                    if column == 0:
                        item.setForeground(QColor(_theme.active().accent))
                        item.setToolTip("Fewest words wrong in this comparison.")
                self.table.setItem(index, column, item)
        if ordered and not self.runner.busy and not self.table.selectedItems() and "error" not in ordered[0]:
            self.table.selectRow(0)  # the best one is ready to be used; any other row can be picked

    def _use_selected(self) -> None:
        items = self.table.selectedItems()
        if items and not self.runner.busy:
            self.chosen_model = items[0].data(Qt.ItemDataRole.UserRole)
            self.accept()

    def _tick(self) -> None:
        self.runner.poll()
        if self.recorder is not None:
            self.meter.set_level(self.recorder.level)

    def _close_recorder(self) -> None:
        recorder, self.recorder = self.recorder, None
        if recorder is not None:
            try:
                recorder.close()
            except Exception:
                pass

    def done(self, result: int) -> None:
        self.timer.stop()
        self.runner.cancel()
        self._close_recorder()
        self.recordings = []
        super().done(result)


def download_command(root: Path, model_id: str) -> tuple[str, list[str]]:
    """Run this app's own downloader in a child process (cancellable, network-enabled)."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--root", str(root), "--download", model_id]
    return sys.executable, ["-m", "whistle", "--root", str(root), "--download", model_id]


class ModelFetch(QObject):
    """One model download at a time, in a child process that runs this app's own downloader.

    The controller owns one for the whole run: its download goes on while Settings is closed,
    and the Models tab shows that download instead of starting a second one into the same
    folder. A Models tab that is given none makes its own."""

    finished = Signal(str, bool, str)  # the model, whether it is installed now, what went wrong
    stopped = Signal(str)              # the model whose download the user stopped

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = root
        self.model: str | None = None
        self._process = None

    def start(self, model_id: str) -> bool:
        """Start fetching `model_id`; False while another download runs."""
        if self.model is not None:
            return False
        program, arguments = download_command(self.root, model_id)
        process = QProcess(self)
        process.finished.connect(lambda code, _status, process=process: self._finished(process, code))
        self._process, self.model = process, model_id
        process.start(program, arguments)
        return True

    def percent(self) -> int:
        """How much of the running download is on disk; never 100 before it is verified."""
        if self.model is None:
            return 0
        total = max(1, models.get(self.model).size_bytes)
        return min(99, int(100 * models.downloaded_bytes(self.root, self.model) / total))

    def stop(self) -> None:
        """The user stops the download. What is on disk stays, and a later download goes on from it."""
        model_id = self._end()
        if model_id:
            self.stopped.emit(model_id)

    def close(self) -> None:
        """The app quits: end the child process and tell nobody."""
        self._end()

    def _end(self) -> str | None:
        process, self._process = self._process, None
        model_id, self.model = self.model, None
        if process is not None:
            process.finished.disconnect()
            process.kill()
            process.waitForFinished(3000)
            process.deleteLater()
        return model_id

    def _finished(self, process, code: int) -> None:
        if process is not self._process:
            return  # ended by stop() or close() a moment ago
        model_id = self.model
        try:
            output = bytes(process.readAllStandardError()).decode(errors="replace")
        except RuntimeError:  # Qt has deleted the process already: the app is closing
            output = ""
        self._process, self.model = None, None
        process.deleteLater()
        ok = code == 0 and models.installed(self.root, model_id)
        last = output.strip().splitlines()[-1:] or ["the download did not complete"]
        self.finished.emit(model_id, ok, "" if ok else last[0])


class ModelsPanel(QWidget):
    """Catalog with install status, download progress, removal of unused models and a way to
    choose one. `selected` is the model running now; `chosen` is the one Settings will save.
    `fetch` is the app's own downloader, when there is one: its download is shown here."""

    use_requested = Signal(str)  # "Use this model" on a card
    changed = Signal(str)        # a download finished or a model was removed

    def __init__(self, root: Path, selected: str, parent=None, fetch: ModelFetch | None = None):
        super().__init__(parent)
        self.root = root
        self.selected = selected
        self.chosen = selected
        self.shared = fetch is not None  # the app's downloader: it goes on when Settings closes
        self.fetch = fetch if fetch is not None else ModelFetch(root, self)
        self.fetch.finished.connect(self._finished)
        self.fetch.stopped.connect(self._stopped)
        self.rows: dict[str, dict] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for spec in models.CATALOG.values():
            card = QFrame()
            card.setObjectName("card")
            grid = QGridLayout(card)
            grid.setContentsMargins(0, 12, 0, 14)
            title = QLabel(f"<b>{spec.label}</b>")
            best = QLabel("Best for this PC")
            best.setObjectName("badge")
            best.setVisible(False)
            details = _note(f"{spec.summary} {spec.languages} · {spec.size_mb:,} MB · {spec.license}")
            status = QLabel()
            use = GlowButton("Use this model")
            download = GlowButton("Download")
            remove = GlowButton("Remove")
            use.clicked.connect(lambda _=False, model_id=spec.id: self.use_requested.emit(model_id))
            download.clicked.connect(lambda _=False, model_id=spec.id: self.start_download(model_id))
            remove.clicked.connect(lambda _=False, model_id=spec.id: self.remove(model_id))
            heading = QHBoxLayout()
            heading.setSpacing(10)
            heading.addWidget(title)
            heading.addWidget(best)
            heading.addStretch()
            heading.addWidget(status)
            grid.addLayout(heading, 0, 0, 1, 2)
            grid.addWidget(details, 1, 0, 1, 2)
            buttons = QHBoxLayout()
            buttons.addStretch()
            buttons.addWidget(use)
            buttons.addWidget(download)
            buttons.addWidget(remove)
            grid.addLayout(buttons, 2, 0, 1, 2)
            layout.addWidget(card)
            self.rows[spec.id] = {"status": status, "download": download, "remove": remove, "use": use,
                                  "best": best}
        self.error = _note("")
        layout.addWidget(self.error)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)
        self.refresh()
        if not models.gpus_known() or self.downloading is not None:
            # The cards learn what this computer's GPU can run as soon as it is known, and follow
            # a download that was already running when Settings opened.
            self.timer.start()

    @property
    def downloading(self) -> str | None:
        return self.fetch.model

    def detach(self) -> None:
        """Settings closes: the app's downloader stops telling this panel."""
        self.timer.stop()
        for signal, slot in ((self.fetch.finished, self._finished), (self.fetch.stopped, self._stopped)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass  # not connected any more

    def installed(self, model_id: str) -> bool:
        return models.installed(self.root, model_id)

    def refresh(self) -> None:
        busy = self.downloading is not None
        if not busy and models.gpus_known():
            self.timer.stop()
        best = models.best_here()
        for model_id, row in self.rows.items():
            spec = models.get(model_id)
            row["best"].setVisible(model_id == best)
            if model_id == self.downloading:
                row["status"].setText(f"Downloading… {self.fetch.percent()}%")
                _restyle(row["status"], "")
                row["download"].setText("Cancel")
                row["download"].setVisible(True)
                row["download"].setEnabled(True)
                row["remove"].setVisible(False)
                row["use"].setVisible(False)
                continue
            present = self.installed(model_id)
            # A download that was stopped, or one that failed: it can go on, or be taken away.
            partial = not present and bool(spec.folder) and models.downloaded_bytes(self.root, model_id) > 0
            runs_here = models.known_usable(model_id) is not False
            if not runs_here:
                state, style = "Needs a graphics processor this PC does not have", "warning"
            elif partial:
                state, style = "Partly downloaded", "muted"
            elif not present:
                state, style = "Not downloaded", "muted"
            elif model_id == self.chosen and model_id != self.selected:
                state, style = "Installed · selected, Save to use it", "success"
            elif model_id == self.selected:
                state, style = "Installed · in use", "success"
            else:
                state, style = "Installed", "muted"
            row["status"].setText(state)
            _restyle(row["status"], style)
            row["download"].setText("Continue download" if partial else "Download")
            # Show only the actions that apply; Whistle shares models/ and is never removable here.
            row["download"].setVisible(not present and runs_here)
            row["download"].setEnabled(not busy)
            row["use"].setVisible(present and runs_here and model_id != self.chosen)
            row["remove"].setVisible((present or partial) and bool(spec.folder))
            row["remove"].setEnabled(model_id not in (self.selected, self.chosen) and not busy)

    def start_download(self, model_id: str) -> None:
        if self.downloading == model_id:
            self.cancel_download()
            return
        if self.downloading is not None:
            return
        self.error.setText("")
        self.fetch.start(model_id)
        self.timer.start()
        self.refresh()

    def cancel_download(self) -> None:
        self.fetch.stop()  # _stopped() says so on the panel

    def _stopped(self, model_id: str) -> None:
        self.timer.stop()
        self.error.setText(f"{models.get(model_id).label} download cancelled; partial files stay "
                           "until the next download or removal.")
        self.refresh()

    def _finished(self, model_id: str, ok: bool, problem: str) -> None:
        self.timer.stop()
        if not ok:
            self.error.setText(f"{models.get(model_id).label}: {problem}")
        self.refresh()
        self.changed.emit(model_id)

    def remove(self, model_id: str) -> None:
        spec = models.get(model_id)
        question = (f"Delete the downloaded {spec.label} files ({spec.size_mb:,} MB)?"
                    if self.installed(model_id) else f"Delete the partly downloaded {spec.label} files?")
        answer = QMessageBox.question(self, "Remove model", question)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            models.remove(self.root, model_id)
        except Exception as exc:
            self.error.setText(str(exc))
        self.refresh()
        self.changed.emit(model_id)


def key_advice(spec: str) -> tuple[str, str]:
    """What choosing this shortcut means, as (style, sentence) for the note under the field."""
    try:
        canonical = canonical_shortcut(spec)
    except Exception as exc:
        return "danger", str(exc)
    if not is_single_key(canonical):
        return "muted", ("A key combination. One key on its own is quicker: click Press a key and try "
                         "Right Ctrl, Caps Lock or F9.")
    name = pretty_key(canonical)
    if canonical == "RightAlt":
        return "warning", ("Right Alt is AltGr on German and most European keyboards, where it types @, € "
                           "and { }. Choose another key if you type those.")
    if parse_key(canonical).modifier:
        return "muted", (f"{name} still works in shortcuts such as {name}+C; "
                         "using it that way simply cancels the recording.")
    if canonical == "CapsLock":
        return "muted", "Caps Lock no longer switches capitals while Whistle is running."
    return "muted", f"{name} is reserved for dictation while Whistle is running; other apps no longer see it."


class SettingsDialog(_Dialog):
    """Tabbed settings; every tab writes into one validated Settings value on Save."""

    key_captured = Signal(object)  # a virtual-key code, or None when nothing was pressed in time
    CAPTURE_SECONDS = 6.0

    def __init__(self, settings: Settings, parent=None, root: Path | None = None, download: str | None = None,
                 fetch: ModelFetch | None = None):
        """`download` opens the Models tab and starts fetching that model; once it is there it is
        selected, so that Save starts using it. `fetch` is the app's own downloader: a download it
        runs is shown on the Models tab and goes on when Settings closes."""
        super().__init__(parent)
        if root is None:
            from .runtime import app_directory
            root = app_directory()
        self.root = root
        self.settings = settings
        self.result_settings = None
        self._wanted = download
        self.setWindowTitle("Settings")
        self.resize(700, 660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 16)
        layout.setSpacing(10)
        self.tabs = StringTabs()
        self.tabs.addTab(self._general_tab(settings), "General")
        self.tabs.addTab(self._text_tab(settings), "Text")
        self.tabs.addTab(self._sound_tab(settings), "Output")
        self.tabs.addTab(self._ai_tab(settings), "AI")
        self.models_panel = ModelsPanel(root, settings.recognizer, fetch=fetch)
        models_area, models_page = self._page()
        models_page.addWidget(_note(
            "Every model runs offline. Downloads are pinned to a fixed version and checked before use"
            + ("; a download goes on when you close Settings." if fetch is not None
               else "; keep Settings open until a download finishes.")))
        models_page.addWidget(self.models_panel)
        models_page.addStretch()
        self.tabs.addTab(models_area, "Models")
        self.tabs.addTab(self._advanced_tab(settings), "Advanced")
        self.models_panel.use_requested.connect(self._use_model)
        self.models_panel.changed.connect(self._models_changed)
        if download and download in models.CATALOG:
            self.tabs.setCurrentWidget(models_area)
            if models.installed(root, download):
                self._use_model(download)
            elif self.models_panel.downloading != download:  # asking again would cancel it
                self.models_panel.start_download(download)
        layout.addWidget(self.tabs, 1)
        foot = QHBoxLayout()
        foot.setContentsMargins(24, 0, 24, 0)
        foot.setSpacing(12)
        foot.addWidget(_note("Settings stay on this computer. Changes apply to the next recording."), 1)
        buttons = QDialogButtonBox()
        self.save_button = GlowButton("Save")
        self.save_button.setObjectName("primary")
        self.save_button.setProperty("sign", "check")
        buttons.addButton(self.save_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(GlowButton("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        foot.addWidget(buttons)
        layout.addLayout(foot)

    @staticmethod
    def _page() -> tuple[QScrollArea, QVBoxLayout]:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(24, 10, 24, 14)
        page.setSpacing(10)
        area.setWidget(content)
        return area, page

    def _general_tab(self, settings: Settings) -> QWidget:
        from .language import LANGUAGE_NAMES

        area, page = self._page()
        page.addWidget(_section("Your dictation key"))
        key_row = QHBoxLayout()
        self.hotkey = QLineEdit(settings.hotkey)
        self.hotkey.setPlaceholderText("RightCtrl, CapsLock, F9 … or a combination such as Ctrl+Alt+D")
        self.capture_button = GlowButton("Press a key…")
        self.capture_button.setToolTip("Click, then press the key you want to dictate with.")
        key_row.addWidget(self.hotkey, 1)
        key_row.addWidget(self.capture_button)
        page.addLayout(key_row)
        self.key_note = _note("")
        page.addWidget(self.key_note)
        self.hotkey.textChanged.connect(self._key_changed)
        self.capture_button.clicked.connect(self._start_capture)
        self.key_captured.connect(self._key_captured)
        self._capturing = False
        self._key_changed()
        form = QFormLayout()
        self.shortcut_mode = _combo((("Hold to talk, double-tap for hands-free", "hold_or_double_tap"),
                                     ("Hold to talk, or tap to keep recording", "hold_or_toggle"),
                                     ("Press to start, press again to stop", "toggle"),
                                     ("Hold to talk only", "push_to_talk")), settings.shortcut_mode)
        form.addRow("What the key does", self.shortcut_mode)
        page.addLayout(form)

        page.addWidget(_section("Languages you dictate in"))
        spoken = settings.spoken_languages if settings.language is None else [settings.language]
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        self.language_boxes: dict[str, QCheckBox] = {}
        for index, (code, name) in enumerate(LANGUAGE_NAMES.items()):
            box = Tick(name)
            box.setChecked(code in spoken)
            box.toggled.connect(self._languages_changed)
            self.language_boxes[code] = box
            grid.addWidget(box, index // 4, index % 4)
        page.addLayout(grid)
        self.language_note = _note("")
        page.addWidget(self.language_note)

        page.addWidget(_section("Speech model and microphone"))
        form = QFormLayout()
        self.recognizer = _combo(
            [(spec.label + ("" if models.installed(self.root, spec.id) else "  (not downloaded)"), spec.id)
             for spec in models.CATALOG.values()], settings.recognizer)
        form.addRow("Speech model", self.recognizer)
        self.translate = Tick("Translate speech into English text")
        self.translate.setChecked(settings.translate_to_english)
        form.addRow("", self.translate)
        self.recognizer.currentIndexChanged.connect(self._model_changed)
        self.microphone = Choice()
        self.microphone.addItem("Windows default microphone", None)
        try:
            for device in input_devices():
                self.microphone.addItem(f"{device['index']}: {device['name']}", device["index"])
        except Exception:
            self.microphone.addItem("Device enumeration unavailable", -1)
        selected = self.microphone.findData(settings.microphone)
        if selected < 0 and settings.microphone is not None:
            self.microphone.addItem(f"Unavailable device {settings.microphone}", settings.microphone)
            selected = self.microphone.count() - 1
        self.microphone.setCurrentIndex(max(0, selected))
        form.addRow("Microphone", self.microphone)
        self.maximum = Number()
        self.maximum.setRange(10, 900)
        self.maximum.setSuffix(" seconds")
        self.maximum.setValue(settings.max_record_seconds)
        form.addRow("Recording limit", self.maximum)
        page.addLayout(form)
        self.model_note = _note(
            "Whisper Turbo (1.6 GB) uses the language and dictionary as hints but needs about "
            "5 seconds per dictation on a CPU. Parakeet (0.7 GB) is several times faster, detects "
            "the language itself and uses the dictionary only through near-miss correction. "
            "All models run offline.")
        page.addWidget(self.model_note)
        self._model_changed()

        page.addWidget(_section("Hands-free"))
        form = QFormLayout()
        self.handsfree_pause = _combo((("Short · 0.6 seconds", 600), ("Normal · 0.9 seconds", 900),
                                       ("Relaxed · 1.4 seconds", 1400), ("Long · 2 seconds", 2000)),
                                      settings.handsfree_pause_ms)
        if self.handsfree_pause.findData(settings.handsfree_pause_ms) < 0:  # a value set by hand
            self.handsfree_pause.addItem(f"{settings.handsfree_pause_ms / 1000:g} seconds",
                                         settings.handsfree_pause_ms)
            self.handsfree_pause.setCurrentIndex(self.handsfree_pause.count() - 1)
        form.addRow("Write a sentence after a pause of", self.handsfree_pause)
        self.handsfree_idle = _combo((("30 seconds of silence", 30), ("1 minute of silence", 60),
                                      ("2 minutes of silence", 120), ("5 minutes of silence", 300),
                                      ("Only when I press the key", 0)), settings.handsfree_idle_seconds)
        if self.handsfree_idle.findData(settings.handsfree_idle_seconds) < 0:
            self.handsfree_idle.addItem(f"{settings.handsfree_idle_seconds} seconds of silence",
                                        settings.handsfree_idle_seconds)
            self.handsfree_idle.setCurrentIndex(self.handsfree_idle.count() - 1)
        form.addRow("Stop listening after", self.handsfree_idle)
        page.addLayout(form)
        page.addWidget(_note("Double-tap your key to start hands-free. Each sentence is written when you "
                             "pause; press the key once to finish. Enter is never pressed for you in this mode."))
        self.escape = Tick("Press Escape to cancel while recording or transcribing")
        self.escape.setChecked(settings.cancel_with_escape)
        page.addWidget(self.escape)
        self._languages_changed()
        page.addStretch()
        return area

    def _key_changed(self, *_args) -> None:
        if not self._capturing:
            style, text = key_advice(self.hotkey.text())
            self.key_note.setText(text)
            _restyle(self.key_note, style)

    def _start_capture(self) -> None:
        """Wait for one key press on a helper thread; the low-level hook needs its own message loop."""
        if self._capturing:
            return
        self._capturing = True
        self.capture_button.setEnabled(False)
        self.capture_button.setText("Waiting…")
        self.key_note.setText("Press the key you want to dictate with now. Escape keeps the current key.")
        _restyle(self.key_note, "warning")

        def wait() -> None:
            try:
                vkey = capture_key(self.CAPTURE_SECONDS)
            except Exception:
                vkey = None
            try:
                self.key_captured.emit(vkey)
            except RuntimeError:
                pass  # Settings was closed while waiting

        threading.Thread(target=wait, name="whistle-key-capture-wait", daemon=True).start()

    def _key_captured(self, vkey) -> None:
        self._capturing = False
        self.capture_button.setEnabled(True)
        self.capture_button.setText("Press a key…")
        key = key_from_vkey(vkey) if isinstance(vkey, int) else None
        if key is not None:
            self.hotkey.setText(key.canonical)
            self._key_changed()
        elif vkey is None or vkey == VK_ESCAPE:
            self._key_changed()
        else:
            self.key_note.setText("That key types a character or is needed by Windows, so it cannot be used on "
                                  "its own. Try Right Ctrl, Caps Lock, Pause, the Menu key or an F-key, or type "
                                  "a combination such as Ctrl+Alt+D.")
            _restyle(self.key_note, "danger")

    def _spoken(self) -> list[str]:
        return [code for code, box in self.language_boxes.items() if box.isChecked()]

    def _languages_changed(self, *_args) -> None:
        from .language import LANGUAGE_NAMES

        names = [LANGUAGE_NAMES[code] for code in self._spoken()]
        spec = models.get(self.recognizer.currentData())
        if not names:
            style, text = "danger", "Choose at least one language."
        elif spec.languages == "English" and names != ["English"]:
            style, text = "warning", f"{spec.label} understands English only. Choose another speech model below."
        elif len(names) == 1:
            style, text = "muted", f"Everything you say is written as {names[0]}."
        else:
            listed = ", ".join(names[:-1]) + " or " + names[-1]
            style, text = "muted", (f"Speak {listed} as you like. Each dictation is written in the language "
                                    "you spoke, with the same key and no switching.")
        self.language_note.setText(text)
        _restyle(self.language_note, style)

    def _use_model(self, model_id: str) -> None:
        """Choose a model from its card on the Models tab; it runs once Settings is saved."""
        index = self.recognizer.findData(model_id)
        if index < 0:
            return
        self.recognizer.setCurrentIndex(index)  # _model_changed tells the cards
        if model_id != self.settings.recognizer:
            self.models_panel.error.setText(f"{models.get(model_id).label} is selected. Save to start using it.")

    def _models_changed(self, model_id: str) -> None:
        """A download finished or a model was removed: the model list says what is there now."""
        for index in range(self.recognizer.count()):
            spec = models.get(self.recognizer.itemData(index))
            self.recognizer.setItemText(index, spec.label + (
                "" if models.installed(self.root, spec.id) else "  (not downloaded)"))
        self._model_changed()
        if model_id == self._wanted and models.installed(self.root, model_id):
            self._wanted = None
            self._use_model(model_id)

    def _model_changed(self, *_args) -> None:
        spec = models.get(self.recognizer.currentData())
        if hasattr(self, "models_panel"):
            self.models_panel.chosen = spec.id
            self.models_panel.refresh()
        self.translate.setEnabled(spec.translate)
        self.translate.setToolTip("" if spec.translate else "Only Whisper small can translate.")
        missing = "" if models.installed(self.root, spec.id) else (
            " Not downloaded yet: use the Models tab before dictating.")
        if spec.needs_gpu and not models.usable(spec.id):
            missing += " This computer has no graphics processor that can run it."
        self.model_note.setText(f"{spec.summary} {spec.languages}." + (
            " Uses the language and dictionary as hints." if spec.hints else
            " Uses the language as a hint; the dictionary is applied by near-miss correction."
            if spec.engine == "gguf" else
            " Detects the language itself; the dictionary is applied by near-miss correction.") + missing)
        if hasattr(self, "language_note"):
            self._languages_changed()

    def done(self, result: int) -> None:
        panel = self.models_panel
        if panel.downloading is not None and not panel.shared:
            answer = QMessageBox.question(self, "Download in progress",
                                          "Closing Settings cancels the model download. Close anyway?")
            if answer != QMessageBox.StandardButton.Yes:
                return
            panel.cancel_download()
        panel.detach()
        super().done(result)

    def _text_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        self.cleanup = Tick("Capitalize the first character and tidy punctuation spacing")
        self.cleanup.setChecked(settings.cleanup)
        self.punctuation = Tick("Add a final period when punctuation is missing")
        self.punctuation.setChecked(settings.terminal_punctuation)
        self.space = Tick("Add a space after inserted text")
        self.space.setChecked(settings.trailing_space)
        self.fuzzy = Tick("Correct near-misses to personal dictionary words")
        self.fuzzy.setChecked(settings.fuzzy_vocabulary)
        self.fillers = Tick("Remove filler sounds (uh, um) and repeated stutters")
        self.fillers.setChecked(settings.remove_fillers)
        for box in (self.cleanup, self.punctuation, self.space, self.fuzzy, self.fillers):
            page.addWidget(box)
        page.addWidget(_section("Personal dictionary"))
        page.addWidget(_note("One word or phrase per line. Used as a recognition hint and for near-miss correction."))
        self.keywords = QPlainTextEdit("\n".join(settings.keywords))
        self.keywords.setPlaceholderText("Cactus\nWhistle\nYour product name")
        self.keywords.setMinimumHeight(100)
        page.addWidget(self.keywords)
        page.addWidget(_section("Exact replacements"))
        page.addWidget(_note("One rule per line: source => replacement."))
        self.replacements = QPlainTextEdit("\n".join(f"{a} => {b}" for a, b in settings.replacements.items()))
        self.replacements.setPlaceholderText("meet ily => Meetily")
        self.replacements.setMinimumHeight(90)
        page.addWidget(self.replacements)
        page.addWidget(_section("Extra filler words"))
        page.addWidget(_note("Removed in addition to uh, hmm and similar sounds; one word or phrase per line."))
        self.custom_fillers = QPlainTextEdit("\n".join(settings.custom_filler_words))
        self.custom_fillers.setPlaceholderText("you know\nbasically")
        self.custom_fillers.setMinimumHeight(70)
        page.addWidget(self.custom_fillers)
        page.addStretch()
        return area

    def _sound_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        page.addWidget(_section("Inserting text"))
        insert_form = QFormLayout()
        self.insert_method = _combo((("Type it (never touches the clipboard)", "type"),
                                     ("Paste with Ctrl+V (restores your clipboard afterwards)", "paste"),
                                     ("Paste with Ctrl+Shift+V (some terminals)", "paste_ctrl_shift_v"),
                                     ("Paste with Shift+Insert (some terminals)", "paste_shift_insert"),
                                     ("Only copy it; I paste it myself", "copy")),
                                    settings.insert_method)
        insert_form.addRow("Insert by", self.insert_method)
        self.paste_last = QLineEdit(settings.paste_last_hotkey)
        self.paste_last.setPlaceholderText("Empty turns this off")
        insert_form.addRow("Write the last dictation again", self.paste_last)
        self.auto_submit = _combo((("Off", "off"), ("Press Enter", "enter"), ("Press Ctrl+Enter", "ctrl_enter")),
                                  settings.auto_submit)
        insert_form.addRow("After inserting", self.auto_submit)
        page.addLayout(insert_form)
        page.addWidget(_note("Typing works in most applications. If text does not appear somewhere, switch "
                             "to pasting for that work: it is kept out of Windows clipboard history and your "
                             "clipboard is put back. When a dictation lands nowhere, click the field and "
                             "press the write-again shortcut. Pressing Enter sends chat messages and forms, "
                             "so use it only where that is what you want."))
        page.addWidget(_section("Sound and overlay"))
        self.sounds = Tick("Play a short sound when recording starts and stops")
        self.sounds.setChecked(settings.audio_feedback)
        page.addWidget(self.sounds)
        form = QFormLayout()
        self.sound_theme = _combo((("Chime", "chime"), ("Pop", "pop"), ("Soft", "soft"),
                                   ("Custom (data/sounds/custom-start.wav, custom-stop.wav)", "custom")),
                                  settings.sound_theme)
        form.addRow("Sound", self.sound_theme)
        self.sound_volume = QSlider(Qt.Orientation.Horizontal)
        self.sound_volume.setRange(0, 100)
        self.sound_volume.setValue(settings.sound_volume)
        form.addRow("Volume", self.sound_volume)
        self.overlay = _combo((("Bottom of the screen", "bottom"), ("Top of the screen", "top"),
                               ("Beside the text cursor, when the app shows it", "caret"),
                               ("Hidden", "off")), settings.overlay)
        form.addRow("Recording overlay", self.overlay)
        self.design = _combo(tuple((design.label, design.id) for design in designs.every()), settings.design)
        for index, design in enumerate(designs.every()):
            self.design.setItemIcon(index, QIcon(design.pixmap(32)))
            self.design.setItemData(index, design.blurb, Qt.ItemDataRole.ToolTipRole)
        form.addRow("Design", self.design)
        self.theme = _combo((("Dark", "dark"), ("Light", "light"), ("Match Windows", "system")), settings.theme)
        form.addRow("Appearance", self.theme)
        self._look_form = form
        self.design.currentIndexChanged.connect(self._design_changed)
        self._design_changed()
        page.addLayout(form)
        page.addWidget(_note("The overlay shows the live microphone level and warns when the input "
                             "is very quiet or clipping. It never takes keyboard focus."))
        page.addStretch()
        return area

    def _design_changed(self, *_args) -> None:
        """Dark and light belong to the designs that have both; the others have one look."""
        self._look_form.setRowVisible(self.theme, designs.get(self.design.currentData()).appearances)

    def _ai_tab(self, settings: Settings) -> QWidget:
        from .postprocess import AI_PRESETS, DEFAULT_AI_PROMPT

        area, page = self._page()
        page.addWidget(_note("AI clean-up sends the transcript text (never audio) to a language model. "
                             "The default address is Ollama on this computer, so nothing leaves it. "
                             "If the AI cannot be reached in time, the plain transcript is inserted."))
        form = QFormLayout()
        self.ai_mode = _combo((("Off", "off"), ("Only when I use the AI shortcut", "shortcut"),
                               ("For every dictation", "always")), settings.ai_cleanup)
        form.addRow("AI clean-up", self.ai_mode)
        self.ai_hotkey = QLineEdit(settings.ai_hotkey)
        form.addRow("AI shortcut", self.ai_hotkey)
        self.ai_url = QLineEdit(settings.ai_base_url)
        form.addRow("Server address", self.ai_url)
        model_row = QHBoxLayout()
        self.ai_model = Choice()
        self.ai_model.setEditable(True)
        self.ai_model.setCurrentText(settings.ai_model)
        self.ai_refresh = GlowButton("Find models")
        model_row.addWidget(self.ai_model, 1)
        model_row.addWidget(self.ai_refresh)
        form.addRow("Model", model_row)
        self.ai_key_env = QLineEdit(settings.ai_api_key_env)
        self.ai_key_env.setPlaceholderText("Only for online services, e.g. OPENAI_API_KEY")
        form.addRow("API key variable", self.ai_key_env)
        self.ai_timeout = Number()
        self.ai_timeout.setRange(5, 120)
        self.ai_timeout.setSuffix(" seconds")
        self.ai_timeout.setValue(settings.ai_timeout_seconds)
        form.addRow("Give up after", self.ai_timeout)
        page.addLayout(form)
        self.ai_where = _note("")
        page.addWidget(self.ai_where)
        page.addWidget(_section("Instructions for the AI"))
        self.ai_preset = _combo([(name, name) for name in AI_PRESETS] + [("Custom", None)], None)
        page.addWidget(self.ai_preset)
        self.ai_prompt = QPlainTextEdit(settings.ai_prompt or DEFAULT_AI_PROMPT)
        self.ai_prompt.setMinimumHeight(110)
        page.addWidget(self.ai_prompt)
        matching = next((name for name, text in AI_PRESETS.items() if text == self.ai_prompt.toPlainText()), None)
        self.ai_preset.setCurrentIndex(self.ai_preset.findData(matching))
        self.ai_preset.currentIndexChanged.connect(
            lambda: self.ai_preset.currentData() and self.ai_prompt.setPlainText(AI_PRESETS[self.ai_preset.currentData()]))
        page.addWidget(_section("Rewrite command"))
        page.addWidget(_note("Optional. A command line that receives the text on standard input and prints "
                             "the replacement, for example: powershell -NoProfile -File C:\\path\\rewrite.ps1. "
                             "It runs after AI clean-up; failures or 30-second timeouts keep the text."))
        self.rewrite_command = QLineEdit(settings.rewrite_command)
        page.addWidget(self.rewrite_command)
        self.ai_url.textChanged.connect(self._ai_where_changed)
        self.ai_refresh.clicked.connect(self._find_ai_models)
        self._ai_where_changed()
        page.addStretch()
        return area

    def _ai_where_changed(self, *_args) -> None:
        from .postprocess import endpoint_host, is_local_url

        url = self.ai_url.text().strip()
        if is_local_url(url):
            self.ai_where.setText("This address is on this computer: transcripts stay local.")
            _restyle(self.ai_where, "muted")
        else:
            self.ai_where.setText(f"Transcripts will be sent to {endpoint_host(url)} when AI clean-up runs.")
            _restyle(self.ai_where, "danger")

    def _find_ai_models(self) -> None:
        from .postprocess import PostprocessError, list_models

        try:
            names = list_models(self.ai_url.text().strip(), self.ai_key_env.text().strip())
        except PostprocessError as exc:
            self.ai_where.setText(f"Could not list models: {exc}")
            return
        current = self.ai_model.currentText()
        self.ai_model.clear()
        self.ai_model.addItems(names)
        self.ai_model.setCurrentText(current if current in names or not names else names[0])
        self.ai_where.setText(f"Found {len(names)} model(s).")

    def _advanced_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        page.addWidget(_section("History"))
        form = QFormLayout()
        self.history_size = Number()
        self.history_size.setRange(0, 50)
        self.history_size.setSpecialValueText("Off")
        self.history_size.setValue(settings.history_size)
        form.addRow("Recent dictations to keep", self.history_size)
        page.addLayout(form)
        self.keep_history = Tick("Save the history text to data/history.json between sessions")
        self.keep_history.setChecked(settings.keep_history)
        page.addWidget(self.keep_history)
        page.addWidget(_note("Recordings are kept in memory only, so a dictation can be re-transcribed "
                             "with another model until the app quits; they are never written to disk. "
                             "Turning saving off deletes the saved file."))
        self._advanced_extra(page, settings)
        page.addStretch()
        return area

    def _advanced_extra(self, page: QVBoxLayout, settings: Settings) -> None:
        page.addWidget(_section("Memory"))
        form = QFormLayout()
        self.unload = _combo((("Never", 0), ("After 2 minutes", 2), ("After 5 minutes", 5),
                              ("After 10 minutes", 10), ("After 15 minutes", 15), ("After 1 hour", 60)),
                             settings.unload_after_minutes)
        form.addRow("Unload the speech model when idle", self.unload)
        page.addLayout(form)
        page.addWidget(_note("Unloading frees the model's memory (up to about 2 GB). The next dictation "
                             "reloads it while you speak, so short dictations may wait a few seconds."))
        page.addWidget(_section("Microphone"))
        self.keep_mic = Tick("Keep the microphone open between dictations (instant start)")
        self.keep_mic.setChecked(settings.keep_microphone_open)
        page.addWidget(self.keep_mic)
        page.addWidget(_note("The microphone then stays on while the app runs, and Windows shows its "
                             "microphone-in-use icon. Each dictation also includes the 0.3 seconds "
                             "before you pressed the shortcut, so the first word is not clipped. "
                             "That audio is held in memory only and discarded unless you dictate."))
        page.addWidget(_section("Windows"))
        self.mute = Tick("Mute the speakers while recording (restored afterwards)")
        self.mute.setChecked(settings.mute_while_recording)
        page.addWidget(self.mute)
        from . import system
        try:
            enabled = system.autostart_enabled(self.root)
        except Exception:
            enabled = False
        self.autostart = Tick("Start with Windows, in the tray")
        self.autostart.setChecked(enabled)
        self.start_with_windows = None
        page.addWidget(self.autostart)
        self.start_menu = Tick("Show Whistle in the Start menu")
        self.start_menu.setChecked(system.start_menu_enabled(self.root))
        self.in_start_menu = None
        page.addWidget(self.start_menu)
        page.addWidget(_note("Both start this copy of the app. After you move its folder they are no longer "
                             "ticked here: tick them again and save."))
        page.addWidget(_note("Command line: run the app with --toggle, --toggle-ai or --cancel to control "
                             "the running copy, for example from a launcher or another hotkey tool."))

    def collect(self) -> Settings:
        """Read every control into a validated Settings value (raises on invalid input)."""
        replacements = {}
        for line in self.replacements.toPlainText().splitlines():
            if not line.strip():
                continue
            if "=>" not in line:
                raise ValueError("Each replacement needs source => replacement.")
            source, target = (piece.strip() for piece in line.split("=>", 1))
            if source.casefold() in {key.casefold() for key in replacements}:
                raise ValueError(f"Duplicate replacement: {source}")
            replacements[source] = target
        spoken = self._spoken()
        if not spoken:
            raise ValueError("Choose at least one language that you dictate in.")
        return replace(
            self.settings, hotkey=canonical_shortcut(self.hotkey.text()),
            shortcut_mode=self.shortcut_mode.currentData(),
            # One language is fixed; several are told apart per dictation.
            language=spoken[0] if len(spoken) == 1 else None, spoken_languages=spoken,
            handsfree_pause_ms=self.handsfree_pause.currentData(),
            handsfree_idle_seconds=self.handsfree_idle.currentData(), theme=self.theme.currentData(),
            design=self.design.currentData(),
            recognizer=self.recognizer.currentData(),
            translate_to_english=self.translate.isChecked(),
            microphone=self.microphone.currentData(),
            max_record_seconds=self.maximum.value(), cleanup=self.cleanup.isChecked(),
            terminal_punctuation=self.punctuation.isChecked(), trailing_space=self.space.isChecked(),
            fuzzy_vocabulary=self.fuzzy.isChecked(), remove_fillers=self.fillers.isChecked(),
            audio_feedback=self.sounds.isChecked(), sound_theme=self.sound_theme.currentData(),
            sound_volume=self.sound_volume.value(), overlay=self.overlay.currentData(),
            cancel_with_escape=self.escape.isChecked(),
            history_size=self.history_size.value(), keep_history=self.keep_history.isChecked(),
            insert_method=self.insert_method.currentData(), auto_submit=self.auto_submit.currentData(),
            paste_last_hotkey=(canonical_shortcut(self.paste_last.text()) if self.paste_last.text().strip()
                               else ""),
            ai_cleanup=self.ai_mode.currentData(), ai_hotkey=canonical_shortcut(self.ai_hotkey.text()),
            ai_base_url=self.ai_url.text().strip(), ai_model=self.ai_model.currentText().strip(),
            ai_api_key_env=self.ai_key_env.text().strip(), ai_timeout_seconds=self.ai_timeout.value(),
            ai_prompt="" if self.ai_prompt.toPlainText().strip() == self._default_prompt() else
            self.ai_prompt.toPlainText().strip(),
            rewrite_command=self.rewrite_command.text().strip(),
            unload_after_minutes=self.unload.currentData(),
            mute_while_recording=self.mute.isChecked(),
            keep_microphone_open=self.keep_mic.isChecked(),
            keywords=_lines(self.keywords), custom_filler_words=_lines(self.custom_fillers),
            replacements=replacements).validate()

    @staticmethod
    def _default_prompt() -> str:
        from .postprocess import DEFAULT_AI_PROMPT
        return DEFAULT_AI_PROMPT

    def save(self) -> None:
        try:
            self.result_settings = self.collect()
            self.start_with_windows = self.autostart.isChecked()
            self.in_start_menu = self.start_menu.isChecked()
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Check settings", str(exc))


class SelfTestDialog(_Dialog):
    """A check the user runs: is the key heard, does the microphone hear, does text reach a field?

    Everything is tested for real on this computer (the low-level key hook, the
    microphone, simulated typing and pasting into the box in this dialog). Nothing
    is recorded to disk or transcribed, and the clipboard is put back.
    """

    SAMPLE = "Whistle check: äöü ß é 123"
    LISTEN_MS = 3000
    QUIET_RMS = 0.004
    MARKS = {"wait": "○", "run": "…", "ok": "✓", "warn": "!", "fail": "✗"}
    STYLES = {"wait": "faint", "run": "muted", "ok": "success", "warn": "warning", "fail": "danger"}

    def __init__(self, settings: Settings, parent=None, *, recorder_factory, engine_ready: bool,
                 engine_label: str, capture=None, type_text=None, paste=None, step_ms: int = 350):
        super().__init__(parent)
        from .clipboard import paste_text
        from .win32 import capture_target, insert_text

        self.settings = settings
        self._recorder_factory = recorder_factory
        self._capture = capture or capture_target
        self._type = type_text or insert_text
        self._paste = paste or paste_text
        self._step_ms = step_ms
        self._recorder = None
        self._key_down = False
        self.results: dict[str, tuple[str, str]] = {}
        self.setWindowTitle("Quick check")
        self.resize(640, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(12)
        title = QLabel("Does dictation work on this PC?")
        title.setObjectName("display")
        layout.addWidget(title)
        layout.addWidget(_note("Four real tests. Nothing is saved or transcribed, and your clipboard is put back."))
        self._marks: dict[str, QLabel] = {}
        self._details: dict[str, QLabel] = {}
        key = pretty_key(settings.hotkey)

        self._row(layout, "engine", "Speech engine")
        self._row(layout, "key", f"Your key  ·  {key}")
        mic_row = self._row(layout, "microphone", "Microphone")
        self.meter = _dialog_meter()
        self.listen_button = GlowButton("Listen for 3 seconds")
        mic_row.addWidget(self.meter)
        mic_row.addWidget(self.listen_button)
        write_row = self._row(layout, "writing", "Writing into a text field")
        self.write_button = GlowButton("Test writing")
        write_row.addWidget(self.write_button)
        self.scratch = QLineEdit()
        self.scratch.setPlaceholderText("The test types and pastes a short sample here.")
        layout.addWidget(self.scratch)
        layout.addStretch()
        footer = QHBoxLayout()
        self.copy_button = GlowButton("Copy results")
        self.copy_button.setToolTip("Copies the four results as text, for a bug report. No dictated text is included.")
        close = GlowButton("Close")
        close.setObjectName("primary")
        footer.addWidget(self.copy_button)
        footer.addStretch()
        footer.addWidget(close)
        layout.addLayout(footer)
        close.clicked.connect(self.accept)
        self.copy_button.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.report()))
        self.listen_button.clicked.connect(self.listen)
        self.write_button.clicked.connect(self.test_writing)
        self._listen_timer = QTimer(self)
        self._listen_timer.setInterval(50)
        self._listen_timer.timeout.connect(self._listen_tick)
        self._listened_ms = 0

        if engine_ready:
            self.set_result("engine", "ok", f"{engine_label} is loaded and ready.")
        else:
            self.set_result("engine", "warn", f"{engine_label} is not ready yet. Close this and look at the "
                                              "status on the home page.")
        self.set_result("key", "wait", f"Press {key} once now.")
        self.set_result("microphone", "wait", "Click the button, then say a few words.")
        self.set_result("writing", "wait", "Click the button and leave the keyboard and mouse alone for two seconds.")

    def _row(self, layout: QVBoxLayout, name: str, title: str) -> QHBoxLayout:
        """One result card: a mark and a heading (plus any controls) and the explanation beneath."""
        card, card_layout = _card()
        card_layout.setContentsMargins(0, 12, 0, 14)
        card_layout.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(12)
        mark = QLabel(self.MARKS["wait"])
        mark.setObjectName("faint")
        mark.setFixedWidth(18)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading = QLabel(title)
        heading.setObjectName("heading")
        row.addWidget(mark)
        row.addWidget(heading, 1)
        detail = _note("")
        detail.setContentsMargins(30, 0, 0, 0)
        detail.setMinimumHeight(detail.fontMetrics().lineSpacing() * 2)
        detail.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        card_layout.addLayout(row)
        card_layout.addWidget(detail)
        layout.addWidget(card)
        self._marks[name], self._details[name] = mark, detail
        return row

    def set_result(self, name: str, state: str, detail: str) -> None:
        self.results[name] = (state, detail)
        self._marks[name].setText(self.MARKS[state])
        _restyle(self._marks[name], self.STYLES[state])
        self._details[name].setText(detail)

    # Key ---------------------------------------------------------------------------------
    def key_event(self, kind: str, held: float = 0.0) -> None:
        """Called by the controller while this dialog is open: "down", "up" or "abort"."""
        if kind == "down":
            self._key_down = True
            self.set_result("key", "run", "Pressed. Now let go.")
        elif kind == "up" and self._key_down:
            self._key_down = False
            self.set_result("key", "ok", f"Windows delivered the press and the release (held {held:.2f} s).")
        elif kind == "abort":
            self._key_down = False
            self.set_result("key", "ok", "The key works. Pressed with another key it cancels, as designed.")

    # Microphone --------------------------------------------------------------------------
    def listen(self) -> None:
        if self._recorder is not None:
            return
        try:
            self._recorder = self._recorder_factory(device=self.settings.microphone, max_seconds=10)
            self._recorder.start()
        except Exception as exc:
            self._close_recorder()
            self.set_result("microphone", "fail", f"The microphone could not be opened: {exc}. Check Windows "
                                                  "Settings > Privacy > Microphone and the device in Settings.")
            return
        self.listen_button.setEnabled(False)
        self._listened_ms = 0
        self.set_result("microphone", "run", "Listening… say a few words.")
        self._listen_timer.start()

    def _listen_tick(self) -> None:
        recorder = self._recorder
        if recorder is None:
            self._listen_timer.stop()
            return
        self._listened_ms += self._listen_timer.interval()
        self.meter.set_level(recorder.level)
        self.meter.advance()
        if self._listened_ms >= self.LISTEN_MS:
            self._finish_listening()

    def _finish_listening(self) -> None:
        self._listen_timer.stop()
        loudest = 0.0
        try:
            loudest = float(self._recorder.loudest)
        except Exception:
            pass
        self._close_recorder()
        self.meter.set_level(0.0)
        self.listen_button.setEnabled(True)
        decibels = 20 * math.log10(loudest) if loudest > 0 else -120.0
        if loudest >= 0.02:
            self.set_result("microphone", "ok", f"Heard you clearly (loudest moment {decibels:.0f} dB).")
        elif loudest >= self.QUIET_RMS:
            self.set_result("microphone", "warn", f"Heard something, but it is quiet ({decibels:.0f} dB). Move "
                                                  "closer or raise the input level in Windows sound settings.")
        else:
            self.set_result("microphone", "fail", "Almost silence. Check that the right microphone is chosen in "
                                                  "Settings and is not muted in Windows.")

    def _close_recorder(self) -> None:
        recorder, self._recorder = self._recorder, None
        if recorder is not None:
            try:
                recorder.close()  # the audio is discarded, never transcribed
            except Exception:
                pass

    # Writing -----------------------------------------------------------------------------
    def test_writing(self) -> None:
        self.write_button.setEnabled(False)
        self.scratch.clear()
        self.activateWindow()
        self.scratch.setFocus()
        self.set_result("writing", "run", "Typing…")
        self._outcome: list[str] = []
        self._failed = False
        QTimer.singleShot(self._step_ms, self._writing_type)

    def _note_outcome(self, label: str, ok: bool, why: str = "") -> None:
        self._failed = self._failed or not ok
        self._outcome.append(f"{label} {'✓' if ok else '✗'}" + (f" ({why})" if why and not ok else ""))

    def _writing_type(self) -> None:
        try:
            self._target = self._capture()
            self._type(self.SAMPLE, self._target)
        except Exception as exc:
            self._note_outcome("Typing", False, str(exc))
            self._target = None
        QTimer.singleShot(self._step_ms, self._writing_check_typed)

    def _writing_check_typed(self) -> None:
        if self._target is not None:
            self._note_outcome("Typing", self.scratch.text() == self.SAMPLE,
                               "the sample did not arrive unchanged")
        self.scratch.clear()
        self.scratch.setFocus()
        self.set_result("writing", "run", "Pasting…")
        self._clipboard_before = QGuiApplication.clipboard().text()
        self._restore = None
        try:
            self._restore = self._paste(self.SAMPLE, self._target or self._capture())
        except Exception as exc:
            self._note_outcome("Pasting", False, str(exc))
        QTimer.singleShot(self._step_ms + 150, self._writing_check_pasted)

    def _writing_check_pasted(self) -> None:
        if self._restore is not None:
            self._note_outcome("Pasting", self.scratch.text() == self.SAMPLE, "the sample did not arrive unchanged")
            try:
                self._restore()
            except Exception:
                pass
        QTimer.singleShot(self._step_ms, self._writing_finish)

    def _writing_finish(self) -> None:
        if self._restore is not None:
            self._note_outcome("Clipboard put back", QGuiApplication.clipboard().text() == self._clipboard_before,
                               "your clipboard changed")
        self.scratch.clear()
        self.write_button.setEnabled(True)
        summary = "  ·  ".join(self._outcome)
        typed_ok = any(item.startswith("Typing ✓") for item in self._outcome)
        pasted_ok = any(item.startswith("Pasting ✓") for item in self._outcome)
        if not self._failed:
            self.set_result("writing", "ok", summary)
        elif typed_ok or pasted_ok:
            working = "typing" if typed_ok else "pasting"
            self.set_result("writing", "warn", f"{summary}. Use {working}: Settings > Output > Insert by.")
        else:
            self.set_result("writing", "fail", f"{summary}. Windows blocked simulated input here; "
                                               "security software can do that.")

    def report(self) -> str:
        """The results as plain text. It contains no audio and nothing that was dictated."""
        import platform

        from . import __version__

        lines = [f"Whistle {__version__} quick check", f"Windows {platform.version()}",
                 f"Key: {self.settings.hotkey} ({self.settings.shortcut_mode})",
                 f"Insert by: {self.settings.insert_method}"]
        lines += [f"{name}: {state}: {detail}" for name, (state, detail) in self.results.items()]
        return "\n".join(lines)

    def done(self, result: int) -> None:
        self._listen_timer.stop()
        self._close_recorder()
        super().done(result)
