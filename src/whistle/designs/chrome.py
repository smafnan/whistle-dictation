"""Chrome: a whistle is polished metal. One word cast in liquid chrome names what is going on.

The home page is a pale photo studio. A line of plain words leads into one word that stands
on the floor in metal: "speak." at rest, "listening" while the microphone is on, and so on.
The pointer turns the studio lights a little; the voice shakes the metal and lights the
floor red. Under the floor line come what the app is doing, the last dictation and the
figures. The pill, the keys and the mark carry the same metal as a rim.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTransform,
)

from .. import motion, theme
from . import kit, marks, metal
from .base import LIVE, Design, Facts, NavLook, PillFacts, PillLook, Scene, aside, title
from .base import line as languages_and_model

PEARL, FLOOR, INK, RED = "#F1F3F6", "#E3E6EC", "#0E0F12", "#FF2D2D"
STOP = "#DC1F2B"       # the red a white label can stand on
GREEN = "#17B26A"
HAIR, EDGE = "#CBCFD8", "#9EA3AE"
MUTED, FAINT = "#4A4F5A", "#5C616C"
NIGHT = "#0B0C0F"      # the inside of the pill
RED_LIGHT = (1.0, 0.16, 0.14)

PALETTE = theme.Palette(
    "light", window=PEARL, surface="#FFFFFF", raised="#E4E7EC", sunken="#E7EAEF", border=HAIR,
    border_strong=EDGE, text=INK, muted=MUTED, faint=FAINT, accent=INK, accent_hover="#2A2D34",
    accent_text="#FFFFFF", accent_soft="#DDE1E8", success="#0F6E45", warning="#8A4700", danger="#BE0F2B")

# The one word for each thing the app can be doing, and the line that leads into it.
WORDS = {"idle": "speak.", "loading": "loading", "listening": "listening", "handsfree": "listening",
         "working": "writing", "done": "written.", "problem": "stopped."}
COPIED = "copied."     # in place of "written." when the words wait on the clipboard
LEADS = {"loading": "The speech model is", "working": "Whistle is", "done": "Your words are",
         "problem": "Dictation has"}
# The words most likely to be wanted next, which are cast before they are.
AHEAD = {"idle": ("listening",), "loading": ("speak.",), "listening": ("writing", "written."),
         "handsfree": ("writing", "written."), "working": ("written.", "speak."),
         "done": ("speak.", "listening"), "problem": ("speak.",)}
KEY = object()         # where the key stands in a lead line
EM = 400.0             # the words are drawn once at this size and scaled from there
BEVEL, DOME = 0.0763, 0.183   # of the metal, as shares of the letter size
MARGIN = 24.0          # room round a cast word for its shadow
LEAN = 0.24            # of the edge of light that passes when one word gives way to the next
TRAY_NOTE = "Closing this window keeps dictation in the tray. Use the tray menu to quit."
NO_LAST = "Your latest dictation appears here."


def _direct() -> bool:
    """True where pictures are made frame by frame or nothing is on a screen: metal is then
    cast at once and not in the background."""
    return motion.clock().manual or QGuiApplication.platformName() == "offscreen"


_POOL: ThreadPoolExecutor | None = None


def _pool() -> ThreadPoolExecutor:
    global _POOL
    if _POOL is None:
        _POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whistle-chrome")
    return _POOL


_STUDIO: dict[bool, object] = {}


def _table(glow: float):
    """The studio a mirror sees; `glow` (0..1) turns the red light on the floor up."""
    if not _STUDIO:
        _STUDIO[False] = metal.studio()
        _STUDIO[True] = metal.studio(RED_LIGHT)
    if glow <= 0.004:
        return _STUDIO[False]
    if glow >= 0.996:
        return _STUDIO[True]
    return _STUDIO[False] + (_STUDIO[True] - _STUDIO[False]) * float(glow)


def _mask(path: QPainterPath, scale: float, margin: float):
    """`path` (logical units) as a coverage picture at `scale`, and the logical rectangle it covers."""
    shape = QTransform.fromScale(scale, scale).map(path)
    box = shape.boundingRect().adjusted(-margin * scale, -margin * scale, margin * scale, margin * scale).toAlignedRect()
    image = QImage(box.size(), QImage.Format.Format_Grayscale8)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(-box.topLeft())
    painter.fillPath(shape, QColor(255, 255, 255))
    painter.end()
    return metal.mask_of(image), QRectF(box.x() / scale, box.y() / scale, box.width() / scale, box.height() / scale)


def _pour(mask, bevel: float, dome: float, scale: float, soft: float, shade: float, floor: tuple | None = None):
    """The slow part of a cast. It touches nothing but numbers, so it may run beside the window.

    `floor`: how far below the top of the picture the shape stands on the floor, and how deep
    its shadow lies on it there (both in logical units); None for a shape that stands nowhere."""
    cast = metal.Cast(mask, bevel * scale, dome * scale)
    cast.scale = scale
    contact = None if floor is None else cast.contact(round(floor[0] * scale), round(floor[1] * scale), 0.66)
    return cast, cast.shadow(soft * scale, shade), contact


@lru_cache(maxsize=16)
def _glyphs(word: str) -> QPainterPath:
    """`word` in Segoe UI Black at EM pixels, its baseline at 0."""
    face = QFont([kit.BLACK, "Segoe UI"])
    face.setPixelSize(int(EM))
    face.setWeight(QFont.Weight.Black)
    face.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.028 * EM)
    path = QPainterPath()
    path.addText(QPointF(0.0, 0.0), face, word)
    return path


@dataclass
class _Metal:
    """One word in metal at one size."""

    px: float                 # the letter size it was cast for
    ratio: float              # of the screen it was cast for
    frame: QRectF             # what its picture covers, from the start of the baseline
    cast: metal.Cast
    shadow: QImage
    contact: QImage | None = None  # its shadow on the floor, for a word that stands on one
    image: QImage | None = None
    lit: tuple | None = None  # how `image` is lit
    at: float = 0.0           # when
    mirror: QImage | None = None   # `image` as the floor reflects it
    mirrored: tuple | None = None  # how the picture that was mirrored was lit


@dataclass
class _Job:
    future: object
    px: float
    ratio: float
    frame: QRectF


class _Band:
    """A bar of chrome with round corners, cast once for its height and stretched to any width.

    The rim of the pill and of a key: between its ends the bar looks the same all the way
    along, so the ends are drawn as they are and one column of the middle fills the rest."""

    def __init__(self, height: float, radius: float, bevel: float, dome: float, ratio: float,
                 red: bool = False, shade: float = 0.34):
        reach = 2.2 * dome + 1.6 * bevel + 4.0
        self.width = 2 * (radius + reach)
        self.height = height
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width, height), radius, radius)
        cast, self.frame = metal.cast_path(path, ratio, bevel, dome, 10.0)
        self.scale = cast.scale
        self.image = cast.light(_table(1.0 if red else 0.0))
        self.shadow = cast.shadow(4.0 * ratio, shade)
        self.cap = radius + reach * 0.5 - self.frame.x()
        self._long: dict[tuple, QImage] = {}

    def _stretched(self, shadow: bool, total: float) -> QImage:
        """The bar `total` units long, as one picture: its ends as they were cast and one column of
        its middle between them. Put together pixel by pixel, so no seam shows where they meet."""
        image = self.shadow if shadow else self.image
        wide = max(image.width(), round(total * self.scale))
        have = self._long.get((shadow, wide))
        if have is None:
            if len(self._long) > 16:
                self._long.clear()
            high, cap = image.height(), min(image.width() // 2 - 1, round(self.cap * self.scale))
            have = QImage(wide, high, QImage.Format.Format_ARGB32_Premultiplied)
            have.fill(0)
            painter = QPainter(have)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.drawImage(QRect(0, 0, cap, high), image, QRect(0, 0, cap, high))
            painter.drawImage(QRect(cap, 0, wide - 2 * cap, high), image, QRect(image.width() // 2, 0, 1, high))
            painter.drawImage(QRect(wide - cap, 0, cap, high), image, QRect(image.width() - cap, 0, cap, high))
            painter.end()
            self._long[(shadow, wide)] = have
        return have

    def _lay(self, painter: QPainter, shadow: bool, rect: QRectF, alpha: float) -> None:
        tall = rect.height() / self.height
        total = rect.width() + self.frame.width() - self.width
        target = QRectF(rect.x() + self.frame.x(), rect.y() + self.frame.y() * tall, total, self.frame.height() * tall)
        seen = painter.opacity()
        painter.setOpacity(seen * alpha)
        painter.drawImage(target, self._stretched(shadow, total))
        painter.setOpacity(seen)

    def draw(self, painter: QPainter, rect: QRectF, drop: float = 3.0, shade: float = 1.0) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if shade > 0.01:
            self._lay(painter, True, rect.translated(0, drop), shade)
        self._lay(painter, False, rect, 1.0)
        painter.restore()


@lru_cache(maxsize=24)
def _band(height: float, radius: float, bevel: float, dome: float, ratio: float, red: bool = False,
          shade: float = 0.34) -> _Band:
    return _Band(height, radius, bevel, dome, ratio, red, shade)


def _ratio(painter: QPainter) -> float:
    device = painter.device()
    return round(float(device.devicePixelRatioF()) if device is not None else 1.0, 3)


def _key(painter: QPainter, rect: QRectF, label: str, down: float = 0.0, hover: float = 0.0) -> None:
    """A key in `rect`: a chrome rim with a matt face set into it, so that its name stays easy to read."""
    unit = rect.height() / 46.0
    sink = 2.0 * unit * down
    body = rect.translated(0, sink)
    band = _band(round(rect.height(), 1), round(12.0 * unit, 1), round(8.0 * unit, 1), round(10.0 * unit, 1),
                 _ratio(painter))
    band.draw(painter, body, drop=3.0 * unit, shade=1.0 - 0.6 * down)
    face = QRectF(body.x() + 6 * unit, body.y() + 5 * unit, body.width() - 12 * unit, body.height() - 12 * unit)
    ground = QLinearGradient(face.topLeft(), face.bottomLeft())
    ground.setColorAt(0.0, kit.blend("#FFFFFF", "#F0F1F4", down))
    ground.setColorAt(1.0, kit.blend(kit.blend("#E6E8EC", "#F4F5F7", hover), "#D9DCE2", down))
    kit.rounded(painter, face, 8 * unit, ground, QColor(0, 0, 0, 70), 1.0)
    size = 17.0 * unit
    face_font = kit.font(kit.UI, size, 700)
    while size > 9.0 and kit.advance(label, face_font) > face.width() - 8 * unit:
        size -= 0.5
        face_font = kit.font(kit.UI, size, 700)
    kit.text(painter, face.center().x(), face.center().y() + size * 0.36, label, face_font, INK, "c")


def _key_width(label: str, unit: float = 1.0) -> float:
    return kit.advance(label, kit.font(kit.UI, 17.0 * unit, 700)) + 46.0 * unit


def _sentence(title: str, status: str) -> str:
    """The app's sentence without the word the heading beside it already says:
    "Ready. Click a text field…" loses its "Ready."."""
    text = " ".join(status.split())
    if len(text) > len(title) and text.lower().startswith(title.lower()) and not text[len(title)].isalnum():
        rest = text[len(title):].lstrip(" .—–-:…")
        if rest:
            return rest[0].upper() + rest[1:]
    return text


def _finish(facts: Facts) -> tuple:
    """How the recording that is on ends, as a line with the key in it."""
    return ("Press", KEY, "to finish.") if facts.ends == "press" else ("Let go of", KEY, "to finish.")


def _column(wide: float) -> float:
    """Where the words start: they keep to the middle of a very wide window."""
    return max(22.0, (wide - 1120.0) // 2) + 15.0


def _last_line(painter: QPainter, left: float, right: float, baseline: float, facts: Facts) -> None:
    """The last line of the window: where the words go, and what closing the window does."""
    bold, plain = kit.font(kit.UI, 13, 700), kit.font(kit.UI, 13)
    x = left
    if not facts.local:  # words leave the computer: a sign as well as a colour
        marks.warning(painter, QRectF(x - 4, baseline - 14, 18, 18), PALETTE.warning)
        x += 16
    x += kit.text(painter, x, baseline, facts.privacy_title, bold, INK if facts.local else PALETTE.warning) + 8
    x += kit.text(painter, x, baseline, facts.privacy, plain, MUTED)
    room = right - x - 28
    for note in (TRAY_NOTE, TRAY_NOTE.partition(". ")[0] + "."):  # whole, or its first sentence: never cut short
        if kit.advance(note, plain) <= room:
            kit.text(painter, right, baseline, note, plain, FAINT, "r")
            break


def _state_glyph(painter: QPainter, centre: QPointF, state: str) -> None:
    """The small sign in front of the heading: a different shape for each kind of state, not only a colour."""
    box = QRectF(centre.x() - 9, centre.y() - 9, 18, 18)
    painter.setPen(Qt.PenStyle.NoPen)
    if state in LIVE:
        painter.setBrush(kit.tone(RED, 0.25))
        painter.drawEllipse(centre, 8.5, 8.5)
        painter.setBrush(QColor(RED))
        painter.drawEllipse(centre, 5.0, 5.0)
    elif state == "problem":
        marks.warning(painter, box.adjusted(-2, -2, 2, 2), PALETTE.danger)
    elif state == "done":
        marks.check(painter, box.adjusted(-2, -2, 2, 2), PALETTE.success)
    elif state == "working":
        marks.dots(painter, box.adjusted(-5, -5, 5, 5), INK)
    elif state == "loading":
        painter.setPen(QPen(QColor(FAINT), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(centre, 4.5, 4.5)
    else:
        painter.setBrush(QColor(GREEN))
        painter.drawEllipse(centre, 5.0, 5.0)


@dataclass
class _Plan:
    """Where everything on the home page stands, for one size of the window and one set of words."""

    left: float = 0.0
    right: float = 0.0
    lead: float = 60.0          # baseline of the line above the word
    area_top: float = 84.0      # the word stands between here ...
    area_bottom: float = 0.0    # ... and here,
    floor: float = 0.0          # on this line: where the wall meets the floor
    hair: float = 0.0           # the line under the floor
    top: float = 0.0            # of the three columns
    status_w: float = 0.0
    last_x: float = 0.0
    last_w: float = 0.0
    fig_x: float = 0.0
    cols: tuple = (0.0, 0.0)
    between: float = 26.0
    gap: float = 24.0
    number: int = 34
    sentence: list = field(default_factory=list)
    line: str = ""
    last: list = field(default_factory=list)
    foot: float = 0.0           # baseline of the last line


class ChromeScene(Scene):
    """The studio with the word in it."""

    CAP = 420_000        # a cast word has no more pixels than this; a larger one is stretched
    STATUS = 268.0       # the least width of the column with the buttons

    def __init__(self, host):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._word: str | None = None        # the word standing on the floor
        self._old: tuple | None = None       # (its metal, the word) that is leaving
        self._metals: dict[str, _Metal] = {}
        self._small: dict[tuple, _Metal] = {}  # the whistle in metal, for the ribbon
        self._jobs: dict[str, _Job] = {}
        self._lead_now = self._lead()
        self._lead_old: tuple | None = None
        self._time = 0.0                     # how long the metal has been moving
        self._heard = 0.0                    # the voice, smoothed
        self._since = 0.0
        self._resizing = False
        self._plan_key = None
        self._plan_value: _Plan | None = None
        self._motion = motion.Motion(
            self, glow=motion.Spring(0.0, 70, 15), turn=motion.Spring(1.0, 80, 17),
            line=motion.Spring(1.0, 130, 22), across=motion.Spring(0.0, 50, 12), up=motion.Spring(0.0, 50, 12),
            key=motion.Spring(1.0 if self.facts.pressed else 0.0, 700, 26))
        self._poll = QTimer(self)            # looks for words that have been cast in the background
        self._poll.setInterval(25)
        self._poll.timeout.connect(self._collect)
        self._settle = QTimer(self)          # the window has stopped changing its size
        self._settle.setSingleShot(True)
        self._settle.setInterval(140)
        self._settle.timeout.connect(self._settled)
        self._again = QTimer(self)           # the metal was lit a moment ago; light it again shortly
        self._again.setSingleShot(True)
        self._again.setInterval(32)
        self._again.timeout.connect(self.update)

    # ---- what the window tells the scene ---------------------------------------------------

    def state_changed(self, before: str) -> None:
        live = self.state in LIVE
        self._motion.to("glow", 1.0 if live else 0.0)
        if live and before not in LIVE:
            self._heard = 0.0
        if live and self.isVisible():
            motion.clock().add(self._breathe)
        self._retell()

    def facts_changed(self, before) -> None:
        if self.facts.pressed != before.pressed:
            self._motion.to("key", 1.0 if self.facts.pressed else 0.0)
        self._retell()

    def level_changed(self) -> None:
        pass  # the voice is taken up frame by frame while the microphone is on

    def _lead(self) -> tuple:
        """The words above the metal one. They read on into it: "Hold [key] and" "speak."."""
        facts, state = self.facts, self.state
        if state in LIVE:
            return _finish(facts)
        if state in LEADS:
            return (LEADS[state],)
        return (facts.verb, KEY, "and")

    def _retell(self) -> None:
        lead = self._lead()
        if lead != self._lead_now:
            self._lead_old, self._lead_now = self._lead_now, lead
            self._motion.set("line", 0.0)
            self._motion.to("line", 1.0)

    def _breathe(self, seconds: float) -> bool:
        """While the microphone is on the metal moves with the voice, about thirty times a second."""
        if not math.isfinite(seconds) or self.state not in LIVE or not self.isVisible():
            return False
        self._time += seconds
        self._heard += (self.level - self._heard) * min(1.0, seconds * 9.0)
        self._since += seconds
        if self._since >= 1 / 31:
            self._since = 0.0
            self.update()
        return True

    # ---- the pointer turns the studio ------------------------------------------------------

    def mouseMoveEvent(self, event) -> None:
        if self.full and motion.clock().enabled:
            spot = event.position()
            self._motion.to("across", -0.34 * (spot.x() / max(1, self.width()) - 0.5))
            self._motion.to("up", 0.14 * (spot.y() / max(1, self.height()) - 0.5))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._motion.to("across", 0.0)
        self._motion.to("up", 0.0)
        super().leaveEvent(event)

    # ---- housekeeping ----------------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        if not _direct():  # while the window is being dragged the word is stretched; it is cast anew afterwards
            self._resizing = True
            self._settle.start()
        super().resizeEvent(event)

    def _settled(self) -> None:
        self._resizing = False
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.state in LIVE:
            motion.clock().add(self._breathe)

    def hideEvent(self, event) -> None:
        for job in self._jobs.values():
            job.future.cancel()
        self._jobs.clear()
        self._poll.stop()
        self._metals = {word: cast for word, cast in self._metals.items() if word == self._word}
        self._old = None
        super().hideEvent(event)

    def place(self) -> None:
        if not self.full:
            return
        plan = self._plan()
        x, y = plan.left, plan.top + 124
        for button in self.shown_buttons():
            size = button.sizeHint()
            button.setGeometry(round(x), round(y), size.width(), size.height())
            x += size.width() + 10

    # ---- where things stand ----------------------------------------------------------------

    def _plan(self) -> _Plan:
        row = tuple(button.sizeHint().width() for button in self.shown_buttons())
        key = (self.width(), self.height(), self.facts, self.state, row)
        if key == self._plan_key and self._plan_value is not None:
            return self._plan_value
        facts, wide, high = self.facts, float(self.width()), float(self.height())
        plan = _Plan()
        plan.left = _column(wide)
        plan.right = wide - plan.left
        span = plan.right - plan.left
        plan.hair = high - 240.0
        plan.top = plan.hair + 22.0
        plan.foot = high - 20.0
        plan.area_bottom = plan.hair - 10.0
        # The floor lies where the largest word, "speak.", just reaches the line above it; in a
        # tall window that leaves floor in front of the word and no hole over it.
        box = _glyphs(WORDS["idle"]).boundingRect()
        tallest = min(400.0, (span + 12.0) / (box.width() / EM)) * -box.top() / EM
        plan.floor = plan.area_top + min((plan.area_bottom - plan.area_top) * 0.775, tallest + 26.0)
        roomy = span >= 860
        plan.gap = 24.0 if roomy else 18.0
        plan.between = 26.0 if roomy else 20.0
        plan.number = 34 if roomy else 28
        number, caption = kit.font(kit.DISPLAY, plan.number, 700, spacing=-0.8), kit.font(kit.UI, 12.5)
        cols = [0.0, 0.0]
        for index, (figure, name) in enumerate(facts.figures):
            cols[index % 2] = max(cols[index % 2], kit.advance(figure, number), kit.advance(name, caption))
        plan.cols = (cols[0], cols[1])
        figures = cols[0] + (plan.between + cols[1] if len(facts.figures) > 1 else 0.0)
        rest = span - figures - 2 * (2 * plan.gap + 1.0)
        buttons = sum(row) + 10.0 * max(0, len(row) - 1)
        plan.status_w = max(buttons, self.STATUS, min(300.0, rest * 0.46))
        plan.fig_x = plan.right - figures
        plan.last_x = plan.left + plan.status_w + 2 * plan.gap + 1.0
        plan.last_w = max(80.0, plan.fig_x - 2 * plan.gap - 1.0 - plan.last_x)
        # Beside the heading: what the app says that the heading and the picture do not say already.
        plan.sentence = kit.wrap(self._aside(), kit.font(kit.UI, 14.5), plan.status_w, 3)
        named = " · ".join(part for part in languages_and_model(facts) if part)
        plan.line = kit.elide(named, kit.font(kit.UI, 13), plan.status_w)
        plan.last = kit.wrap(facts.last or NO_LAST, kit.font(kit.UI, 16), plan.last_w, 4)
        self._plan_key, self._plan_value = key, plan
        return plan

    def _aside(self) -> str:
        head = title(self.state, self.facts)
        return _sentence(head, aside(self.state, self.facts))

    def _stand(self, word: str, plan: _Plan) -> tuple[float, QPointF]:
        """How large `word` is here, and where its baseline starts."""
        box = _glyphs(word).boundingRect()
        left, top, right, bottom = box.left() / EM, box.top() / EM, box.right() / EM, box.bottom() / EM
        px = min((plan.right - plan.left + 12.0) / (right - left), (plan.floor - plan.area_top) / -top, 400.0)
        if bottom > 0.03:
            px = min(px, (plan.area_bottom - plan.floor) / bottom)
        px = max(40.0, px)
        return px, QPointF(plan.left - 6.0 - left * px, plan.floor)

    # ---- the metal -------------------------------------------------------------------------

    def _metal(self, word: str, px: float) -> _Metal | None:
        """`word` in metal for the size it has now. An older cast is given back, and a fresh
        one asked for, while the new one is being made."""
        ratio = round(self.devicePixelRatioF(), 3)
        have = self._metals.get(word)
        fresh = have is not None and have.ratio == ratio and abs(have.px - px) <= 0.015 * px
        if not fresh and not self._resizing:
            self._ask(word, px, ratio)
            have = self._metals.get(word)
        return have

    def _ask(self, word: str, px: float, ratio: float) -> None:
        job = self._jobs.get(word)
        if job is not None and job.ratio == ratio and abs(job.px - px) <= 0.015 * px:
            return
        path = QTransform.fromScale(px / EM, px / EM).map(_glyphs(word))
        box = path.boundingRect()
        area = (box.width() + 2 * MARGIN) * (box.height() + 2 * MARGIN)
        scale = min(ratio, math.sqrt(self.CAP / max(1.0, area)))
        mask, frame = _mask(path, scale, MARGIN)
        args = (mask, BEVEL * px, DOME * px, scale, 9.0, 0.24, (-frame.y(), 0.105 * px))
        if _direct():
            self._metals[word] = _Metal(px, ratio, frame, *_pour(*args))
            return
        if job is not None:
            job.future.cancel()
        self._jobs[word] = _Job(_pool().submit(_pour, *args), px, ratio, frame)
        self._poll.start()

    def _collect(self) -> None:
        for word, job in list(self._jobs.items()):
            if not job.future.done():
                continue
            del self._jobs[word]
            if job.future.cancelled() or job.future.exception() is not None:
                continue
            self._metals[word] = _Metal(job.px, job.ratio, job.frame, *job.future.result())
        if not self._jobs:
            self._poll.stop()
            self._look_ahead()
        self._trim()
        self.update()

    def _look_ahead(self) -> None:
        """Cast the words that are likely to be wanted next, one after the other, while nothing else is going on."""
        if _direct() or self._resizing or not self.full or not self.isVisible() or self._word is None:
            return
        plan = self._plan()
        for word in AHEAD[self.state]:
            self._metal(word, self._stand(word, plan)[0])
            if self._jobs:
                return

    def _wanted(self) -> str:
        """The word for what is going on now."""
        return COPIED if self.state == "done" and self.facts.copied else WORDS[self.state]

    def _trim(self) -> None:
        keep = {self._word, self._wanted(), *AHEAD[self.state]}
        for word in [word for word in self._metals if word not in keep]:
            del self._metals[word]

    def _follow(self, plan: _Plan) -> None:
        """Change the word when the state asks for another one and its metal is there."""
        target = self._wanted()
        if target == self._word:
            return
        if self._metal(target, self._stand(target, plan)[0]) is None:
            return  # it is being cast; the word on show stays until then
        self._old = (self._metals[self._word], self._word) if self._word in self._metals else None
        self._word = target
        self._trim()
        self._motion.set("turn", 0.0)
        self._motion.to("turn", 1.0)
        if not self._jobs:
            self._look_ahead()

    def _lit(self, cast: _Metal, sweep: float = 0.0) -> QImage:
        """`cast` under the studio lights as they are now."""
        moving = motion.clock().enabled
        glow = min(1.0, max(0.0, self._motion["glow"]))
        across, up = self._motion["across"] + sweep, self._motion["up"]
        wave = (0.5 + 2.6 * self._heard) * glow if moving else 0.0
        how = (round(glow, 2), round(across, 3), round(up, 3), round(wave, 2), round(self._time, 3) if wave else 0.0)
        if cast.image is not None and how == cast.lit:
            return cast.image
        if cast.image is not None and not motion.clock().manual:
            now = time.perf_counter()
            if now - cast.at < 0.03:  # lit a moment ago: this frame keeps that picture
                if not self._again.isActive():
                    self._again.start()
                return cast.image
            cast.at = now
        scale = cast.cast.scale
        cast.image = cast.cast.light(_table(glow), across, up, wave * scale, self._time, scale)
        cast.lit = how
        return cast.image

    def _mirror(self, cast: _Metal, image: QImage) -> QImage | None:
        """`image` as the polished floor shows it: on its head under the line it stands on, fading out."""
        if cast.mirror is not None and cast.mirrored == cast.lit:
            return cast.mirror
        scale = cast.cast.scale
        row = min(image.height(), round(-cast.frame.y() * scale))
        depth = min(row, round(0.24 * cast.px * scale))
        if depth < 4:
            return None
        strip = image.copy(0, row - depth, image.width(), depth)
        strip = strip.flipped(Qt.Orientation.Vertical) if hasattr(strip, "flipped") else strip.mirrored(False, True)
        painter = QPainter(strip)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        fade = QLinearGradient(0, 0, 0, depth)
        fade.setColorAt(0.0, QColor(0, 0, 0, 92))
        fade.setColorAt(0.5, QColor(0, 0, 0, 26))
        fade.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(strip.rect(), fade)
        painter.end()
        cast.mirror, cast.mirrored = strip, cast.lit
        return strip

    def _show(self, painter: QPainter, cast: _Metal, image: QImage, px: float, start: QPointF) -> None:
        """The metal in its place, opaque. A word that was cast with a floor under it stands on it:
        the floor mirrors it faintly and is dark where the strokes touch it."""
        grow = px / cast.px
        frame = cast.frame
        target = QRectF(start.x() + frame.x() * grow, start.y() + frame.y() * grow,
                        frame.width() * grow, frame.height() * grow)
        painter.drawImage(target.translated(0, 0.027 * px), cast.shadow)
        if cast.contact is not None:
            unit = grow / cast.cast.scale
            mirror = self._mirror(cast, image)
            if mirror is not None:
                painter.drawImage(QRectF(target.x(), start.y(), target.width(), mirror.height() * unit), mirror)
            painter.drawImage(QRectF(target.x(), start.y() - 1.0, target.width(), cast.contact.height() * unit),
                              cast.contact)
        painter.drawImage(target, image)

    def _edge(self, plan: _Plan, share: float) -> float:
        """Where the edge of light is, on the floor line, when it has passed `share` of the way across."""
        lean = LEAN * (plan.floor - plan.area_top + 60.0)
        return plan.left - 40.0 - lean + (plan.right - plan.left + 80.0 + 2 * lean) * share

    def _side(self, plan: _Plan, edge: float, passed: bool) -> QPainterPath:
        """The part of the page the light has passed (`passed`), or has yet to reach. The edge leans."""
        top, bottom = 0.0, float(self.height())
        upper, lower = edge + LEAN * (plan.floor - top), edge + LEAN * (plan.floor - bottom)
        far = -10.0 if passed else self.width() + 10.0
        shape = QPainterPath()
        shape.addPolygon(QPolygonF([QPointF(far, top), QPointF(upper, top), QPointF(lower, bottom), QPointF(far, bottom)]))
        shape.closeSubpath()
        return shape

    # ---- painting --------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        if self.full:
            self._paint_home(painter)
        else:
            self._paint_ribbon(painter)
        painter.end()

    def _paint_home(self, painter: QPainter) -> None:
        plan = self._plan()
        wide, high = float(self.width()), float(self.height())
        ground = QLinearGradient(0, 0, 0, high)
        ground.setColorAt(0.0, QColor(PEARL))
        ground.setColorAt(0.62, QColor("#ECEEF2"))
        ground.setColorAt(1.0, QColor(FLOOR))
        painter.fillRect(QRectF(0, 0, wide, high), ground)
        # The studio floor meets the wall behind the word.
        depth = max(60.0, min(130.0, plan.hair - plan.floor + 26.0))
        floor = QLinearGradient(0, plan.floor, 0, plan.floor + depth)
        floor.setColorAt(0.0, QColor(255, 255, 255, 0))
        floor.setColorAt(0.08, QColor(255, 255, 255, 165))
        floor.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(0, plan.floor, wide, depth), floor)

        self._follow(plan)
        turn = min(1.0, max(0.0, self._motion["turn"]))
        glow = min(1.0, max(0.0, self._motion["glow"]))
        if self._word is not None:
            px, start = self._stand(self._word, plan)
            cast = self._metal(self._word, px)
            box = _glyphs(self._word).boundingRect()
            middle = start.x() + (box.left() + box.right()) / 2 / EM * px
            reach = box.width() / EM * px
            self._paint_floor_light(painter, middle, reach, plan.floor, glow, turn)
        # One word gives way to the next behind an edge of light that passes over the floor: the
        # new word stands where the light has been, the old one where it has yet to come. Both
        # are solid metal all the while.
        passing = turn < 1.0
        edge = self._edge(plan, turn)
        if not passing:
            self._old = None
        elif self._old is not None:
            old, word = self._old
            was, stood = self._stand(word, plan)
            if old.image is not None:
                painter.save()
                painter.setClipPath(self._side(plan, edge, False))
                self._show(painter, old, old.image, was, stood)
                painter.restore()
        if self._word is not None and cast is not None:
            image = self._lit(cast, 0.5 * (1.0 - turn) ** 2)
            painter.save()
            if passing:
                painter.setClipPath(self._side(plan, edge, True))
            self._show(painter, cast, image, px, start)
            painter.restore()
            if passing:
                self._paint_edge(painter, plan, edge, turn, plan.floor + box.top() / EM * px - 18.0)

        self._paint_lead(painter, plan)
        self._paint_columns(painter, plan)
        if turn >= 1.0 and not self._jobs:
            self._look_ahead()

    def _paint_edge(self, painter: QPainter, plan: _Plan, edge: float, share: float, top: float) -> None:
        """The light itself: a bright bar along the edge, from the top of the word to the floor in
        front of it. It hides the place where the two words meet."""
        strength = min(1.0, 1.6 * math.sin(math.pi * min(1.0, max(0.0, share))))
        if strength <= 0.01:
            return
        half, bottom = 44.0, plan.floor + 46.0
        top -= 26.0
        height, ratio = bottom - top, self.devicePixelRatioF()
        beam = QImage(max(1, round(2 * half * ratio)), max(1, round(height * ratio)),
                      QImage.Format.Format_ARGB32_Premultiplied)
        beam.setDevicePixelRatio(ratio)
        beam.fill(Qt.GlobalColor.transparent)
        brush = QPainter(beam)
        bar = QLinearGradient(0.0, 0.0, 2 * half, 0.0)
        bar.setColorAt(0.0, QColor(255, 255, 255, 0))
        bar.setColorAt(0.38, QColor(255, 255, 255, round(150 * strength)))
        bar.setColorAt(0.5, QColor(255, 255, 255, round(245 * strength)))
        bar.setColorAt(0.62, QColor(255, 255, 255, round(150 * strength)))
        bar.setColorAt(1.0, QColor(255, 255, 255, 0))
        brush.fillRect(QRectF(0.0, 0.0, 2 * half, height), bar)
        # The light dies away above the word and on the floor in front of it: nothing boxes it in.
        fade = QLinearGradient(0.0, 0.0, 0.0, height)
        fade.setColorAt(0.0, QColor(0, 0, 0, 0))
        fade.setColorAt(0.24, QColor(0, 0, 0, 255))
        fade.setColorAt(0.74, QColor(0, 0, 0, 255))
        fade.setColorAt(1.0, QColor(0, 0, 0, 0))
        brush.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        brush.fillRect(QRectF(0.0, 0.0, 2 * half, height), fade)
        brush.end()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(edge, plan.floor)
        painter.shear(-LEAN, 0.0)
        painter.drawImage(QPointF(-half, top - plan.floor), beam)
        painter.restore()

    def _paint_floor_light(self, painter: QPainter, middle: float, reach: float, floor: float,
                           glow: float, turn: float) -> None:
        """Under the word: its soft shadow on the floor, and the red light while the microphone is on."""
        there = min(1.0, turn * 1.4)
        if glow < 0.99:
            pool = QRadialGradient(QPointF(middle, floor + 16), reach * 0.58)
            pool.setColorAt(0.0, QColor(20, 24, 34, round(70 * (1 - glow) * there)))
            pool.setColorAt(0.6, QColor(20, 24, 34, round(18 * (1 - glow) * there)))
            pool.setColorAt(1.0, QColor(20, 24, 34, 0))
            painter.save()
            painter.translate(0, floor + 16)
            painter.scale(1.0, 0.085)
            painter.translate(0, -(floor + 16))
            painter.fillRect(QRectF(middle - reach, floor - reach, 2 * reach, 2 * reach + 32), pool)
            painter.restore()
        if glow > 0.01:
            strength = glow * (0.72 + 0.5 * min(1.0, self._heard))
            light = QRadialGradient(QPointF(middle, floor + 20), reach * 0.72)
            light.setColorAt(0.0, QColor(255, 45, 45, round(min(255, 120 * strength))))
            light.setColorAt(0.45, QColor(255, 45, 45, round(min(255, 38 * strength))))
            light.setColorAt(1.0, QColor(255, 45, 45, 0))
            painter.save()
            painter.translate(0, floor + 20)
            painter.scale(1.0, 0.26)
            painter.translate(0, -(floor + 20))
            painter.fillRect(QRectF(middle - reach, floor - reach, 2 * reach, 2 * reach + 40), light)
            painter.restore()

    def _paint_lead(self, painter: QPainter, plan: _Plan) -> None:
        line = min(1.0, max(0.0, self._motion["line"]))
        if self._lead_old is not None and line < 1.0:
            # The line rolls over: the old one leaves upwards as the new one comes up under it, so
            # there is never no line and never half of one sentence beside half of another. The
            # one that leaves dims on its way out; one of the two is always plain to read.
            band = QRectF(0.0, plan.lead - 44.0, float(self.width()), 64.0)
            leaving = min(1.0, max(0.0, (line - 0.15) / 0.6))
            coming = min(1.0, line / 0.45)
            painter.save()
            painter.setClipRect(band)
            for parts, lift, alpha, down in (
                    (self._lead_old, -line, 1.0 - leaving * leaving * (3.0 - 2.0 * leaving), 0.0),
                    (self._lead_now, 1.0 - line, coming * coming * (3.0 - 2.0 * coming), self._motion["key"])):
                painter.save()
                painter.translate(0.0, 48.0 * lift)  # a little more than the line is high
                self._write_lead(painter, plan, parts, alpha, down)
                painter.restore()
            painter.restore()
        else:
            self._lead_old = None
            self._write_lead(painter, plan, self._lead_now, 1.0, self._motion["key"])
        # What the key does besides, said once and quietly, beside the line that names it.
        if self._lead_now[-1] == "and" and self.facts.hint and self._lead_old is None:
            face = kit.font(kit.UI, 13)
            room = plan.right - plan.left - self._lead_width(self._lead_now, 1.0) - 40.0
            if room >= 250:
                rows = []
                for part in self.facts.hint.splitlines():
                    rows += kit.wrap(part, face, min(room, 380.0))
                if len(rows) <= 3:
                    y = plan.lead - 6.0 - (len(rows) - 1) * 9.0
                    for index, row in enumerate(rows):
                        kit.text(painter, plan.right, y + index * 18.0, row, face, FAINT, "r")

    def _lead_width(self, parts: tuple, unit: float) -> float:
        face = kit.font(kit.DISPLAY, 34 * unit, 500, spacing=-0.4)
        widths = [_key_width(self.facts.key, unit) if part is KEY else kit.advance(part, face) for part in parts]
        return sum(widths) + 14.0 * unit * (len(parts) - 1)

    def _write_lead(self, painter: QPainter, plan: _Plan, parts: tuple, alpha: float, down: float) -> None:
        unit = min(1.0, (plan.right - plan.left) / max(1.0, self._lead_width(parts, 1.0)))
        face = kit.font(kit.DISPLAY, 34 * unit, 500, spacing=-0.4)
        x = plan.left
        painter.setOpacity(alpha)
        for part in parts:
            if part is KEY:
                width = _key_width(self.facts.key, unit)
                _key(painter, QRectF(x, plan.lead - 34.0 * unit, width, 46.0 * unit), self.facts.key, down)
            else:
                width = kit.text(painter, x, plan.lead, part, face, INK)
            x += width + 14.0 * unit
        painter.setOpacity(1.0)

    def _paint_columns(self, painter: QPainter, plan: _Plan) -> None:
        facts, top = self.facts, plan.top
        painter.fillRect(QRectF(plan.left, plan.hair, plan.right - plan.left, 1), QColor(HAIR))
        # What the app is doing. The buttons stand under these lines.
        _state_glyph(painter, QPointF(plan.left + 7, top + 13), self.state)
        kit.text(painter, plan.left + 22, top + 20, title(self.state, self.facts), kit.font(kit.DISPLAY, 21, 700), INK)
        body = kit.font(kit.UI, 14.5)
        for index, row in enumerate(plan.sentence):
            kit.text(painter, plan.left, top + 46 + index * 21, row, body, MUTED)
        kit.text(painter, plan.left, top + 48 + len(plan.sentence) * 21, plan.line, kit.font(kit.UI, 13), FAINT)
        # The last dictation.
        rule = plan.left + plan.status_w + plan.gap
        painter.fillRect(QRectF(rule, top, 1, 164), QColor(HAIR))
        kit.text(painter, plan.last_x, top + 16, "Last dictation", kit.font(kit.UI, 13, 600), FAINT)
        said = kit.font(kit.UI, 16)
        for index, row in enumerate(plan.last):
            kit.text(painter, plan.last_x, top + 46 + index * 24, row, said, INK if facts.last else MUTED)
        if facts.last and facts.last_words:
            count = f"{facts.last_words:,} word{'' if facts.last_words == 1 else 's'}"
            kit.text(painter, plan.last_x, top + 160, count, kit.font(kit.UI, 12.5), FAINT)
        # The figures, two by two.
        rule = plan.fig_x - plan.gap - 1
        painter.fillRect(QRectF(rule, top, 1, 164), QColor(HAIR))
        number, caption = kit.font(kit.DISPLAY, plan.number, 700, spacing=-0.8), kit.font(kit.UI, 12.5)
        for index, (figure, name) in enumerate(facts.figures):
            x = plan.fig_x + (plan.cols[0] + plan.between if index % 2 else 0.0)
            y = top + (index // 2) * 80
            kit.text(painter, x - 1, y + 34, figure, number, INK)
            kit.text(painter, x, y + 54, name, caption, FAINT)
        _last_line(painter, plan.left, plan.right, plan.foot, facts)

    def _paint_ribbon(self, painter: QPainter) -> None:
        """Above the history and the first-run guide: what is going on, in one strip."""
        wide, high = float(self.width()), float(self.height())
        painter.fillRect(QRectF(0, 0, wide, high), QColor(PEARL))
        painter.fillRect(QRectF(0, high - 1, wide, 1), QColor(HAIR))
        if high < 40:
            return
        left = _column(wide)
        right = wide - left
        glow = min(1.0, max(0.0, self._motion["glow"]))
        # The whistle in metal at the far end. Small letters make poor mirrors; its round body does not.
        side = min(60.0, high - 20.0)
        cast = self._small_cast(side)
        start = QPointF(right - side + 2.0, (high - side) / 2 - 1.0)
        wave = (0.25 + 0.9 * self._heard) * glow if motion.clock().enabled else 0.0
        how = (round(glow, 2), round(wave, 2), round(self._time, 3) if wave else 0.0)
        if cast.image is None or cast.lit != how:
            scale = cast.cast.scale
            cast.image = cast.cast.light(_table(glow), 0.0, 0.0, wave * scale, self._time, scale)
            cast.lit = how
        if glow > 0.01:  # the red light on the floor under it
            light = QRadialGradient(QPointF(start.x() + side * 0.5, high - 16.0), side * 1.05)
            light.setColorAt(0.0, QColor(255, 45, 45, round(110 * glow)))
            light.setColorAt(1.0, QColor(255, 45, 45, 0))
            painter.save()
            painter.translate(0, high - 16.0)
            painter.scale(1.0, 0.22)
            painter.translate(0, -(high - 16.0))
            painter.fillRect(QRectF(start.x() - side * 1.5, high - 16.0 - side * 2, side * 4, side * 4), light)
            painter.restore()
        self._show(painter, cast, cast.image, side, start)
        room = start.x() - 28.0 - left
        _state_glyph(painter, QPointF(left + 7, high * 0.5 - 11), self.state)
        kit.text(painter, left + 22, high * 0.5 - 4, title(self.state, self.facts), kit.font(kit.DISPLAY, 21, 700), INK)
        body = kit.font(kit.UI, 14.5)
        said = self._aside()
        if self.state in LIVE:  # no picture here says how the recording ends: the words do
            how = " ".join(self.facts.key if part is KEY else part for part in _finish(self.facts))
            said = f"{how} {said}".strip()
        kit.text(painter, left, high * 0.5 + 20, kit.elide(said, body, max(60.0, room)), body, MUTED)

    def _small_cast(self, side: float) -> _Metal:
        ratio = round(self.devicePixelRatioF(), 3)
        key = (round(side, 1), ratio)
        if key not in self._small:
            self._small.clear()
            path = marks.whistle(QRectF(0, 0, side, side))
            fine = ratio * 2.0  # cast finer than the screen: a small mirror needs it
            mask, frame = _mask(path, fine, side * 0.14)
            self._small[key] = _Metal(side, ratio, frame, *_pour(mask, side * 0.05, side * 0.13, fine, side * 0.035, 0.34))
        return self._small[key]


class ChromePill(PillLook):
    """A chrome rim round a black window: a sign for the state, the words, and red bars for the voice."""

    HEIGHT = 60
    BARS = (0.30, 0.55, 0.85, 0.60, 1.0, 0.70, 0.40, 0.75, 0.50, 0.25)

    @staticmethod
    def _face() -> QFont:
        return kit.font(kit.UI, 15, 600)

    @staticmethod
    def _chip_face() -> QFont:
        return kit.font(kit.UI, 11, 700, spacing=0.4)

    @staticmethod
    def _sign(facts: PillFacts) -> bool:
        return facts.state != "info"

    @staticmethod
    def _bars(facts: PillFacts) -> bool:
        return facts.meter and facts.mode == "level" and facts.state in LIVE

    def width(self, facts: PillFacts) -> int:
        width = 10 + 16 + 14 + kit.advance(facts.text, self._face()) + 18
        if self._sign(facts):
            width += 28
        if self._bars(facts):
            width += 16 + 72
        if facts.chip:
            width += 12 + kit.advance(facts.chip, self._chip_face()) + 16
        return math.ceil(width)

    def paint(self, painter: QPainter, rect: QRectF, facts: PillFacts) -> None:
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        live = facts.state in LIVE
        body = QRectF(rect.x() + 5, rect.y() + 3, rect.width() - 10, 50)
        _band(50.0, 25.0, 11.0, 22.0, _ratio(painter), live, 0.5).draw(painter, body, drop=4.0)
        inner = body.adjusted(8, 8, -8, -8)
        kit.rounded(painter, inner, inner.height() / 2, NIGHT)
        middle = inner.center().y()
        x, end = inner.left() + 14, inner.right() - 18
        if facts.chip:
            face = self._chip_face()
            width = kit.advance(facts.chip, face) + 16
            chip = QRectF(end - width + 6, middle - 10, width, 20)
            kit.rounded(painter, chip.adjusted(0.5, 0.5, -0.5, -0.5), 10, None, "#6B707B", 1.0)
            kit.text(painter, chip.center().x(), middle + 4, facts.chip, face, "#DADDE3", "c")
            end = chip.left() - 12
        if self._bars(facts):
            start = end - 72
            hot = QColor("#FFFFFF") if facts.clipping else QColor(RED)
            for index, share in enumerate(self.BARS):
                swing = 0.75 + 0.25 * math.sin(facts.phase * 9.0 + index * 1.7)
                tall = 4.0 + 17.0 * share * (0.16 + 0.84 * min(1.0, facts.level * swing))
                kit.rounded(painter, QRectF(start + index * 7.6, middle - tall / 2, 3.6, tall), 1.8, hot)
            end = start - 16
        if self._sign(facts):
            self._paint_sign(painter, QPointF(x + 9, middle), facts)
            x += 28
        face = self._face()
        kit.text(painter, x, middle + 5.5, kit.elide(facts.text, face, max(0.0, end - x + 2)), face, "#FFFFFF")

    @staticmethod
    def _paint_sign(painter: QPainter, centre: QPointF, facts: PillFacts) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        box = QRectF(centre.x() - 12, centre.y() - 12, 24, 24)
        if facts.state == "listening":
            painter.setBrush(kit.tone(RED, 0.28))
            painter.drawEllipse(centre, 8.0 + 3.0 * min(1.0, facts.level), 8.0 + 3.0 * min(1.0, facts.level))
            painter.setBrush(QColor(RED))
            painter.drawEllipse(centre, 4.5, 4.5)
        elif facts.state == "handsfree":  # the dot is held in a ring: the microphone stays on by itself
            painter.setBrush(QColor(RED))
            painter.drawEllipse(centre, 3.6, 3.6)
            painter.setPen(QPen(QColor(RED), 1.7))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(centre, 8.2, 8.2)
        elif facts.state == "working":
            marks.dots(painter, box.adjusted(-2, -2, 2, 2), "#FFFFFF", facts.phase * 3.2 % 3)
        elif facts.state == "done":
            first, turn, last = (QPointF(centre.x() - 6.5, centre.y() + 0.5), QPointF(centre.x() - 2, centre.y() + 5),
                                 QPointF(centre.x() + 7, centre.y() - 5))
            tick = QPainterPath(first)
            near = min(1.0, max(0.0, facts.tick / 0.4))
            tick.lineTo(first + (turn - first) * near)
            if facts.tick > 0.4:
                tick.lineTo(turn + (last - turn) * min(1.0, (facts.tick - 0.4) / 0.6))
            painter.setPen(QPen(QColor("#FFFFFF"), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
        elif facts.state == "problem":
            marks.warning(painter, box, "#FF5A5A")


class ChromeNav(NavLook):
    """Plain words; the place on show is heavier and stands on a short ink line. Red is kept for
    the time the microphone is on."""

    def paint_bar(self, painter: QPainter, nav, at: float, span: float) -> None:
        line = nav.height() - 11.0
        window = nav.window()
        if window is None or not window.inherits("QMainWindow"):  # the tabs of a dialog stand on a rule
            painter.fillRect(QRectF(0, line + 3.0, nav.width(), 1), QColor(HAIR))
        chosen = getattr(nav, "chosen", lambda: None)()
        if chosen is not None:
            width = max(12.0, span - 30.0)
            kit.rounded(painter, QRectF(at - width / 2, line, width, 3), 1.5, INK)

    def paint_note(self, painter: QPainter, note, hover: float, chosen: float, focus: bool) -> None:
        rect = QRectF(note.rect())
        chosen = min(1.0, max(0.0, chosen))
        if not note.isEnabled():
            colour = QColor("#9096A1")
        else:
            colour = kit.blend(kit.blend(MUTED, INK, hover), INK, chosen)
        face = kit.font(kit.UI, 15, 500 + 20 * round(10 * chosen))
        width = kit.text(painter, rect.center().x(), rect.height() - 23.0, note.text(), face, colour, "c")
        if hover > 0.01 and chosen < 0.5 and note.isEnabled():  # a tool, or a place to go to: the line is offered
            reach = width * hover
            kit.rounded(painter, QRectF(rect.center().x() - reach / 2, rect.height() - 11.0, reach, 2), 1.0,
                        kit.tone(EDGE, hover))
        if focus:
            kit.focus_ring(painter, rect.adjusted(5, 13, -5, -15), 8, INK)


class Chrome(Design):
    id = "chrome"
    label = "Chrome"
    blurb = "One word in liquid chrome on a pale studio floor. Your voice moves the metal."
    nav = ChromeNav()
    pill = ChromePill()
    FOOT = 44

    def __init__(self):
        self._pixmaps: dict[tuple, QPixmap] = {}
        self._whistles: dict[tuple, tuple] = {}

    def palette(self, appearance: str = "dark") -> theme.Palette:
        return PALETTE

    def stylesheet(self, palette: theme.Palette) -> str:
        """The headings of the other pages and of the dialogs in the face the home page is set in."""
        face = f"'{kit.DISPLAY}', 'Segoe UI', sans-serif"
        return theme.stylesheet(palette) + f"""
