"""Terminal: an airport sign system. One sign colour, white type at the size of a gate number.

The home page is a sign in bands. The top band says what to do, or what is happening, in
the largest type the window has room for; an arrow at its edge points where the words go.
While the microphone is on, that band turns to night and the voice is counted in squares;
when something has stopped it turns to the red a sign keeps for that. Under it stand the
state with the buttons that belong to it, the last dictation on a white plate, the figures,
and a dark foot. A change of state crosses the top band from left to right, the way the
arrow points.

Every colour is derived from the few at the top, so another sign colour is a change there.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

from .. import motion, theme
from . import base, kit, marks
from .base import Design, Facts, NavLook, PillFacts, PillLook, Scene

# The sign, type on it, the sign while the microphone is on, and type then.
SIGN, INK, NIGHT, LIVE = "#0A6B4E", "#FFFFFF", "#07130F", "#4DF0AE"
DEEP = "#000000"                      # the sign is mixed with this for panels and wells
PAPER, PRINT = "#FFFFFF", "#0B1F17"   # the plate the last dictation is printed on, and its type
GOOD, NOTICE, ALERT = "#B9F6D2", "#FFDCA8", "#FFD0D0"
CLIP = "#FF7A7A"                      # the level blocks when the microphone is overdriven
HALT = "#A3262C"                      # the field of a sign that says stop: the top band while something is wrong


def _mix(first: str, second: str, share: float) -> str:
    return kit.blend(first, second, share).name()


SOFT = _mix(SIGN, INK, 0.84)          # second-rank type on the sign
WEAK = _mix(SIGN, INK, 0.56)          # what cannot be used now
NIGHT_SOFT = _mix(NIGHT, INK, 0.78)   # second-rank type on the night bands
PRINT_SOFT = _mix(PAPER, PRINT, 0.70)

PALETTE = theme.Palette(
    "dark", window=SIGN, surface=_mix(SIGN, DEEP, 0.26), raised=_mix(SIGN, DEEP, 0.14), sunken=_mix(SIGN, DEEP, 0.21),
    border=_mix(SIGN, INK, 0.24), border_strong=_mix(SIGN, INK, 0.56), text=INK, muted=_mix(SIGN, INK, 0.86),
    faint=_mix(SIGN, INK, 0.80), accent=INK, accent_hover=_mix(SIGN, INK, 0.88), accent_text=SIGN,
    accent_soft=_mix(SIGN, INK, 0.07), success=GOOD, warning=NOTICE, danger=ALERT)

T, D = kit.UI, kit.DISPLAY
RULE = 2.0                                     # the lines between the bands
NAV_SIDE, NAV_WIDTH, NAV_PAD = 22, 1120, 15    # as widgets.StringNav sets out the names of the places

_GLYPHS = {"idle": marks.keypress, "loading": marks.dots, "listening": marks.mic, "handsfree": marks.mic,
           "working": marks.dots, "done": marks.check, "problem": marks.warning}
_BADGES = dict(_GLYPHS, idle=marks.check)      # beside the state's name: at rest, all is well
_SIGNS = {"mic": marks.mic, "check": marks.check}  # a button's "sign" property: the pictogram of what it does
_WAYS = {  # what the key does in each shortcut mode: (on the plate, in bold, in plain)
    "hold_or_double_tap": (("up", "Let go", "written where the cursor is"), ("×2", "Double-tap", "hands-free"),
                           ("Esc", "Escape", "cancels")),
    "hold_or_toggle": (("up", "Let go", "written where the cursor is"), ("×1", "Tap once", "keeps recording"),
                       ("Esc", "Escape", "cancels")),
    "toggle": (("×1", "Press again", "finishes"), ("Esc", "Escape", "cancels")),
    "push_to_talk": (("up", "Let go", "written where the cursor is"), ("Esc", "Escape", "cancels")),
}
CLOSING = ("Closing this window keeps dictation in the tray. Use the tray menu to quit.",
           "Closing this window keeps dictation in the tray.")


def _margin(width: float) -> float:
    """Where the first name in the navigation starts: the sign's own words start there too."""
    return float(max(NAV_SIDE, (int(width) - NAV_WIDTH) // 2) + NAV_PAD)


def _plate(painter: QPainter, rect: QRectF, glyph, ground, ink, **more) -> None:
    """A pictogram on its square plate."""
    painter.save()
    kit.rounded(painter, rect, max(2.0, rect.width() * 0.06), ground)
    glyph(painter, rect, ink, **more)
    painter.restore()


def _code(painter: QPainter, rect: QRectF, code: str, ground, ink) -> None:
    """A plate with a few letters on it, as a gate has."""
    kit.rounded(painter, rect, max(2.0, rect.height() * 0.09), ground)
    face = kit.font(T, rect.height() * (0.50 if len(code) < 3 else 0.42), 700)
    kit.text(painter, rect.center().x(), rect.center().y() + face.pixelSize() * 0.36, code, face, ink, "c")


def _release(painter: QPainter, rect: QRectF, colour) -> None:
    """The key let go: marks.keypress with its arrow turned round, leaving the key."""
    side, x, y = rect.width(), rect.x(), rect.y()
    painter.setPen(QPen(QColor(colour), side * 0.085, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(x + side * 0.22, y + side * 0.56, side * 0.56, side * 0.26), side * 0.05, side * 0.05)
    painter.drawLine(QPointF(x + side * 0.5, y + side * 0.17), QPointF(x + side * 0.5, y + side * 0.44))
    head = QPainterPath()
    head.moveTo(x + side * 0.36, y + side * 0.30)
    head.lineTo(x + side * 0.5, y + side * 0.16)
    head.lineTo(x + side * 0.64, y + side * 0.30)
    painter.drawPath(head)


def _stop(painter: QPainter, rect: QRectF, colour, grow: float = 0.0) -> None:
    """The square that means stop."""
    half = rect.width() * (0.17 + 0.03 * grow)
    painter.fillRect(QRectF(rect.center().x() - half, rect.center().y() - half, 2 * half, 2 * half), QColor(colour))


def _tick(painter: QPainter, rect: QRectF, colour, done: float) -> None:
    """The check mark, drawn as far as `done` (0..1) says."""
    if done >= 0.999:
        marks.check(painter, rect, colour)
        return
    side, x, y = rect.width(), rect.x(), rect.y()
    start, corner, end = (QPointF(x + side * 0.24, y + side * 0.52), QPointF(x + side * 0.43, y + side * 0.70),
                          QPointF(x + side * 0.77, y + side * 0.31))
    down, up = min(1.0, done / 0.34), max(0.0, (done - 0.34) / 0.66)
    if down <= 0.0:
        return
    path = QPainterPath(start)
    path.lineTo(start + (corner - start) * down)
    if up > 0.0:
        path.lineTo(corner + (end - corner) * up)
    painter.setPen(QPen(QColor(colour), side * 0.12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                        Qt.PenJoinStyle.MiterJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def _title(facts: Facts, state: str) -> str:
    return base.title(state, facts)  # "Copied" when the text waits on the clipboard


def _said(facts: Facts, state: str) -> str:
    """The sentence beside the state's name: what the sign above does not say (base.aside).

    Where the app's sentence opens with that name and goes on with a name of its own
    ("Loading Cohere Transcribe 2…"), the row has said the first word already."""
    words, title = base.aside(state, facts), _title(facts, state)
    rest = words[len(title) + 1:]
    return rest if words.startswith(f"{title} ") and rest[:1].isupper() else words


def _field(state: str) -> tuple[str, str]:
    """The colour of the sign in `state`, and of the type on it."""
    if state in base.LIVE:
        return NIGHT, LIVE
    return (HALT, INK) if state == "problem" else (SIGN, INK)


def _lines(facts: Facts, state: str) -> tuple[str, str, str]:
    """The top band: the word before the large one, the large one, and what follows it.

    Only the key has a word before it ("Hold", "Press"): with it the three lines are one
    sentence. Every other state is named by the large word alone, and the line under it
    says what the status row beside the buttons does not."""
    if state == "idle":
        return facts.verb, facts.key, facts.tail.rstrip(".")
    if state in base.LIVE:  # how it ends, as the app told the window
        way = f"press {facts.key} to finish" if facts.ends == "press" else "let go to finish"
        return "", "Listening" if state == "listening" else "Hands-free", way
    if state == "done":
        count = "1 word" if facts.last_words == 1 else f"{facts.last_words} words" if facts.last_words else ""
        return "", _title(facts, state), count
    if state == "loading":
        return "", "Loading", "the speech model"
    return "", "Writing" if state == "working" else "Stopped", ""


def _ways_now(facts: Facts, state: str) -> list:
    """What the key does, for the row of small signs: all of it at rest, and the way out while the text is written.

    In any other state the row would say things that are not true then."""
    ways = [way for way in _WAYS.get(facts.mode, _WAYS["hold_or_double_tap"]) if facts.escape or way[0] != "Esc"]
    if state == "idle":
        return ways
    return [way for way in ways if way[0] == "Esc"] if state == "working" else []


def _foot(painter: QPainter, foot: QRectF, left: float, right: float, facts: Facts) -> None:
    """The dark foot of the sign: what leaves this PC, and that closing the window keeps the tray."""
    painter.fillRect(foot, QColor(NIGHT))
    middle = foot.center().y()
    badge = QRectF(left, middle - 14, 28, 28)
    if facts.local:
        _plate(painter, badge, marks.lock, LIVE, NIGHT)
    else:  # text goes to a service: the plate that warns
        _plate(painter, badge, marks.warning, NOTICE, NIGHT)
    x = badge.right() + 12
    x += kit.text(painter, x, middle + 5, facts.privacy_title, kit.font(T, 14, 700),
                  LIVE if facts.local else NOTICE) + 10
    face = kit.font(T, 14, 400)
    x += kit.text(painter, x, middle + 5, kit.elide(facts.privacy, face, right - x), face, INK)
    face = kit.font(T, 13, 400)
    for words in CLOSING:
        if kit.advance(words, face) <= right - x - 32:
            kit.text(painter, right, middle + 5, words, face, NIGHT_SOFT, "r")
            break


@dataclass
class _Frame:
    """Where the bands of the sign stand at the size the window has."""

    width: float
    left: float       # the words keep between `left` and `right`
    right: float
    scale: float      # of the top band; 1 is the size it was drawn at
    band: QRectF
    status: QRectF
    lower: QRectF
    foot: QRectF
    compact: bool     # a low window: everything under the top band is set tighter


class Sign(Scene):
    """The home page as a sign, and a single band of it above the other pages."""

    WIPE = 0.34  # seconds a change of state takes to cross the sign

    def __init__(self, host):
        super().__init__(host)
        self._leaving: tuple[str, Facts] | None = None  # the state the change is wiping away, as it was last seen
        self._wipe = 1.0
        self._seen = self.facts
        self._heard = motion.Spring(0.0, stiffness=380, damping=30)   # the level the squares show
        self._nudge = motion.Spring(0.0, stiffness=300, damping=17)   # the arrow leaning the way it points
        self._phase = 0.0                # seconds the running light of "Writing" has run
        self._edge: float | None = None  # where the seated buttons begin; words end before it
        self._arrow = QRectF()           # the arrow and its caption: the pointer over them moves the arrow
        self._meter = QRectF()           # the row of squares
        self._running: list[QRectF] = []  # the plates whose dots run
        self._fits: dict = {}

    # ---- where things stand ----------------------------------------------------------------

    def _frame(self) -> _Frame:
        width, height = float(self.width()), float(self.height())
        left = _margin(width)
        compact = height < 600
        foot, status, lower = (46.0, 86.0, 152.0) if compact else (56.0, 94.0, 196.0)
        band = min(426.0, max(190.0, height - foot - status - lower - 2 * RULE))
        top = band + RULE
        under = top + status + RULE
        return _Frame(width, left, width - left, band / 294.0, QRectF(0, 0, width, band),
                      QRectF(0, top, width, status), QRectF(0, under, width, max(0.0, height - foot - under)),
                      QRectF(0, height - foot, width, foot), compact)

    def place(self) -> None:
        frame = self._frame()
        x, middle = frame.right, frame.status.center().y()
        shown = self.shown_buttons() if self.full else []
        for button in shown:  # the microphone button stands at the edge, the others before it
            size = button.sizeHint()
            x -= size.width()
            button.setGeometry(round(x), round(middle - size.height() / 2), size.width(), size.height())
            x -= 10
        self._edge = x + 10 if shown else None

    # ---- what moves ------------------------------------------------------------------------

    def state_changed(self, before: str) -> None:
        self._leaving = (before, self._seen)
        self._wipe = 0.0
        if self.state == "done":
            self._nudge.velocity += 9.0  # the words have gone where the arrow points
        self._wake()

    def level_changed(self) -> None:
        if self._heard.target != self.level:
            self._heard.target = self.level
            self._wake()

    def facts_changed(self, before: Facts) -> None:
        if before.key != self.facts.key:
            self._fits.clear()

    def _wake(self) -> None:
        motion.clock().add(self._step)

    def _step(self, seconds: float) -> bool:
        if not math.isfinite(seconds) or not self.isVisible():  # animation is off, or nobody is looking
            self._wipe, self._leaving = 1.0, None
            self._heard.snap()
            self._nudge.snap()
            self.update()
            return False
        busy = False
        if self._wipe < 1.0:
            self._wipe = min(1.0, self._wipe + seconds / self.WIPE)
            if self._wipe >= 1.0:
                self._leaving = None
            busy = True
            self.update()
        if self._heard.moving:
            self._heard.step(seconds)
            busy = busy or self._heard.moving
            self._again(self._meter)
        if self._nudge.moving:
            self._nudge.step(seconds)
            busy = busy or self._nudge.moving
            self._again(self._arrow)
        if self.state in ("working", "loading"):  # the dots keep running while the work does
            self._phase += seconds
            busy = True
            if self._running:
                for rect in self._running:
                    self._again(rect)
            else:
                self.update()
        return busy

    def _again(self, rect: QRectF) -> None:
        if rect.isEmpty():
            self.update()
        else:
            self.update(rect.adjusted(-2, -2, 2, 2).toAlignedRect())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.state in ("working", "loading"):
            self._wake()

    def mouseMoveEvent(self, event) -> None:
        self._point(self._arrow.contains(event.position()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._point(False)
        super().leaveEvent(event)

    def _point(self, over: bool) -> None:
        target = 1.0 if over and self.full else 0.0
        if self._nudge.target != target:
            self._nudge.target = target
            self._wake()

    # ---- painting --------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        frame = self._frame()
        width, height = frame.width, float(self.height())
        self._running = []
        # A change of state crosses the top band, which changes its field. The row under it names
        # the new state at once, as its buttons do.
        reach = frame.band.height() if self.full else height - RULE
        if self._wipe < 1.0 and self._leaving is not None:
            edge = motion.ease_out(self._wipe) * width  # the new state comes in from the left
            painter.save()
            painter.setClipRect(QRectF(edge, 0, width - edge, reach))
            self._top(painter, frame, *self._leaving)
            painter.restore()
            self._running = []
            painter.save()
            painter.setClipRect(QRectF(0, 0, edge, reach))
            self._top(painter, frame, self.state, self.facts)
            painter.restore()
            painter.fillRect(QRectF(edge - 2.0, 0, 4.0, reach), QColor(INK))
        else:
            self._top(painter, frame, self.state, self.facts)
            self._seen = self.facts
        if self.full:
            painter.fillRect(QRectF(0, frame.band.bottom(), width, RULE), QColor(INK))
            self._status(painter, frame, self.state, self.facts)
            painter.fillRect(QRectF(0, frame.status.bottom(), width, RULE), QColor(INK))
            self._below(painter, frame, self.facts)
        else:
            painter.fillRect(QRectF(0, height - RULE, width, RULE), QColor(INK))
        painter.end()

    def _top(self, painter: QPainter, frame: _Frame, state: str, facts: Facts) -> None:
        """The band that a change of state crosses: the sign itself, or the ribbon above another page."""
        if self.full:
            self._band(painter, frame, state, facts)
        else:
            self._ribbon(painter, frame, state, facts)

    def _pictogram(self, painter: QPainter, rect: QRectF, state: str, glyph, ground, ink) -> None:
        if glyph is marks.dots:
            running = state in ("working", "loading") and motion.clock().enabled
            if running:
                self._running.append(QRectF(rect))
            _plate(painter, rect, glyph, ground, ink, lit=(self._phase * 3.0) % 3.0 if running else None)
        else:
            _plate(painter, rect, glyph, ground, ink)

    def _fit(self, words: str, x: float, baseline_of, frame: _Frame, arrow: QRectF, caption: QRectF, where) -> QFont:
        """The largest face at which `words` stand clear of the arrow and its caption.

        `baseline_of(face)` says where the words would stand in that face; `where` names that
        arrangement, for remembering the answer."""
        key = (words, round(frame.width), round(frame.scale, 3), where)
        face = self._fits.get(key)
        if face is None:
            if len(self._fits) > 24:
                self._fits.clear()
            for pixels in range(int(116 * frame.scale), 27, -2):
                face = kit.font(D, pixels, 700, spacing=-0.03 * pixels)
                box = QFontMetricsF(face).tightBoundingRect(words)
                right, top = x + box.right(), baseline_of(face) + box.top()
                if ((right <= frame.right and top >= arrow.bottom() + 8)          # under the arrow
                        or (right <= arrow.left() - 18 and top >= caption.bottom() + 4)  # under its caption
                        or right <= caption.left() - 16):                         # beside both
                    break
            self._fits[key] = face
        return face

    def _band(self, painter: QPainter, frame: _Frame, state: str, facts: Facts) -> None:
        live = state in base.LIVE
        ground, ink = _field(state)
        band, s = frame.band, frame.scale
        painter.fillRect(band, QColor(ground))
        label, large, small = _lines(facts, state)
        ways = _ways_now(facts, state)
        row = live or bool(ways)  # the squares, or the small signs, under a line across the band

        # The key stands at the top with its sentence around it. A state is named by one word,
        # or two lines: plate and words then stand in the middle of what the band leaves them.
        side, top = 132.0 * s, band.y() + 28 * s
        if not label:
            floor = band.y() + 236 * s if row else band.bottom()
            top = max(top, band.y() + (floor - band.y() - side) / 2)
        plate = QRectF(frame.left, top, side, side)
        self._pictogram(painter, plate, state, _GLYPHS[state], ink, ground)

        # The arrow is locked to the edge it points past: the words leave this window.
        # While the sign says stop no words go anywhere, and there is no arrow.
        size = 64.0 * min(1.15, max(0.85, s))
        arrow = QRectF(frame.right - size, band.y() + 28 * s, size, size)
        pixels = 15 if s >= 0.9 else 14
        rows = (("Your words go", kit.font(T, pixels, 600)), ("where the cursor is", kit.font(T, pixels, 400)))
        reach = max(kit.advance(words, face) for words, face in rows)
        first = arrow.y() + size * 0.41
        caption = QRectF(arrow.left() - 14 - reach, arrow.y(), reach, first + pixels * 1.4 + 5 - arrow.y())
        going = state != "problem"
        if going:
            painter.save()
            kit.rounded(painter, arrow, max(2.0, size * 0.06), ink)
            painter.setClipRect(arrow, Qt.ClipOperation.IntersectClip)
            marks.arrow(painter, arrow.translated(self._nudge.value * size * 0.10, 0), ground)
            painter.restore()
            for index, (words, face) in enumerate(rows):
                kit.text(painter, arrow.left() - 14, first + index * pixels * 1.4, words, face, ink, "r")
        if state == self.state:
            self._arrow = arrow.united(caption) if going else QRectF()

        x = plate.right() + 28 * s
        pixels = 40.0 * s
        while pixels > 17 and kit.advance(small, kit.font(D, pixels, 600, spacing=-0.015 * pixels)) > frame.right - x:
            pixels -= 2
        second = kit.font(D, pixels, 600, spacing=-0.015 * pixels)
        if label:
            kit.text(painter, x, band.y() + 54 * s, label, kit.font(D, 26 * s, 500), ink)
            under = band.y() + 210 * s

            def baseline_of(face: QFont) -> float:
                return band.y() + 150 * s
        else:
            low = QFontMetricsF(second).capHeight() if small else 0.0

            def baseline_of(face: QFont) -> float:  # one line or two, centred on the plate
                cap = QFontMetricsF(face).capHeight()
                block = cap + (face.pixelSize() * 0.31 + low if small else 0.0)
                return plate.center().y() - block / 2 + cap

        face = self._fit(large, x, baseline_of, frame, arrow, caption, (round(plate.y()), round(pixels), bool(label)))
        baseline = baseline_of(face)
        if not label:
            under = baseline + face.pixelSize() * 0.31 + low
        kit.text(painter, x - face.pixelSize() * 0.04, baseline, kit.elide(large, face, frame.right - x), face, ink)
        if small:
            kit.text(painter, x, under, kit.elide(small, second, frame.right - x), second, ink)

        if not row:
            return
        painter.fillRect(QRectF(frame.left, band.y() + 236 * s, frame.right - frame.left, 1.5), kit.tone(ink, 0.9))
        strip = QRectF(frame.left, band.y() + 249 * s, frame.right - frame.left, 28 * s)
        if live:
            if state == self.state:
                self._meter = QRectF(strip)
            self._squares(painter, strip.left(), strip.right(), strip.center().y(), ink)
        else:
            self._ways(painter, ways, strip, ink, ground)

    def _squares(self, painter: QPainter, left: float, right: float, middle: float, ink) -> None:
        """The voice, counted in squares."""
        size = 12.0
        count = max(2, int((right - left + 8.0) // 20.0))
        pitch = (right - left - size) / (count - 1)  # the last one ends where the words above end
        heard = min(1.0, max(0.0, self._heard.value))
        lit = min(count, max(1 if heard > 0.02 else 0, round(heard * count)))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(kit.tone(ink, 0.42), 1.5))
        for index in range(count):
            box = QRectF(left + index * pitch, middle - size / 2, size, size)
            if index < lit:
                painter.fillRect(box, QColor(ink))
            else:
                painter.drawRect(box.adjusted(0.75, 0.75, -0.75, -0.75))
        painter.restore()

    def _ways(self, painter: QPainter, ways: list, row: QRectF, ink, ground) -> None:
        """What the key does, one plate for each way. A narrow window loses the last ones, never the first."""
        ways = list(ways)
        side = min(28.0, max(22.0, row.height()))
        while ways:
            for pixels in (15, 14, 13):
                bold, plain = kit.font(T, pixels, 700), kit.font(T, pixels, 400)
                gap = 34.0 if pixels == 15 else 26.0
                widths = [side + 10 + kit.advance(head, bold) + 7 + kit.advance(rest, plain) for _, head, rest in ways]
                if sum(widths) + gap * (len(ways) - 1) > row.width():
                    continue
                x, baseline = row.left(), row.center().y() + pixels * 0.36
                for (code, head, rest), width in zip(ways, widths, strict=True):
                    box = QRectF(x, row.center().y() - side / 2, side, side)
                    if code == "up":
                        _plate(painter, box, _release, ink, ground)
                    else:
                        _code(painter, box, code, ink, ground)
                    after = x + side + 10
                    after += kit.text(painter, after, baseline, head, bold, ink) + 7
                    kit.text(painter, after, baseline, rest, plain, ink)
                    x += width + gap
                return
            ways.pop()

    def _status(self, painter: QPainter, frame: _Frame, state: str, facts: Facts) -> None:
        """The state by name, the app's sentence about it, and room for the buttons at the right."""
        band = frame.status
        painter.fillRect(band, QColor(SIGN))
        middle = band.center().y()
        side = 48.0 if frame.compact else 52.0
        plate = QRectF(frame.left, middle - side / 2, side, side)
        if state == "problem":
            self._pictogram(painter, plate, state, _BADGES[state], ALERT, NIGHT)
        else:
            self._pictogram(painter, plate, state, _BADGES[state], INK, SIGN)
        x = plate.right() + 16
        edge = frame.right if self._edge is None else self._edge - 24
        limit = max(40.0, edge - x)
        title, said = _title(facts, state), _said(facts, state)
        title_face = kit.font(D, 25 if frame.compact else 27, 700, spacing=-0.3)
        said_face = kit.font(T, 15, 400)
        title_width = kit.advance(title, title_face)
        languages, model = base.line(facts)  # the model is named once: not beside a sentence that names it
        beside = True  # languages and model stand in a column of their own; else after the state's name
        if not said:  # the heading alone, in the middle of the row
            upper, rows = middle + title_face.pixelSize() * 0.34, []
            first, second = kit.font(T, 14, 600), kit.font(T, 14, 400)
            column = max(kit.advance(languages, first), kit.advance(model, second))
            at = max(x + title_width + 44, frame.left + (frame.right - frame.left) * 0.46)
            if languages and at + column <= edge:
                kit.text(painter, at, middle - 3 if model else middle + 5, languages, first, INK)
                kit.text(painter, at, middle + 21, model, second, SOFT)
            else:
                beside = False
        elif kit.advance(said, said_face) <= limit:
            upper, rows = middle - 3, [said]
            used = max(title_width, kit.advance(said, said_face))
            first, second = kit.font(T, 14, 600), kit.font(T, 14, 400)
            column = max(kit.advance(languages, first), kit.advance(model, second))
            at = max(x + used + 44, frame.left + (frame.right - frame.left) * 0.46)
            if languages and at + column <= edge:
                kit.text(painter, at, upper if model else middle + 5, languages, first, INK)
                kit.text(painter, at, upper + 24, model, second, SOFT)
            else:
                beside = False
        else:
            upper, rows, beside = middle - 13, kit.wrap(said, said_face, limit, 2), False
        kit.text(painter, x, upper, kit.elide(title, title_face, limit), title_face, INK)
        for index, row in enumerate(rows):
            kit.text(painter, x, upper + (24 if len(rows) == 1 else 22) + index * 20, row, said_face, INK)
        room = limit - title_width - 18
        if not beside and languages and room >= 110:
            face = kit.font(T, 13, 500)
            words = f"{languages}, {model}" if model else languages
            if facts.fetch and kit.advance(words, face) > room:
                words = facts.fetch  # little room: a model on its way is said before the languages are
            kit.text(painter, x + title_width + 18, upper, kit.elide(words, face, room), face, SOFT)

    def _below(self, painter: QPainter, frame: _Frame, facts: Facts) -> None:
        """What a change of state leaves alone: the last dictation, the figures and the foot."""
        lower = frame.lower
        compact = lower.height() < 184
        painter.fillRect(lower, QColor(SIGN))
        top = lower.y() + (32 if compact else 40)
        bottom = min(lower.bottom() - (14 if compact else 22), top + 170)
        right = frame.right
        figures = facts.figures[:4]
        if figures and bottom - top >= 60:
            pixels = 36 if compact else 44
            number, caption = kit.font(D, pixels, 700, spacing=-0.027 * pixels), kit.font(T, 13, 500)
            columns = [max([kit.advance(value, number) for value, _ in figures[index::2]]
                           + [kit.advance(name, caption) for _, name in figures[index::2]] + [104.0])
                       for index in (0, 1)]
            gap = 30.0
            start = frame.right - columns[0] - gap - columns[1]
            head = top - (18 if compact else 22)
            pitch = min(pixels + 60.0, max(pixels + 26.0, (bottom - head) / 2))
            for index, (value, name) in enumerate(figures):
                x = start + (columns[0] + gap) * (index % 2)
                y = head + pitch * (index // 2) + pixels * 0.955
                kit.text(painter, x - pixels * 0.04, y, value, number, INK)
                kit.text(painter, x, y + (18 if compact else 20), name, caption, INK)
            painter.fillRect(QRectF(start - 29, head, RULE, bottom - head), QColor(INK))
            right = start - 56
        label = lower.y() + (22 if compact else 28)
        x = frame.left + kit.text(painter, frame.left, label, "Last dictation", kit.font(T, 13, 700), INK) + 12
        if facts.last and facts.last_words:
            count = "1 word" if facts.last_words == 1 else f"{facts.last_words} words"
            if facts.last.endswith(kit.ELLIPSIS):
                count += ". History has all of them."
            small = kit.font(T, 13, 400)
            kit.text(painter, x, label, kit.elide(count, small, max(0.0, right - x)), small, SOFT)
        plate = QRectF(frame.left, top, max(0.0, right - frame.left), max(0.0, bottom - top))
        if plate.height() >= 40 and plate.width() >= 120:
            kit.rounded(painter, plate, 5, PAPER)
            face = kit.font(T, 16 if compact else 17, 400)
            leading = 23.0 if compact else 26.0
            inner = min(plate.width() - 40, 640.0)
            first = plate.top() + (28 if compact else 34)
            foot = plate.bottom() - (14 if compact else 18)
            if facts.last:
                # A text the window had to shorten is printed as large as still shows all of what
                # there is: a wide plate is filled before anything is left out.
                if facts.last.endswith(kit.ELLIPSIS):
                    for pixels in range(22, face.pixelSize(), -1):
                        tall, wide = round(pixels * 1.53), min(plate.width() - 40, 640.0 * pixels / 17)
                        room = int((foot - (first + pixels - face.pixelSize())) // tall) + 1
                        if len(kit.wrap(facts.last, kit.font(T, pixels, 400), wide)) <= room:
                            first += pixels - face.pixelSize()
                            face, leading, inner = kit.font(T, pixels, 400), float(tall), wide
                            break
                rows = kit.wrap(facts.last, face, inner, max(1, int((foot - first) // leading) + 1))
                for index, row in enumerate(rows):
                    kit.text(painter, plate.left() + 20, first + index * leading, row, face, PRINT)
            else:  # nothing yet: say how to begin
                words = f"Nothing dictated yet. {facts.verb} {facts.key} {facts.tail}"
                for index, row in enumerate(kit.wrap(words, face, inner, 2)):
                    kit.text(painter, plate.left() + 20, first + index * leading, row, face, PRINT_SOFT)

        _foot(painter, frame.foot, frame.left, frame.right, facts)

    def _ribbon(self, painter: QPainter, frame: _Frame, state: str, facts: Facts) -> None:
        """Above the history and the first-run guide: one band that still says what is going on."""
        height = float(self.height())
        live = state in base.LIVE
        ground, ink = _field(state)
        painter.fillRect(QRectF(0, 0, frame.width, height), QColor(ground))
        middle = (height - RULE) / 2
        side = max(20.0, min(52.0, height - RULE - 20))
        plate = QRectF(frame.left, middle - side / 2, side, side)
        self._pictogram(painter, plate, state, _BADGES[state], ink, ground)
        x = plate.right() + 16
        title, said = _title(facts, state), _said(facts, state)
        if live:  # here no large line says how it ends
            way = _lines(facts, state)[2]
            if way.lower() not in said.lower():  # unless the app's sentence says it already
                said = f"{way[0].upper()}{way[1:]}. {said}".strip()
        title_face, said_face = kit.font(D, 25, 700, spacing=-0.3), kit.font(T, 14, 400)
        right = frame.right
        if live:  # the squares take the right half, or what the words leave
            used = max(kit.advance(title, title_face), kit.advance(said, said_face))
            start = max(x + used + 40, frame.left + (frame.right - frame.left) * 0.5)
            if frame.right - start >= 92:
                if state == self.state:
                    self._meter = QRectF(start, middle - 8, frame.right - start, 16)
                self._squares(painter, start, frame.right, middle, ink)
                right = start - 32
        kit.text(painter, x, middle - 3, kit.elide(title, title_face, right - x), title_face, ink)
        kit.text(painter, x, middle + 20, kit.elide(said, said_face, right - x), said_face, ink)


class SignPill(PillLook):
    """The floating pill as a small sign: a pictogram plate, the words, and the level in blocks."""

    HEIGHT = 52
    BLOCKS = 9
    _GLYPHS = {"listening": marks.mic, "handsfree": marks.mic, "working": marks.dots, "done": marks.check,
               "problem": marks.warning, "info": marks.keypress}

    @staticmethod
    def _face() -> QFont:
        return kit.font(T, 15, 700)

    @staticmethod
    def _chip(facts: PillFacts) -> float:
        return max(30.0, kit.advance(facts.chip, kit.font(T, 12, 700)) + 14) if facts.chip else 0.0

    def _extras(self, facts: PillFacts) -> float:
        """The room the level blocks and the language plate take after the words."""
        extra = 12.0 + self.BLOCKS * 10 - 3 if facts.meter and facts.mode == "level" else 0.0
        if facts.chip:
            extra += 12.0 + self._chip(facts)
        return extra

    def width(self, facts: PillFacts) -> int:
        return math.ceil(4 + 6 + 32 + 12 + kit.advance(facts.text, self._face()) + self._extras(facts) + 16 + 4)

    def paint(self, painter: QPainter, rect: QRectF, facts: PillFacts) -> None:
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        ground, ink = _field(facts.state)
        body = rect.adjusted(4, 3, -4, -5)
        for index, alpha in enumerate((0.20, 0.12, 0.06)):  # it floats over other windows: a soft shadow under it
            kit.rounded(painter, body.adjusted(-index, 1.5 + index, index, 1.5 + index), 6 + index,
                        kit.tone("#000000", alpha))
        kit.rounded(painter, body, 6, ground, pen=kit.blend(ground, ink, 0.34), pen_width=1.0)
        middle = body.center().y()
        plate = QRectF(body.x() + 6, middle - 16, 32, 32)
        glyph = self._GLYPHS.get(facts.state, marks.keypress)
        if facts.meter and facts.mode == "dots":
            glyph = marks.dots
        elif facts.meter and facts.mode == "check":
            glyph = marks.check
        if glyph is marks.dots:
            _plate(painter, plate, glyph, ink, ground, lit=(facts.phase * 3.0) % 3.0 if facts.phase else None)
        elif glyph is marks.check:
            painter.save()
            kit.rounded(painter, plate, 2.0, ink)
            _tick(painter, plate, ground, facts.tick if facts.meter else 1.0)
            painter.restore()
        else:
            _plate(painter, plate, glyph, ink, ground)

        x, right = plate.right() + 12, body.right() - 14
        if facts.chip:  # the language, as a gate code
            wide = self._chip(facts)
            _code(painter, QRectF(body.right() - 10 - wide, middle - 10, wide, 20), facts.chip, ink, ground)
            right = body.right() - 10 - wide - 12
        level = facts.meter and facts.mode == "level"
        if level:
            right -= self.BLOCKS * 10 - 3
        face = self._face()
        words = kit.elide(facts.text, face, max(0.0, right - x - (12 if level else 0)))
        x += kit.text(painter, x, middle + 5.5, words, face, ink)
        if level:
            heard = min(1.0, max(0.0, facts.level))
            lit = min(self.BLOCKS, max(1 if heard > 0.02 else 0, round(heard * self.BLOCKS)))
            for index in range(self.BLOCKS):
                block = QRectF(right + index * 10, middle - 6, 7, 12)
                if index >= lit:
                    painter.fillRect(block, kit.tone(ink, 0.26))
                elif facts.clipping and index >= self.BLOCKS - 2:
                    painter.fillRect(block, QColor(CLIP))
                else:
                    painter.fillRect(block, QColor(ink))


class SignNav(NavLook):
    """The names of the places on the sign's own colour; a bar stands under the one on show."""

    column, margin = NAV_WIDTH, NAV_SIDE  # the sign's words start where the first name does (_margin)

    def paint_bar(self, painter: QPainter, nav, at: float, span: float) -> None:
        rect = QRectF(nav.rect())
        painter.fillRect(rect, QColor(SIGN))
        painter.fillRect(QRectF(0, rect.bottom() - RULE, rect.width(), RULE), QColor(INK))
        if nav.chosen() is not None:
            width = max(12.0, span - 2 * NAV_PAD)
            painter.fillRect(QRectF(at - width / 2, rect.bottom() - RULE - 5, width, 5), QColor(INK))

    def paint_note(self, painter: QPainter, note, hover: float, chosen: float, focus: bool) -> None:
        rect = QRectF(note.rect())
        chosen = min(1.0, max(0.0, chosen))
        weight = 500 + 20 * round(10 * chosen)
        face = kit.font(T, 15, weight)
        if kit.advance(note.text(), face) > rect.width() - 6:
            face = kit.font(T, 14, weight)
        width = kit.advance(note.text(), face)
        x, baseline = rect.center().x() - width / 2, rect.height() * 0.60
        colour = QColor(WEAK) if not note.isEnabled() else kit.blend(SOFT, INK, max(hover, chosen))
        kit.text(painter, x, baseline, note.text(), face, colour)
        lift = hover * (1.0 - chosen)
        if lift > 0.01:  # a thin bar runs in under a name the pointer is on
            painter.fillRect(QRectF(x, rect.bottom() - RULE - 2, width * lift, 2), QColor(INK))
        if focus:
            kit.focus_ring(painter, QRectF(x - 8, baseline - 21, width + 16, 30), 3, LIVE)


class Terminal(Design):
    id = "terminal"
    label = "Terminal"
    blurb = "An airport sign in emerald: the key at gate-number size, arrows that mean something."
    nav = SignNav()
    pill = SignPill()
    FOOT = 56  # as high as the foot of the home page

    def palette(self, appearance: str = "dark") -> theme.Palette:
        return PALETTE

    def paint_foot(self, painter: QPainter, rect: QRectF, facts: Facts) -> None:
        left = _margin(rect.width())
        _foot(painter, rect, rect.left() + left, rect.right() - left, facts)

    def stylesheet(self, palette: theme.Palette) -> str:
        p = palette
        sign_type = "'Segoe UI Variable Display', 'Segoe UI', sans-serif"
        return theme.stylesheet(p) + f"""
QLabel#title {{ font-family: {sign_type}; font-size: 36px; font-weight: 700; }}
QLabel#display, QLabel#hero {{ font-family: {sign_type}; font-size: 26px; font-weight: 700; }}
QLabel#statValue {{ font-family: {sign_type}; font-weight: 700; }}
QToolTip {{ background: {NIGHT}; color: {INK}; border: 1px solid {LIVE}; border-radius: 3px; }}
QPlainTextEdit, QLineEdit, QComboBox, QSpinBox {{ border-radius: 4px; border-color: {p.border_strong};
 selection-background-color: {INK}; selection-color: {SIGN}; }}
QPlainTextEdit, QLineEdit {{ placeholder-text-color: {p.faint}; }}
QPlainTextEdit:hover, QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: {INK}; }}
QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 2px solid {INK}; padding: 7px; }}
QPlainTextEdit:focus {{ padding: 11px; }}
QComboBox QAbstractItemView {{ border-radius: 0; }}
QListWidget {{ border-radius: 5px; }}
QListWidget::item {{ border-radius: 3px; }}
QLabel#badge {{ border-radius: 3px; }}
QLabel#step {{ background: {INK}; color: {SIGN}; border-radius: 3px; }}
QFrame#offer {{ border-radius: 5px; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 0; }}
QSlider::sub-page:horizontal {{ border-radius: 0; }}
QSlider::handle:horizontal {{ width: 12px; margin: -7px 0; border-radius: 2px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: 2px; }}
QMenu {{ background: {PAPER}; color: {PRINT}; border: 1px solid {INK}; border-radius: 5px; }}
QMenu::item {{ color: {PRINT}; border-radius: 3px; }}
QMenu::item:selected {{ background: {_mix(PAPER, SIGN, 0.16)}; color: {PRINT}; }}
QMenu::item:disabled {{ color: {_mix(PAPER, PRINT, 0.45)}; }}
QMenu::separator {{ background: {_mix(PAPER, PRINT, 0.18)}; }}
"""

    def scene(self, host) -> Scene:
        return Sign(host)

    def mark(self, painter: QPainter, rect: QRectF, recording: bool = False) -> None:
        side = rect.width()
        if recording:  # the night tile keeps an edge, so that it is still a tile on a dark task bar
            line = max(1.0, side * 0.04)
            kit.rounded(painter, rect.adjusted(line / 2, line / 2, -line / 2, -line / 2), side * 0.20 - line / 2,
                        QColor(NIGHT), pen=_mix(NIGHT, LIVE, 0.45), pen_width=line)
        else:
            kit.rounded(painter, rect, side * 0.20, QColor(SIGN))
        inset = side * (0.13 if side >= 40 else 0.09)
        inner = rect.adjusted(inset, inset, -inset, -inset)
        painter.fillPath(marks.whistle(inner, simple=side < 100), QColor(LIVE if recording else INK))

    # ---- buttons and keys --------------------------------------------------------------------

    @staticmethod
    def _signed(button) -> bool:
        """It carries a plate: the pictogram of what it does (its "sign" property), or the square that stops."""
        return button.objectName() == "primary" and (button.property("sign") in _SIGNS or bool(button.property("stop")))

    def button_size(self, button, words: float, line: float) -> QSize:
        look = button.objectName()
        side = 62 if self._signed(button) else 22 if look == "ghost" else 36
        return QSize(round(words + side), max(40, round(line + 18)))

    def paint_button(self, painter: QPainter, button, hover: float, press: float, light: float) -> bool:
        look = button.objectName()
        enabled = button.isEnabled()
        checked = button.isCheckable() and button.isChecked()
        rect = QRectF(button.rect()).adjusted(1, 1, -1, -1)
        face = QFont(button.font())
        if look == "primary" or checked:
            face.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetricsF(face)
        baseline = rect.center().y() + (metrics.ascent() - metrics.descent()) / 2
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        painter.translate(0, press)  # it gives a little under the finger
        focus = button.keyboard_focus

        if look == "ghost":  # words only; a line runs in under them
            width = metrics.horizontalAdvance(button.text())
            x = rect.center().x() - width / 2
            colour = QColor(WEAK) if not enabled else kit.blend(SOFT, INK, hover)
            kit.text(painter, x, baseline, button.text(), face, colour)
            if hover > 0.01:
                painter.fillRect(QRectF(x, baseline + 4, width * hover, 1.5), QColor(INK))
            if focus:
                kit.focus_ring(painter, rect.adjusted(1, 3, -1, -3), 3, LIVE)
            return True

        if look == "primary" and not self._signed(button):  # the white plate with its words; nothing to point at
            width = metrics.horizontalAdvance(button.text())
            x = rect.center().x() - width / 2
            if not enabled:
                kit.rounded(painter, rect.adjusted(0.5, 0.5, -0.5, -0.5), 5, None, pen=WEAK, pen_width=1.5)
                kit.text(painter, x, baseline, button.text(), face, WEAK)
                return True
            kit.rounded(painter, rect, 5, kit.blend(INK, SOFT, 0.9 * press))
            kit.text(painter, x, baseline, button.text(), face, kit.blend(SIGN, NIGHT, hover))
            if hover > 0.01:  # a line runs in under the words, as under a name in the navigation
                painter.fillRect(QRectF(x, baseline + 5, width * hover, 2), QColor(NIGHT))
            if focus:
                kit.focus_ring(painter, rect.adjusted(2.5, 2.5, -2.5, -2.5), 3, SIGN)
            return True

        if look == "primary":
            stop = bool(button.property("stop"))
            glyph = _SIGNS.get(button.property("sign"), marks.check)
            side = rect.height() - 10
            plate = QRectF(rect.x() + 5, rect.y() + 5, side, side)
            x = plate.right() + 10
            if not enabled:
                kit.rounded(painter, rect.adjusted(0.5, 0.5, -0.5, -0.5), 5, None, pen=WEAK, pen_width=1.5)
                _plate(painter, plate, glyph, WEAK, SIGN)
                kit.text(painter, x, baseline, button.text(), face, WEAK)
                return True
            kit.rounded(painter, rect, 5, kit.blend(INK, SOFT, 0.9 * press))
            if stop:  # the way out: night, with the square that means stop
                kit.rounded(painter, plate, 2.0, NIGHT)
                _stop(painter, plate, LIVE, hover)
                kit.text(painter, x, baseline, button.text(), face, NIGHT)
            else:  # the pictogram of what it does, on the sign's own colour
                _plate(painter, plate, glyph, kit.blend(SIGN, NIGHT, hover), INK)
                kit.text(painter, x, baseline, button.text(), face, kit.blend(SIGN, NIGHT, hover))
            if focus:
                kit.focus_ring(painter, rect.adjusted(2.5, 2.5, -2.5, -2.5), 3, NIGHT if stop else SIGN)
            return True

        width = metrics.horizontalAdvance(button.text())
        x = rect.center().x() - width / 2
        if not enabled:
            kit.rounded(painter, rect.adjusted(0.5, 0.5, -0.5, -0.5), 5, None, pen=WEAK, pen_width=1.5)
            kit.text(painter, x, baseline, button.text(), face, WEAK)
        elif checked:
            kit.rounded(painter, rect, 5, INK)
            kit.text(painter, x, baseline, button.text(), face, SIGN)
        else:  # outlined; the plate fills a little under the pointer
            kit.rounded(painter, rect.adjusted(1, 1, -1, -1), 5, kit.tone(INK, 0.14 * hover + 0.12 * press),
                        pen=INK, pen_width=2.0)
            kit.text(painter, x, baseline, button.text(), face, INK)
        if focus:
            kit.focus_ring(painter, rect.adjusted(4, 4, -4, -4), 2, SIGN if checked else INK)
        return True

    def paint_keycap(self, painter: QPainter, key, down: float, hover: float) -> bool:
        rect = QRectF(key.rect()).adjusted(1, 1, -1, -1)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        down = min(1.0, max(0.0, down))
        kit.rounded(painter, rect, max(3.0, rect.height() * 0.08), kit.blend(INK, LIVE, down))
        ink = kit.blend(SIGN, NIGHT, down)
        if hover > 0.01 or down > 0.01:  # a second line inside the plate, as a sign's border
            inner = rect.adjusted(3.5, 3.5, -3.5, -3.5)
            kit.rounded(painter, inner, max(2.0, rect.height() * 0.05), None, pen=kit.tone(ink, max(hover, down)),
                        pen_width=1.5)
        pixels = 18.0 * key.scale
        face = kit.font(D, pixels, 700)
        while pixels > 9 and kit.advance(key.text(), face) > rect.width() - 14:
            pixels -= 1
            face = kit.font(D, pixels, 700)
        kit.text(painter, rect.center().x(), rect.center().y() + pixels * 0.36, key.text(), face, ink, "c")
        return True


DESIGN = Terminal()