QLabel#title {{ font-family: {face}; font-size: 38px; font-weight: 700; }}
QLabel#display, QLabel#hero {{ font-family: {face}; font-size: 27px; font-weight: 700; }}
QLabel#statValue {{ font-family: {face}; font-weight: 700; }}
QLabel#keycap {{ font-family: '{kit.UI}', 'Segoe UI', sans-serif; font-weight: 700; }}
"""

    def scene(self, host) -> Scene:
        return ChromeScene(host)

    def paint_foot(self, painter: QPainter, rect: QRectF, facts: Facts) -> None:
        """Under the first-run guide: the same last line as on the home page."""
        painter.fillRect(rect, QColor(PEARL))
        left = _column(rect.width())
        _last_line(painter, rect.x() + left, rect.right() - left, rect.bottom() - 19.0, facts)

    # ---- the mark --------------------------------------------------------------------------

    def mark(self, painter: QPainter, rect: QRectF, recording: bool = False) -> None:
        """A whistle on an ink tile; chrome where there is room for it. While the microphone is on,
        and only then, the tile is red and the whistle plain white."""
        side = rect.width()
        ground = QLinearGradient(rect.topLeft(), rect.bottomRight())
        ground.setColorAt(0.0, QColor("#FF4B3A" if recording else "#30333B"))
        ground.setColorAt(1.0, QColor("#D80F2A" if recording else "#0B0C0F"))
        kit.rounded(painter, rect, side * 0.225, ground)
        inner = rect.adjusted(side * 0.10, side * 0.10, -side * 0.10, -side * 0.10)
        if side < 100:
            painter.fillPath(marks.whistle(inner, simple=True), QColor("#FFFFFF"))
            return
        shine = QLinearGradient(rect.topLeft(), rect.bottomLeft())  # light from above on the tile
        shine.setColorAt(0.0, QColor(255, 255, 255, 60 if recording else 34))
        shine.setColorAt(0.5, QColor(255, 255, 255, 0))
        kit.rounded(painter, rect, side * 0.225, shine)
        if recording:
            painter.fillPath(marks.whistle(inner), QColor("#FFFFFF"))
            return
        ratio = _ratio(painter)
        key = (round(side, 1), ratio)
        if key not in self._whistles:
            if len(self._whistles) > 12:
                self._whistles.clear()
            path = marks.whistle(QRectF(0, 0, inner.width(), inner.height()))
            cast, frame = metal.cast_path(path, ratio, side * 0.045, side * 0.12, side * 0.12)
            self._whistles[key] = (cast.light(_table(0.0)),
                                   cast.shadow(side * 0.03 * ratio, 0.45), frame)
        image, shadow, frame = self._whistles[key]
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        target = frame.translated(inner.topLeft())
        painter.drawImage(target.translated(0, side * 0.027), shadow)
        painter.drawImage(target, image)
        painter.restore()

    def pixmap(self, size: int = 64, recording: bool = False) -> QPixmap:
        key = (int(size), bool(recording))
        if key not in self._pixmaps:
            self._pixmaps[key] = super().pixmap(size, recording)
        return self._pixmaps[key]

    # ---- buttons and keys ------------------------------------------------------------------

    def button_size(self, button, words: float, line: float) -> QSize:
        side = 13 if button.objectName() == "ghost" else 20
        return QSize(round(words + 2 * side), max(38, round(line + 18)))

    def paint_button(self, painter: QPainter, button, hover: float, press: float, light: float) -> bool:
        look = button.objectName()
        rect = QRectF(button.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        centre = rect.center()
        painter.translate(centre)
        painter.scale(1 - 0.035 * press, 1 - 0.035 * press)
        painter.translate(-centre)
        radius = rect.height() / 2
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        edge, ring, shine = None, INK, 0.0
        if not button.isEnabled():
            fill = QColor("#D9DCE2") if look == "primary" else QColor(0, 0, 0, 0)
            edge = None if look in ("primary", "ghost") else QColor(HAIR)
            text = QColor("#7C818C")
        elif button.property("stop"):
            fill, text, ring, shine = kit.blend(STOP, "#C0101E", hover), QColor("#FFFFFF"), "#FFFFFF", 0.22
        elif button.isCheckable() and button.isChecked():
            fill, edge, text = QColor(PALETTE.accent_soft), QColor(INK), QColor(INK)
        elif look == "primary":
            fill, text = kit.blend(INK, PALETTE.accent_hover, hover), QColor("#FFFFFF")
            ring, shine = "#FFFFFF", 0.20
        elif look == "ghost":
            fill, text = kit.tone(PALETTE.accent_soft, 0.9 * hover), kit.blend(MUTED, INK, hover)
        else:
            fill = kit.blend(QColor(255, 255, 255, 190), "#FFFFFF", hover)
            edge, text = kit.blend(EDGE, INK, hover), QColor(INK)
        painter.fillPath(shape, fill)
        if shine and hover > 0.01:  # a light under the pointer
            glow = QRadialGradient(QPointF(light, centre.y()), rect.height() * 1.6)
            glow.setColorAt(0.0, QColor(255, 255, 255, round(255 * shine * hover)))
            glow.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillPath(shape, glow)
        if edge is not None:
            painter.setPen(QPen(edge, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)
        if button.keyboard_focus:
            kit.focus_ring(painter, rect.adjusted(3, 3, -3, -3), radius - 3, ring)
        face = button._font() if hasattr(button, "_font") else QFont(button.font())
        painter.setPen(text)
        painter.setFont(face)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, button.text())
        return True

    def paint_keycap(self, painter: QPainter, key, down: float, hover: float) -> bool:
        rect = QRectF(key.rect())
        _key(painter, QRectF(rect.x() + 2, rect.y() + 1, rect.width() - 4, rect.height() - 6), key.text(), down, hover)
        return True


DESIGN = Chrome()
