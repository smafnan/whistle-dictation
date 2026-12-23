"""Departures: a split-flap board in a steel frame. Words clatter into place, letter by letter.

The home page is the board: two rows for the key and what to do with it, up to four for the
last dictation, counters for the figures. Every letter stands on a flap of its own. When a
row changes, its flaps fall one after the other from left to right, through a leaf or two on
the way; a flap that keeps its letter stays still. The voice is counted in blocks behind the
word LISTENING.

A flap at rest is a small picture that is drawn once and kept (`_tile`), so a frame of the
whole board is a couple of hundred copies and hardly any text.
"""
from __future__ import annotations

import math
import random
import re
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QWidget

from .. import motion, theme
from . import base, kit, marks
from .base import LIVE, Design, Facts, NavLook, PillFacts, PillLook, Scene, title as title_of

STEEL, STEEL_LOW = "#DCDFE3", "#C2C6CC"   # the frame, at its upper and at its lower edge
INK, DIM = "#17191D", "#3D4148"           # words on the steel
BOARD, LETTER, SAID = "#0C0D0F", "#F3F3EF", "#D9D9D4"
SIGN, SIGN_DIM = "#A9ACB3", "#8A8D95"     # the small labels on the board
GREEN, RED, AMBER = "#2FD16B", "#FF3B2F", "#FFB32C"
STOP = "#FF7A6E"                          # red as the colour of a label: light enough to read on a black button
BLOCK = "\u2588"                          # a flap that shows a block: one step of the level

PALETTE = theme.Palette(
    "light", window=STEEL, surface="#F4F5F7", raised="#CACED4", sunken="#CDD1D6", border="#AEB3BB",
    border_strong="#7F858F", text=INK, muted=DIM, faint="#4A4E56", accent=BOARD, accent_hover="#26282D",
    accent_text=LETTER, accent_soft="#C3C8CF", success="#0B5F3A", warning="#7A3F00", danger="#B3261E")

LAMPS = {"idle": GREEN, "loading": AMBER, "listening": RED, "handsfree": RED, "working": LETTER,
         "done": GREEN, "problem": AMBER}
SIGNS = {"idle": "YOUR KEY", "loading": "STAND BY", "listening": "ON AIR", "handsfree": "ON AIR",
         "working": "ONE MOMENT", "done": "DONE", "problem": "ATTENTION"}
WORDS = {"loading": "LOADING", "listening": "LISTENING", "handsfree": "HANDS-FREE", "working": "WRITING",
         "done": "WRITTEN", "problem": "STOPPED"}

DRUM = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"  # the order of the leaves on a flap's drum
LEAF, STEP = 0.07, 0.010     # seconds one leaf takes to fall, and each column starts after the one before
COLUMNS = (6, 40)            # the fewest and the most flaps a row of the board has
BOARD_ROWS = ("key1", "key2", "last0", "last1", "last2", "last3")
UNDER = 204                  # what stands under the board needs this much height
EDGE = 36                    # from the window's edge to the board's
COUNTERS = 236.0             # at most this far from one counter to the next: in a wide window they stay together
TRAY_NOTE = "Closing this window keeps dictation in the tray. Use the tray menu to quit."


# ---- flaps ------------------------------------------------------------------------------------

_tiles: dict[tuple, QImage] = {}
_columns: dict[int, QImage] = {}


def _ratio(painter: QPainter) -> float:
    device = painter.device()
    return float(device.devicePixelRatioF()) if device is not None else 1.0


def _face(painter: QPainter, rect: QRectF, char: str, colour: str) -> None:
    """A flap at rest: both leaves, the letter across them, the gap between them and the two pins.

    On a small flap the gap passes behind the letter: cut in two, small letters are hard to read."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    middle, small = y + h / 2, h < 26
    ground = QLinearGradient(0, y, 0, y + h)
    # The upper leaf leans towards the light, the lower one away from it: two tones, as on a real board.
    for at, shade in ((0.0, "#383B42"), (0.49, "#2B2E33"), (0.51, "#1A1B1F"), (1.0, "#101113")):
        ground.setColorAt(at, QColor(shade))
    kit.rounded(painter, rect, min(3.2, w * 0.12), ground)
    if h >= 20:  # the upper leaf's free edge
        painter.fillRect(QRectF(x + 1.5, y + 0.5, w - 3, 0.9), QColor(255, 255, 255, 24))

    def gap() -> None:
        painter.fillRect(QRectF(x, middle, w, h / 2), QColor(0, 0, 0, 22))  # the lower leaf lies in a little shade
        painter.fillRect(QRectF(x, middle - 0.6, w, 1.2), QColor(0, 0, 0, 235))

    if small:
        gap()
    if char == BLOCK:
        painter.fillRect(QRectF(x + w * 0.24, y + h * 0.22, w * 0.52, h * 0.56), QColor(colour))
    elif char.strip():
        face = kit.font(kit.DIN, h * 0.74, 600, width=80)
        metrics = QFontMetricsF(face)
        wide = metrics.horizontalAdvance(char)
        squeeze = min(1.0, (w - 1) / wide) if wide else 1.0  # a wide letter is set narrower, not smaller or cut off
        painter.save()
        painter.translate(x + w / 2, middle + metrics.capHeight() / 2)  # the gap runs through its middle
        painter.scale(squeeze, 1.0)
        painter.setFont(face)
        painter.setPen(QColor(colour))
        painter.drawText(QPointF(-wide / 2, 0), char)
        painter.restore()
    if not small:
        gap()
    if w >= 22:  # the pins the leaves turn on; on a small flap they would only be noise
        for side in (x - 0.5, x + w - 1.7):
            painter.fillRect(QRectF(side, middle - 2.5, 2.2, 5.0), QColor(60, 62, 68))


def _tile(char: str, w: int, h: int, colour: str, ratio: float) -> QImage:
    """The picture of a flap at rest; drawn once for each letter, size and colour."""
    key = (char, w, h, colour, ratio)
    image = _tiles.get(key)
    if image is None:
        if len(_tiles) > 1500:
            _tiles.clear()
        image = QImage(math.ceil(w * ratio), math.ceil(h * ratio), QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        _face(painter, QRectF(0, 0, w, h), char, colour)
        painter.end()
        _tiles[key] = image
    return image


def _flap(painter: QPainter, x: float, y: float, w: int, h: int, shown: str, colour: str, ratio: float,
          coming: str | None = None, phase: float = 0.0) -> None:
    """One flap. With `coming`, the leaf is `phase` (0..1) of its way down from `shown` to it."""
    old = _tile(shown, w, h, colour, ratio)
    if coming is None:
        painter.drawImage(QPointF(x, y), old)
        return
    new = _tile(coming, w, h, colour, ratio)
    half, wide, high = h / 2, float(old.width()), old.height() / 2
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(QRectF(x, y, w, half), new, QRectF(0, 0, wide, high))
    painter.drawImage(QRectF(x, y + half, w, half), old, QRectF(0, high, wide, high))
    if phase < 0.5:  # the upper leaf tips forward ...
        squash = max(0.04, math.cos(phase * math.pi))
        leaf = QRectF(x, y + half - half * squash, w, half * squash)
        painter.drawImage(leaf, old, QRectF(0, 0, wide, high))
        painter.fillRect(leaf, QColor(0, 0, 0, round(115 * phase * 2)))
        rim = leaf.top()
    else:            # ... and comes down as the lower one
        squash = max(0.04, -math.cos(phase * math.pi))
        leaf = QRectF(x, y + half, w, half * squash)
        painter.drawImage(leaf, new, QRectF(0, high, wide, high))
        painter.fillRect(leaf, QColor(0, 0, 0, round(115 * (1 - phase) * 2)))
        rim = leaf.bottom()
    painter.fillRect(QRectF(x + 0.5, rim - 0.6, w - 1, 1.2), QColor(255, 255, 255, 120))  # its free edge catches the light
    painter.fillRect(QRectF(x, y + half - 0.6, w, 1.2), QColor(0, 0, 0, 235))
    painter.restore()


def _between(old: str, new: str, index: int) -> list[str]:
    """The one or two leaves a flap shows on its way from `old` to `new`, in the order of its drum."""
    size = len(DRUM)
    start = DRUM.index(old) if old in DRUM else ord(old) % size
    way = ((DRUM.index(new) if new in DRUM else ord(new) % size) - start) % size
    if way < 2:
        way += size // 2
    count = 1 + (index + way) % 2
    leaves = [DRUM[(start + way * part // (count + 1)) % size] for part in range(1, count + 1)]
    return [leaf for leaf in leaves if leaf not in (old, new)]


class _Cell:
    __slots__ = ("shown", "queue", "phase", "wait")

    def __init__(self, shown: str = " "):
        self.shown = shown
        self.queue: list[str] = []  # the leaves still to fall; the last one is where it comes to rest
        self.phase = 0.0            # how far the falling leaf is, 0..1
        self.wait = 0.0             # seconds until this flap starts


class _Row:
    """One line of flaps, and where each of them is on its way to."""

    def __init__(self):
        self.cells: list[_Cell] = []

    def text(self) -> str:
        """What the row says once every leaf has fallen."""
        return "".join(cell.queue[-1] if cell.queue else cell.shown for cell in self.cells)

    def set(self, words: str, count: int, animated: bool, delay: float = 0.0) -> bool:
        """Say `words` on `count` flaps. True when some flap now has leaves to fall."""
        words = words.ljust(count)[:count]
        if len(self.cells) != count:  # another number of flaps: a new row, already in place
            self.cells = [_Cell(char) for char in words]
            return False
        moving = False
        for index, (cell, char) in enumerate(zip(self.cells, words, strict=True)):
            if char == (cell.queue[-1] if cell.queue else cell.shown):
                moving = moving or bool(cell.queue)
                continue
            if not animated:
                cell.shown, cell.queue, cell.phase, cell.wait = char, [], 0.0, 0.0
            elif cell.queue and cell.wait <= 0:  # a leaf is falling: let it land, then go on to the new letter
                cell.queue = [*cell.queue[:1], char]
                moving = True
            else:
                cell.queue = [*_between(cell.shown, char, index), char]
                cell.wait = delay + STEP * index
                moving = True
        return moving

    def open(self, delay: float = 0.0) -> bool:
        """Start from blank flaps and let the row fall into place."""
        moving = False
        for index, cell in enumerate(self.cells):
            goal = cell.queue[-1] if cell.queue else cell.shown
            cell.shown, cell.queue, cell.phase, cell.wait = " ", [], 0.0, 0.0
            if goal != " ":
                cell.queue = [*_between(" ", goal, index), goal]
                cell.wait = delay + STEP * index
                moving = True
        return moving

    def settle(self) -> None:
        for cell in self.cells:
            if cell.queue:
                cell.shown, cell.queue = cell.queue[-1], []
            cell.phase = cell.wait = 0.0

    def step(self, seconds: float) -> bool:
        moving = False
        for cell in self.cells:
            if not cell.queue:
                continue
            moving = True
            if cell.wait > 0:
                cell.wait -= seconds
                continue
            cell.phase += seconds / LEAF
            while cell.phase >= 1.0 and cell.queue:
                cell.shown = cell.queue.pop(0)
                cell.phase -= 1.0
            if not cell.queue:
                cell.phase = 0.0
        return moving

    def paint(self, painter: QPainter, x: float, y: float, w: int, h: int, gap: int, colour: str, ratio: float,
              tips: dict | None = None, name: str = "") -> None:
        for index, cell in enumerate(self.cells):
            at = x + index * (w + gap)
            if cell.queue and cell.wait <= 0:
                _flap(painter, at, y, w, h, cell.shown, colour, ratio, cell.queue[0], min(1.0, cell.phase))
                continue
            tip = tips.get((name, index), 0.0) if tips else 0.0
            if tip > 0.01 and not cell.queue:  # the pointer rests on it: its leaf tips a little
                _flap(painter, at, y, w, h, cell.shown, colour, ratio, cell.shown, 0.2 * tip)
            else:
                _flap(painter, at, y, w, h, cell.shown, colour, ratio)


def _lamp(painter: QPainter, x: float, y: float, radius: float, colour: str, bezel: bool = False) -> None:
    """A small lamp. On the steel it sits in a dark ring, as a panel lamp does."""
    painter.setPen(Qt.PenStyle.NoPen)
    if bezel:
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawEllipse(QPointF(x, y + 0.8), radius + 2.6, radius + 2.6)
        painter.setBrush(QColor(INK))
        painter.drawEllipse(QPointF(x, y), radius + 2.2, radius + 2.2)
    else:
        halo = QRadialGradient(QPointF(x, y), radius * 3.2)
        halo.setColorAt(0.0, kit.tone(colour, 0.43))
        halo.setColorAt(1.0, kit.tone(colour, 0.0))
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(x, y), radius * 3.2, radius * 3.2)
    painter.setBrush(QColor(colour))
    painter.drawEllipse(QPointF(x, y), radius, radius)
    painter.setBrush(QColor(255, 255, 255, 150))
    painter.drawEllipse(QPointF(x - radius * 0.28, y - radius * 0.3), radius * 0.32, radius * 0.32)


def _brushed(rows: int) -> QImage:
    """One narrow strip of brushed steel, `rows` device pixels high.

    Neighbouring rows share their streaks, and a streak is faint: the sheet reads as brushed
    metal behind the words of the bar, not as ruled lines."""
    top, low, streak = QColor(STEEL), QColor(STEEL_LOW), random.Random(7)
    grain = [streak.uniform(-1.0, 1.0) for _ in range(rows + 6)]
    data = bytearray()
    for row in range(rows):
        share = row / max(1, rows - 1)
        mark = sum(weight * grain[row + index] for index, weight in enumerate((1, 2, 3, 4, 3, 2, 1))) / 16
        pixel = []
        for a, b in ((top.blue(), low.blue()), (top.green(), low.green()), (top.red(), low.red())):
            value = a + (b - a) * share
            value = value + (255 - value) * mark * 0.20 if mark > 0 else value * (1 + mark * 0.05)
            pixel.append(round(value))
        data += bytes([*pixel, 255]) * 4
    return QImage(bytes(data), 4, rows, 16, QImage.Format.Format_RGB32).copy()


def _steel(painter: QPainter, widget) -> None:
    """Brushed steel across `widget`, as one sheet with whatever else on its parent is steel."""
    parent = widget.parentWidget()
    whole = parent.height() if parent is not None else widget.height()
    ratio = float(widget.devicePixelRatioF())
    rows = max(1, math.ceil(whole * ratio))
    column = _columns.get(rows)
    if column is None:
        if len(_columns) > 8:
            _columns.clear()
        column = _columns[rows] = _brushed(rows)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    painter.drawImage(QRectF(0, 0, widget.width(), widget.height()), column,
                      QRectF(1, widget.y() * ratio, 2, widget.height() * ratio))
    painter.restore()


def _groove(painter: QPainter, x: float, y: float, width: float) -> None:
    """A line cut into the steel: dark above, light below."""
    painter.fillRect(QRectF(x, y, width, 1), QColor(0, 0, 0, 40))
    painter.fillRect(QRectF(x, y + 1, width, 1), QColor(255, 255, 255, 110))


def _set_in(painter: QPainter, rect: QRectF, radius: float, depth: float = 3.0) -> None:
    """A black panel set into the steel. The opening is cut with a bevel: its upper edge lies in
    shade and its lower edge catches the light, and under its upper edge the panel is in shadow."""
    rim = rect.adjusted(-depth, -depth, depth, depth)
    bevel = QLinearGradient(0, rim.top(), 0, rim.bottom())
    for at, shade in ((0.0, QColor(72, 76, 84)), (0.12, QColor(118, 123, 132)), (0.80, QColor(176, 181, 189)),
                      (1.0, QColor(250, 251, 252))):
        bevel.setColorAt(at, shade)
    kit.rounded(painter, rim, radius + depth, bevel)
    ground = QLinearGradient(0, rect.top(), 0, rect.bottom())
    ground.setColorAt(0.0, QColor("#050506"))
    ground.setColorAt(min(1.0, (5 * depth + 8) / max(1.0, rect.height())), QColor(BOARD))
    ground.setColorAt(1.0, QColor("#111215"))
    kit.rounded(painter, rect, radius, ground)
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setClipPath(shape)
    painter.fillRect(QRectF(rect.x(), rect.bottom() - 1.2, rect.width(), 1.2), QColor(255, 255, 255, 20))
    painter.restore()


def _foot_line(painter: QPainter, left: float, right: float, baseline: float, facts: Facts) -> None:
    """The window's last line: whether anything leaves the computer, and what closing the window does.

    While text goes to a service, a lamp comes on in front of it."""
    bold, plain = kit.font(kit.UI, 13, 700), kit.font(kit.UI, 13, 400)
    x = left
    if not facts.local:
        _lamp(painter, x + 7, baseline - 4.5, 4.0, AMBER, bezel=True)
        x += 22
    x += kit.text(painter, x, baseline, facts.privacy_title, bold, INK if facts.local else PALETTE.warning) + 8
    x += kit.text(painter, x, baseline, kit.elide(facts.privacy, plain, right - x), plain, DIM)
    room = right - x - 28
    for note in (TRAY_NOTE, TRAY_NOTE.partition(". ")[0] + "."):  # whole, or its first sentence; never cut short
        if kit.advance(note, plain) <= room:
            kit.text(painter, right, baseline, note, plain, DIM, "r")
            break


# ---- words for the board ----------------------------------------------------------------------

def _key_lines(verb: str, key: str, tail: str, cols: int) -> tuple[str, str]:
    """The two rows at rest: "HOLD RIGHT CTRL" / "AND SPEAK". A long chord gets a row to itself."""
    verb, key, tail = verb.upper(), key.upper(), tail.rstrip(". ").upper()
    if len(f"{verb} {key}") <= cols:
        return f"{verb} {key}", tail
    if len(key) <= cols:  # the label above the rows says that this is the key
        return key, f"{verb} {tail}"
    cut = key.rfind("+", 0, cols) + 1 or cols  # a chord too long for one row breaks after a plus
    rest = key[cut:]
    return key[:cut], rest if len(rest) <= cols else rest[:cols - 1] + kit.ELLIPSIS


def _said(words: str, cols: int, rows: int) -> list[str]:
    """`words` in capitals on `rows` rows of `cols` flaps, broken between words; an ellipsis when there is more."""
    lines, line = [], ""
    for word in words.upper().split():
        while len(word) > cols:  # a word longer than the board goes on in the next row
            room = cols - len(line) - (1 if line else 0)
            if room >= 4:
                lines.append(f"{line} {word[:room]}".strip())
                word, line = word[room:], ""
            else:
                lines.append(line)
                line = ""
        trial = f"{line} {word}".strip()
        if len(trial) <= cols:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > rows:
        last = lines[rows - 1]
        lines = [*lines[:rows - 1], (last[:cols - 1].rstrip() if len(last) >= cols else last) + kit.ELLIPSIS]
    return lines + [""] * (rows - len(lines))


def _after_title(title: str, sentence: str) -> str:
    """The app's sentence without the word that already stands before it as its title:
    "Ready" and "Ready. Click a text field ..." would say it twice."""
    if not sentence.lower().startswith(title.lower()):
        return sentence
    rest = sentence[len(title):]
    if rest[:1].isalnum():  # another word that only begins the same way
        return sentence
    rest = rest.lstrip(" .:\u2014\u2013-")
    return rest[:1].upper() + rest[1:]


def _flow(words: str, face, first: float, rest: float, lines: int) -> tuple[list[str], bool]:
    """Break `words` into lines; the first has `first` pixels of room, the others `rest`. False: not all fitted."""
    out, line, room = [], "", first
    for word in words.split():
        trial = f"{line} {word}".strip()
        if kit.advance(trial, face) <= room:
            line = trial
        else:
            out.append(line)
            line, room = word, rest
    out.append(line)
    if len(out) <= lines:
        return out, True
    return [*out[:lines - 1], kit.elide(" ".join(out[lines - 1:]), face, rest if lines > 1 else first)], False


# ---- the home page ----------------------------------------------------------------------------

class Board(Scene):
    """The board in its frame. `Scene` says what it is given; this says where everything stands."""

    RIBBON_CELLS, RIBBON_BLOCKS = 10, 6  # the ribbon's word, and the level behind it

    def __init__(self, host):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._rows = {name: _Row() for name in (*BOARD_ROWS, "fig0", "fig1", "fig2", "fig3", "ribbon")}
        self._heard = 0.0                  # the level as the blocks show it: up at once, down gently
        self._hover: tuple[str, int] | None = None
        self._tips: dict[tuple[str, int], float] = {}
        self._open_due = True              # once, the board falls into place from blank flaps
        self._lay = SimpleNamespace(cols=0, rows=0)
        self._measure()
        self._sync(False)

    # ---- what there is to say ----------------------------------------------------------------

    def _key_rows(self) -> tuple[str, str]:
        facts, state = self.facts, self.state
        if state == "idle":
            return _key_lines(facts.verb, facts.key, facts.tail, self._lay.cols)
        if state in LIVE:
            return WORDS[state], self._ending()
        if state == "done" and facts.copied:  # the words wait on the clipboard; nothing was written yet
            return "COPIED", "CTRL+V TO PASTE"[:self._lay.cols]
        return WORDS[state], ""

    def _ending(self) -> str:
        """How the recording ends, as the app says it does (Facts.ends): the key is let go, or pressed."""
        facts = self.facts
        if facts.ends != "press":
            return "LET GO TO FINISH"
        key = facts.key.upper()
        for words in (f"PRESS {key} TO FINISH", f"{key} TO FINISH"):  # with the key's name, where the row has room
            if len(words) <= self._lay.cols:
                return words
        return "PRESS KEY TO FINISH"

    def _sync(self, animated: bool) -> None:
        """Put the facts on the flaps; `animated` lets the ones that change fall there."""
        lay, facts, rows = self._lay, self.facts, self._rows
        animated = animated and self.isVisible() and motion.clock().enabled
        first, second = self._key_rows()
        moving = rows["key1"].set(first, lay.cols, animated)
        moving = rows["key2"].set(second, lay.cols, animated, 0.03) or moving
        said = _said(facts.last, lay.cols, max(1, lay.rows))
        for index in range(4):
            words = said[index] if index < lay.rows else ""
            moving = rows[f"last{index}"].set(words, lay.cols, animated, 0.06 + 0.03 * index) or moving
        for index in range(4):
            number = facts.figures[index][0].upper() if index < len(facts.figures) else ""
            count = max(5, len(number))
            moving = rows[f"fig{index}"].set(number.rjust(count), count, animated, 0.02 * index) or moving
        moving = rows["ribbon"].set(title_of(self.state, self.facts).upper(), self.RIBBON_CELLS, animated) or moving
        if moving:
            motion.clock().add(self._tick)

    def state_changed(self, before: str) -> None:
        if self.state not in LIVE:
            self._heard = 0.0
        self._sync(True)

    def facts_changed(self, before) -> None:
        self._sync(True)

    def level_changed(self) -> None:
        level = self.level
        self._heard = level if level > self._heard else self._heard * 0.6 + level * 0.4
        if self.state in LIVE and self.isVisible():
            self.update(self._level_box())

    # ---- where everything stands -------------------------------------------------------------

    def _measure(self) -> None:
        width, height = float(self.width()), float(self.height())
        pad = 18.0 if width >= 900 else 14.0
        inner = max(120.0, width - 2 * EDGE - 2 * pad)
        least = 24 if width >= 900 else 20  # a board has at least this many flaps in a row, if they fit
        widest = (inner - (least - 1) * 4) / least
        room = height - 8 - UNDER
        rows, w = 4, 14
        for rows in (4, 3, 2):  # a low window shows fewer rows of the last dictation before the flaps get small
            tallest = (room - 106) / (rows + 2 + 0.13 * (rows + 1)) * 33 / 46
            w = int(min(widest, tallest, 50))
            if w >= 26:
                break
        w = max(14, w)
        while True:
            h, gap = round(w * 46 / 33), max(3, round(w * 4 / 33))
            between = max(5, round(h * 0.13))
            board = 106 + (rows + 2) * h + (rows + 1) * between
            if board <= room or w <= 14:
                break
            w -= 1
        cols = max(COLUMNS[0], min(COLUMNS[1], int((inner + gap) // (w + gap))))
        slack = max(0.0, room - board)
        top = round(8 + min(12.0, slack * 0.2))
        lay = SimpleNamespace(cols=cols, rows=rows, w=w, h=h, gap=gap, between=between, width=width, height=height)
        lay.board = QRectF(EDGE, top, width - 2 * EDGE, board)
        lay.x = round(EDGE + (width - 2 * EDGE - (cols * (w + gap) - gap)) / 2)
        lay.right = lay.x + cols * (w + gap) - gap
        lay.sign_y = top + 26
        lay.key_y = top + 38
        lay.said_y = lay.key_y + 2 * h + between + 50
        lay.band = QRectF(EDGE, round(lay.board.bottom() + 16 + min(10.0, slack * 0.15)), width - 2 * EDGE, 44)
        lay.rule = lay.band.bottom() + 12
        lay.count_y = round(lay.rule + 2 + 14 + min(10.0, slack * 0.15))
        lay.foot = height - 18
        lay.buttons = []
        x = width - EDGE + 3  # a button's face stands 3 pixels inside its widget
        for button in self.shown_buttons():
            size = button.sizeHint()
            x -= size.width()
            lay.buttons.append(QRect(round(x), round(lay.band.y() + (44 - size.height()) / 2), size.width(),
                                     size.height()))
            x -= 6
        lay.words_right = x - 12 if lay.buttons else width - EDGE
        self._lay = lay

    def place(self) -> None:
        before = (self._lay.cols, self._lay.rows)
        self._measure()
        if (self._lay.cols, self._lay.rows) != before:
            self._sync(False)
        if self.full:
            for button, box in zip(self.shown_buttons(), self._lay.buttons, strict=True):
                button.setGeometry(box)
        self._open()

    def _open(self) -> None:
        """Once, when the board is first on show: every row falls into place from blank flaps."""
        if not self._open_due or not self.full or not self.isVisible() or self.width() < 300:
            return
        self._open_due = False
        if not motion.clock().enabled:
            return
        moving = False
        for index, name in enumerate((*BOARD_ROWS, "fig0", "fig1", "fig2", "fig3")):
            moving = self._rows[name].open(0.035 * min(index, 6)) or moving
        if moving:
            motion.clock().add(self._tick)

    def _ribbon_box(self) -> QRectF:
        cells = self.RIBBON_CELLS + 1 + self.RIBBON_BLOCKS
        return QRectF(EDGE, (self.height() - 44) / 2, 32 + cells * 23 - 3 + 12, 44)

    def _level_cells(self) -> tuple[int, int]:
        """The first flap of the level on the first row, and how many there are."""
        used = len(WORDS.get(self.state, ""))
        return used + 1, max(0, min(self._lay.cols - used - 1, 12))

    def _level_box(self) -> QRect:
        lay = self._lay
        if not self.full:
            return self._ribbon_box().toAlignedRect()
        first, count = self._level_cells()
        return QRectF(lay.x + first * (lay.w + lay.gap) - 2, lay.key_y - 2, count * (lay.w + lay.gap) + 4,
                      lay.h + 4).toAlignedRect()

    # ---- movement ----------------------------------------------------------------------------

    def _tick(self, seconds: float) -> bool:
        still = not math.isfinite(seconds) or not self.isVisible()
        moving = False
        for row in self._rows.values():
            if still:
                row.settle()
            else:
                moving = row.step(seconds) or moving
        for key in list(self._tips):
            goal = 1.0 if key == self._hover else 0.0
            value = goal if still else self._tips[key] + (goal - self._tips[key]) * min(1.0, seconds * 18)
            if goal == 0.0 and value < 0.02:
                del self._tips[key]
            else:
                self._tips[key] = value
                moving = moving or abs(goal - value) > 0.01
        self.update()
        return moving

    def _flap_at(self, at: QPointF) -> tuple[str, int] | None:
        lay = self._lay
        column, inside = divmod(at.x() - lay.x, lay.w + lay.gap)
        if not 0 <= column < lay.cols or inside > lay.w:
            return None
        tops = [lay.key_y, lay.key_y + lay.h + lay.between]
        tops += [lay.said_y + index * (lay.h + lay.between) for index in range(lay.rows)]
        for name, top in zip(BOARD_ROWS, tops, strict=False):
            if top <= at.y() <= top + lay.h:
                return name, int(column)
        return None

    def _point(self, at: QPointF | None) -> None:
        hover = self._flap_at(at) if at is not None and self.full else None
        if hover != self._hover:
            self._hover = hover
            if hover is not None:
                self._tips.setdefault(hover, 0.0)
            motion.clock().add(self._tick)

    def mouseMoveEvent(self, event) -> None:
        self._point(event.position())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._point(None)
        super().leaveEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._open()

    def hideEvent(self, event) -> None:
        motion.clock().remove(self._tick)  # nothing falls while nobody can see it
        for row in self._rows.values():
            row.settle()
        self._tips.clear()
        self._hover = None
        super().hideEvent(event)

    # ---- drawing -----------------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        _steel(painter, self)
        ratio = _ratio(painter)
        if self.full:
            self._paint_board(painter, ratio)
            self._paint_frame(painter, ratio)
        else:
            self._paint_ribbon(painter, ratio)
        painter.end()

    def _paint_board(self, painter: QPainter, ratio: float) -> None:
        lay, facts, state, rows, tips = self._lay, self.facts, self.state, self._rows, self._tips
        board, x, w, h, gap = lay.board, lay.x, lay.w, lay.h, lay.gap
        _set_in(painter, board, 10, 3.0)
        small = kit.font(kit.DIN, 11.5 if h < 56 else 13, 600, width=95, spacing=1.6)
        _lamp(painter, x + 5, lay.sign_y - 4, 4.5, LAMPS[state])
        used = kit.text(painter, x + 18, lay.sign_y, SIGNS[state], small, SIGN)
        languages, model = base.line(facts)  # the model is left out while the sentence below names it
        line = "   \u00b7   ".join(part.strip() for part in f"{languages}\u00b7{model}".upper().split("\u00b7")
                                   if part.strip())
        kit.text(painter, lay.right, lay.sign_y, kit.elide(line, small, lay.right - x - 18 - used - 28), small,
                 SIGN_DIM, "r")
        rows["key1"].paint(painter, x, lay.key_y, w, h, gap, LETTER, ratio, tips, "key1")
        rows["key2"].paint(painter, x, lay.key_y + h + lay.between, w, h, gap, LETTER, ratio, tips, "key2")
        if state in LIVE:
            self._paint_level(painter, x, lay.key_y, w, h, gap, ratio, *self._level_cells(), rows["key1"].cells)
        label = lay.said_y - 12
        kit.text(painter, x, label, "LAST DICTATION", small, SIGN)
        words = facts.last_words or len(facts.last.split())
        count = f"{words} WORD{'' if words == 1 else 'S'}" if facts.last else "NOTHING YET"
        kit.text(painter, lay.right, label, count, small, SIGN_DIM, "r")
        for index in range(lay.rows):
            name = f"last{index}"
            rows[name].paint(painter, x, lay.said_y + index * (h + lay.between), w, h, gap, SAID, ratio, tips, name)

    def _paint_level(self, painter: QPainter, x: float, y: float, w: int, h: int, gap: int, ratio: float,
                     first: int, count: int, cells: list[_Cell]) -> None:
        """The voice in blocks: a flap for each step, the last one caught as it falls."""
        lit = self._heard * count
        for index in range(count):
            share = min(1.0, lit - index)
            if share <= 0:
                break
            cell = cells[first + index] if first + index < len(cells) else None
            if cell is not None and (cell.queue or cell.shown != " "):
                continue  # this flap is still on its way to blank
            at = x + (first + index) * (w + gap)
            if share >= 1.0:
                _flap(painter, at, y, w, h, BLOCK, LETTER, ratio)
            else:
                _flap(painter, at, y, w, h, " ", LETTER, ratio, BLOCK, share)

    def _paint_frame(self, painter: QPainter, ratio: float) -> None:
        """What stands on the steel under the board: now, the figures, the footer."""
        lay, facts, state = self._lay, self.facts, self.state
        band, width = lay.band, lay.width
        strong, body = kit.font(kit.UI, 19, 700), kit.font(kit.UI, 15, 400)
        title = title_of(state, facts)
        left = band.x() + 26
        limit = max(60.0, lay.words_right - left)
        title_width = kit.advance(title, strong)
        first = limit - title_width - 12
        hint = " ".join(facts.hint.split()) if state == "idle" else ""
        # What the board does not say already: while the microphone is on, that is the way out.
        sentence = _after_title(title, base.aside(state, facts))
        if kit.advance(sentence, body) <= first:
            lines, face = [sentence], body
            baselines = [band.y() + 18, band.y() + 39] if hint else [band.y() + 29]
        else:
            lines, fits = _flow(sentence, body, first, limit, 2)
            face, baselines, hint = body, [band.y() + 18, band.y() + 39], ""
            if not fits:  # a long sentence is set smaller before any of it is left out
                face = kit.font(kit.UI, 13.5, 400)
                lines, fits = _flow(sentence, face, first, limit, 3)
                baselines = [band.y() + 13, band.y() + 31, band.y() + 49]
        _lamp(painter, band.x() + 9, baselines[0] - 6.5, 5, LAMPS[state], bezel=True)
        kit.text(painter, left, baselines[0], title, strong, INK)
        for index, words in enumerate(lines):
            start = left + title_width + 12 if index == 0 else left
            kit.text(painter, start, baselines[index], kit.elide(words, face, first if index == 0 else limit), face,
                     DIM)
        if hint:
            quiet = kit.font(kit.UI, 13.5, 400)
            kit.text(painter, left, baselines[1], kit.elide(hint, quiet, limit), quiet, DIM)

        _groove(painter, EDGE, lay.rule, width - 2 * EDGE)
        column = min((width - 2 * EDGE) / 4, COUNTERS)  # one group at the left, however wide the window is
        caption = kit.font(kit.UI, 13.5, 500)
        for index, (_number, name) in enumerate(facts.figures[:4]):
            row = self._rows[f"fig{index}"]
            count = len(row.cells)
            w = max(10, min(24, int((column - 28) / count) - 3))
            h = round(w * 1.5)
            x = round(EDGE + index * column)
            _set_in(painter, QRectF(x, lay.count_y, count * (w + 3) + 9, 48), 6, 2.0)
            row.paint(painter, x + 6, lay.count_y + (48 - h) // 2, w, h, 3, LETTER, ratio)
            kit.text(painter, x + 2, lay.count_y + 70, kit.elide(name, caption, column - 12), caption, DIM)

        _foot_line(painter, EDGE, width - EDGE, lay.foot, facts)

    def _paint_ribbon(self, painter: QPainter, ratio: float) -> None:
        """Above the history and the guide: a short row that names what is going on, and the app's sentence."""
        state, box = self.state, self._ribbon_box()
        w, h, gap = 20, 28, 3
        _set_in(painter, box, 8, 2.0)
        _lamp(painter, box.x() + 17, box.center().y(), 4.5, LAMPS[state])
        x, y = box.x() + 32, box.y() + 8
        self._rows["ribbon"].paint(painter, x, y, w, h, gap, LETTER, ratio)
        first = self.RIBBON_CELLS + 1
        for index in range(self.RIBBON_BLOCKS):
            _flap(painter, x + (first + index) * (w + gap), y, w, h, " ", LETTER, ratio)
        if state in LIVE:
            self._paint_level(painter, x, y, w, h, gap, ratio, first, self.RIBBON_BLOCKS, [])
        left = box.right() + 18
        limit = self.width() - EDGE - left
        if limit > 80:
            face = kit.font(kit.UI, 14, 400)
            lines, _fits = _flow(_after_title(title_of(state, self.facts), self.facts.status), face, limit, limit, 2)
            baseline = box.center().y() + (5 if len(lines) == 1 else -5)
            for index, words in enumerate(lines):
                kit.text(painter, left, baseline + index * 20, kit.elide(words, face, limit), face, DIM)
        _groove(painter, 0, self.height() - 2, self.width())


# ---- the floating pill --------------------------------------------------------------------------

def _even(words: str, face, room: float) -> list[str] | None:
    """`words` on two lines of at most `room` pixels, about as long as each other, broken after a
    sentence where that is nearly as even. None where two such lines cannot hold them."""
    tokens = re.findall(r"\S+\s*", words)
    best: tuple[float, list[str]] | None = None
    for cut in range(1, len(tokens)):
        first, second = "".join(tokens[:cut]).rstrip(" \u00b7"), "".join(tokens[cut:]).strip(" \u00b7")
        if not first or not second:
            continue
        widest = max(kit.advance(first, face), kit.advance(second, face))
        if widest > room:
            continue
        whole = first[-1] in ".!?:" or tokens[cut - 1].strip() == "\u00b7" or tokens[cut].strip() == "\u00b7"
        score = widest - (60.0 if whole else 0.0)
        if best is None or score < best[0]:
            best = (score, [first, second])
    return best[1] if best is not None else None


def _two(words: str, face, room: float) -> list[str]:
    """`words` on two lines of at most `room` pixels. Only words that two lines cannot hold end in an ellipsis."""
    even = _even(words, face, room)
    if even is not None:
        return even
    tokens = re.findall(r"\S+\s*", words)
    first, cut = "", 0  # too much for two lines: fill the first, cut the second short
    while cut < len(tokens) and (not first or kit.advance((first + tokens[cut]).rstrip(), face) <= room):
        first += tokens[cut]
        cut += 1
    return [first.rstrip(" \u00b7"), kit.elide("".join(tokens[cut:]).strip(" \u00b7"), face, room)]


def _parts(text: str) -> tuple[str, str, str]:
    """The pill's words as the word for the flaps, a counter of seconds, and whatever else there is to say."""
    pieces = [piece.strip() for piece in text.split("\u00b7")]
    head, tail = pieces[0], "  \u00b7  ".join(piece for piece in pieces[1:] if piece)
    counter = ""
    timed = re.fullmatch(r"(.*?)\s{2,}(\d+\s?s)", head)
    if timed:
        head, counter = timed.group(1), timed.group(2)
    return head.rstrip("\u2026. "), counter, tail


class FlapPill(PillLook):
    """A black box with a lamp. A short word stands on flaps; a sentence is set in plain capitals.

    Nothing the pill has to say is cut short while a second line can hold it: a sentence too long
    for one line is set on two, and words that do not fit beside the flaps stand under them."""

    HEIGHT = 56
    LINE = 20        # a second line makes the pill this much higher
    WIDEST = 620     # the window lets a pill be this wide and no wider
    W, H, GAP = 16, 30, 2
    STATES = ("listening", "handsfree", "working", "done")  # the ones whose word stands on flaps
    LONGEST = 12                                            # flaps for one word

    def __init__(self):
        self._head = ""     # the word on the flaps
        self._was = ""      # the one before it, while the flaps still fall
        self._since = 0.0   # PillFacts.phase when the word changed

    @staticmethod
    def _face():
        return kit.font(kit.DIN, 15, 600, width=90, spacing=0.7)

    def _plan(self, facts: PillFacts) -> SimpleNamespace:
        head, counter, tail = _parts(facts.text)
        flaps = facts.state in self.STATES and 0 < len(head) <= self.LONGEST
        lamp = LAMPS.get(facts.state, "")
        pitch = self.W + self.GAP
        lead = fixed = 30.0 if lamp else 16.0  # from the box's left edge to the first flap or word
        meter = facts.mode if flaps and facts.meter else ""
        if flaps:
            fixed += len(head) * pitch - self.GAP
            if meter == "level":
                fixed += 8 + 6 * pitch - self.GAP
            elif meter:
                fixed += pitch
            cells = max(3, len(counter)) if counter else 0
            if cells:
                fixed += 10 + cells * pitch - self.GAP
            words = tail.upper()
        else:
            cells = 0
            words = "  \u00b7  ".join(" ".join(piece.split()) for piece in facts.text.split("\u00b7")).upper()
        chip = facts.chip.upper()
        if chip:
            fixed += 12 + len(chip) * pitch - self.GAP
        fixed += 14
        gap = 12.0 if flaps and words else 0.0
        return SimpleNamespace(head=head.upper(), counter=counter.upper(), cells=cells, words=words, flaps=flaps,
                               lamp=lamp, meter=meter, chip=chip, lead=lead, fixed=fixed, gap=gap,
                               wide=kit.advance(words, self._face()) if words else 0.0)

    def _lines(self, plan: SimpleNamespace, width: float) -> tuple[list[str], bool]:
        """The words as they stand in a pill `width` pixels wide, and whether they stand under the flaps."""
        if not plan.words:
            return [], False
        beside = width - 10 - plan.fixed - plan.gap
        if plan.wide <= beside + 0.5:
            return [plan.words], False
        if plan.flaps:
            return [kit.elide(plan.words, self._face(), width - 10 - plan.lead - 14)], True
        return _two(plan.words, self._face(), beside), False

    def width(self, facts: PillFacts) -> int:
        plan = self._plan(facts)
        single = math.ceil(plan.fixed + plan.gap + plan.wide) + 10
        if single <= self.WIDEST or not plan.words:
            return single
        if plan.flaps:  # the words get a line of their own under the flaps
            return math.ceil(max(plan.fixed, plan.lead + plan.wide + 14)) + 10
        face = self._face()
        lines = _even(plan.words, face, self.WIDEST - 10 - plan.fixed)
        if lines is None:  # more than two lines hold: the pill is as wide as it may be, and shows what it can
            return self.WIDEST
        return math.ceil(plan.fixed + max(kit.advance(line, face) for line in lines)) + 10

    def height(self, facts: PillFacts, width: int) -> int:
        lines, under = self._lines(self._plan(facts), width)
        return self.HEIGHT + (self.LINE if under or len(lines) > 1 else 0)

    def paint(self, painter: QPainter, rect: QRectF, facts: PillFacts) -> None:
        plan, ratio = self._plan(facts), _ratio(painter)
        w, h, pitch = self.W, self.H, self.W + self.GAP
        box = QRectF(rect.x() + 5, rect.y() + 3, rect.width() - 10, rect.height() - 10)
        lines, under = self._lines(plan, rect.width())
        row = box.y() + 23 if plan.flaps else box.center().y()  # the middle of the flaps, or of the words
        for index, alpha in enumerate((30, 20, 12, 6)):  # the box stands a little above what is under it
            kit.rounded(painter, QRectF(box.x() - index * 0.9, box.y() + 2 + index * 1.4, box.width() + index * 1.8,
                                        box.height()), 9 + index, QColor(0, 0, 0, alpha))
        kit.rounded(painter, box.adjusted(0.5, 0.5, -0.5, -0.5), 9, "#08090A", pen="#3A3C41")
        x, y = box.x() + plan.lead, box.y() + 8
        if plan.lamp:
            _lamp(painter, box.x() + 17, row, 4.5, plan.lamp)
        end = box.right() - 14
        if plan.chip:  # the language, at the right end
            end -= len(plan.chip) * pitch - self.GAP
            for index, char in enumerate(plan.chip):
                _flap(painter, end + index * pitch, y, w, h, char, SIGN, ratio)
            end -= 12
        if plan.flaps:
            x = self._word(painter, x, y, plan.head, facts, ratio)
            if plan.meter == "level":
                x = self._level(painter, x + 8, y, facts, ratio)
            elif plan.meter == "dots":
                x = self._busy(painter, x + self.GAP, y, facts, ratio)
            elif plan.meter == "check":
                x = self._tick(painter, x + self.GAP, y, facts, ratio)
            if plan.cells:
                x += 10
                for index, char in enumerate(plan.counter.rjust(plan.cells)):
                    _flap(painter, x + index * pitch, y, w, h, char, SAID, ratio)
                x += plan.cells * pitch - self.GAP
            x += plan.gap
        face, colour = self._face(), SIGN if plan.flaps else LETTER
        if under:
            kit.text(painter, box.x() + plan.lead, box.y() + 57, lines[0], face, colour)
        elif len(lines) == 1 and end - x > 24:
            kit.text(painter, x, row + 5.5, kit.elide(lines[0], face, end - x), face, colour)
        elif len(lines) > 1:
            for index, words in enumerate(lines):
                kit.text(painter, x, row + 5.5 + (index - 0.5) * self.LINE, kit.elide(words, face, end - x), face,
                         colour)

    def _word(self, painter: QPainter, x: float, y: float, head: str, facts: PillFacts, ratio: float) -> float:
        """The word on its flaps. When it changes, the flaps fall to the new one, left to right."""
        if head != self._head:
            self._was, self._head, self._since = self._head, head, facts.phase
        age = facts.phase - self._since if facts.phase > 0 else math.inf  # no animation: the word stands at once
        if age < 0:
            age = math.inf
        pitch = self.W + self.GAP
        for index, char in enumerate(head):
            before = self._was[index] if index < len(self._was) else " "
            turn = (age - 0.014 * index) / 0.055
            if turn >= 1.0 or before == char:
                _flap(painter, x + index * pitch, y, self.W, self.H, char, LETTER, ratio)
            elif turn <= 0.0:
                _flap(painter, x + index * pitch, y, self.W, self.H, before, LETTER, ratio)
            else:
                _flap(painter, x + index * pitch, y, self.W, self.H, before, LETTER, ratio, char, turn)
        return x + len(head) * pitch - self.GAP

    def _level(self, painter: QPainter, x: float, y: float, facts: PillFacts, ratio: float) -> float:
        pitch, lit = self.W + self.GAP, min(1.0, max(0.0, facts.level)) * 6
        for index in range(6):
            share = min(1.0, lit - index)
            colour = RED if facts.clipping and lit - index <= 1.0 else LETTER  # too loud: the top block is red
            if share >= 1.0:
                _flap(painter, x + index * pitch, y, self.W, self.H, BLOCK, colour, ratio)
            elif share > 0.0:
                _flap(painter, x + index * pitch, y, self.W, self.H, " ", colour, ratio, BLOCK, share)
            else:
                _flap(painter, x + index * pitch, y, self.W, self.H, " ", LETTER, ratio)
        return x + 6 * pitch - self.GAP

    def _busy(self, painter: QPainter, x: float, y: float, facts: PillFacts, ratio: float) -> float:
        """One flap that keeps turning while the words are written."""
        if facts.phase <= 0:
            _flap(painter, x, y, self.W, self.H, BLOCK, LETTER, ratio)
        else:
            turn, part = divmod(facts.phase / 0.36, 1.0)
            shown, coming = (BLOCK, " ") if int(turn) % 2 else (" ", BLOCK)
            fall = part * 1.8
            if fall >= 1.0:
                _flap(painter, x, y, self.W, self.H, coming, LETTER, ratio)
            else:
                _flap(painter, x, y, self.W, self.H, shown, LETTER, ratio, coming, fall)
        return x + self.W

    def _tick(self, painter: QPainter, x: float, y: float, facts: PillFacts, ratio: float) -> float:
        _flap(painter, x, y, self.W, self.H, " ", LETTER, ratio)
        if facts.tick > 0.02:
            painter.save()
            painter.setClipRect(QRectF(x, y, self.W * min(1.0, facts.tick), self.H))
            marks.check(painter, QRectF(x - 1, y + 6, 18, 18), GREEN)
            painter.restore()
        return x + self.W


# ---- the bar with the window's places -----------------------------------------------------------

class Rail(NavLook):
    """Plain words on the steel; a black bar under the place on show."""

    column = 0   # the names run to the edges, where the board ends, however wide the window is
    margin = 22  # with the room a name keeps around its word, "Home" then begins where the board does

    def paint_bar(self, painter: QPainter, nav, at: float, span: float) -> None:
        if getattr(nav.window(), "scene", None) is not None:  # the main window's bar is one sheet with the scene
            _steel(painter, nav)
        else:                                                  # the tabs of a dialog stand on a cut line
            _groove(painter, 0, nav.height() - 5, nav.width())
        width = max(12.0, span - 30)
        painter.fillRect(QRectF(at - width / 2, 49, width, 3), QColor(INK))

    def paint_note(self, painter: QPainter, note, hover: float, chosen: float, focus: bool) -> None:
        rect = QRectF(note.rect())
        face = kit.font(kit.UI, 15, 500 + 20 * round(10 * chosen))
        if not note.isEnabled():
            colour = kit.blend(DIM, STEEL, 0.38)
        else:
            colour = kit.blend(DIM, INK, max(hover, chosen))
        kit.text(painter, rect.center().x(), 35, note.text(), face, colour, "c")
        if hover > 0.01 and chosen < 0.5:  # under the pointer the bar shows where it would go
            width = (rect.width() - 30) * hover
            painter.fillRect(QRectF(rect.center().x() - width / 2, 50, width, 1.5), kit.tone(INK, 0.55 * hover))
        if focus:
            kit.focus_ring(painter, QRectF(rect.x() + 5, 15, rect.width() - 10, 30), 4, INK)


# ---- the design ---------------------------------------------------------------------------------

def _button_face():
    return kit.font(kit.DIN, 14, 600, width=92, spacing=1.1)


def _fitted(label: str, face, room: float) -> str:
    """`label`, shortened only when it really is wider than `room`."""
    return label if kit.advance(label, face) <= room + 1 else kit.elide(label, face, room)


def _lamped(button) -> bool:
    return bool(button.property("stop")) or button.isCheckable()


class Departures(Design):
    id = "departures"
    label = "Departures"
    blurb = "A split-flap board in a steel frame. Your words clatter into place."
    nav = Rail()
    pill = FlapPill()
    FOOT = 42

    def palette(self, appearance: str = "dark") -> theme.Palette:
        return PALETTE

    def paint_foot(self, painter: QPainter, rect: QRectF, facts: Facts) -> None:
        """Under the first-run guide: the lower rail of the frame, with the last line of the home page on it."""
        device = painter.device()
        if isinstance(device, QWidget):
            _steel(painter, device)
        else:
            painter.fillRect(rect, QColor(STEEL_LOW))
        _groove(painter, rect.x(), rect.y(), rect.width())
        _foot_line(painter, rect.x() + EDGE, rect.right() - EDGE, rect.bottom() - 16, facts)

    def stylesheet(self, palette: theme.Palette) -> str:
        """The usual controls with squarer corners, as on a panel, and tooltips in the board's colours."""
        return theme.stylesheet(palette) + f"""
QToolTip {{ background: {BOARD}; color: {LETTER}; border: 1px solid #3A3C41; border-radius: 4px; }}
QPlainTextEdit, QLineEdit, QComboBox, QSpinBox {{ border-radius: 5px; }}
QListWidget {{ border-radius: 7px; }}
QListWidget::item {{ border-radius: 4px; }}
QCheckBox::indicator {{ border-radius: 3px; }}
QLabel#step {{ background: {BOARD}; color: {LETTER}; border-radius: 4px; }}
QLabel#badge {{ border-radius: 4px; }}
QFrame#offer {{ border-radius: 6px; }}
QMenu {{ border-radius: 6px; }}
QMenu::item {{ border-radius: 4px; }}
QSlider::handle:horizontal {{ border-radius: 3px; }}
"""

    def scene(self, host) -> Scene:
        return Board(host)

    def mark(self, painter: QPainter, rect: QRectF, recording: bool = False) -> None:
        """A flap with W on it and a lamp: green at rest, red while the microphone is on.

        Small, the letter moves down and to the left and the gap between the leaves passes behind it,
        so that the lamp has a corner of its own and the letter stays whole."""
        side, small = rect.width(), rect.width() < 40
        ground = QLinearGradient(0, rect.top(), 0, rect.bottom())
        for at, shade in ((0.0, "#303238"), (0.495, "#1F2125"), (0.505, "#15161A"), (1.0, "#0B0C0E")):
            ground.setColorAt(at, QColor(shade))
        kit.rounded(painter, rect, side * 0.20, ground)
        line = max(1.0, round(side * 0.024))
        gap = QRectF(rect.left(), round(rect.center().y() - line / 2), side, line)
        face = kit.font(kit.DIN, side * (0.70 if small else 0.74), 700, width=82)
        metrics = QFontMetricsF(face)
        centre = QPointF(rect.left() + side * (0.44 if small else 0.5), rect.top() + side * (0.56 if small else 0.5))
        if small:
            painter.fillRect(gap, QColor(0, 0, 0, 200))
        painter.setFont(face)
        painter.setPen(QColor(LETTER))
        painter.drawText(QPointF(centre.x() - metrics.horizontalAdvance("W") / 2, centre.y() + metrics.capHeight() / 2),
                         "W")
        if not small:
            painter.fillRect(gap, QColor(0, 0, 0, 235))
        if side >= 64:
            for pin in (rect.left(), rect.right() - side * 0.035):
                painter.fillRect(QRectF(pin, rect.center().y() - side * 0.05, side * 0.035, side * 0.10),
                                 QColor(70, 72, 78))
        reach = side * (0.115 if small else 0.062)
        lamp = QPointF(rect.right() - side * (0.19 if small else 0.155), rect.top() + side * (0.19 if small else 0.155))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(RED if recording else GREEN))
        painter.drawEllipse(lamp, reach, reach)
        if side >= 64:
            painter.setBrush(QColor(255, 255, 255, 140))
            painter.drawEllipse(QPointF(lamp.x() - reach * 0.28, lamp.y() - reach * 0.3), reach * 0.3, reach * 0.3)

    def button_size(self, button, words: float, line: float) -> QSize | None:
        width = math.ceil(kit.advance(button.text().upper(), _button_face()))
        if button.objectName() == "ghost":
            return QSize(width + 24, 36)
        return QSize(width + 48 + (16 if _lamped(button) else 0), 44)

    def paint_button(self, painter: QPainter, button, hover: float, press: float, light: float) -> bool:
        """A push button on a panel: black with white capitals, or an outline; it goes down when pressed."""
        rect, kind, enabled = QRectF(button.rect()), button.objectName(), button.isEnabled()
        face = _button_face()
        label = button.text().upper()
        if kind == "ghost":
            colour = kit.blend(DIM, INK, hover) if enabled else kit.blend(DIM, STEEL, 0.5)
            label = _fitted(label, face, rect.width() - 8)
            width = kit.text(painter, rect.center().x(), rect.center().y() + 5, label, face, colour, "c")
            painter.fillRect(QRectF(rect.center().x() - width / 2, rect.center().y() + 10, width, 1.2),
                             kit.tone(colour, 0.35 + 0.65 * hover))
            if button.keyboard_focus:
                kit.focus_ring(painter, rect.adjusted(1, 1, -1, -1), 5, INK)
            return True
        stop = bool(button.property("stop")) and enabled
        checked = button.isCheckable() and button.isChecked()
        solid = kind == "primary" or stop or checked
        body = rect.adjusted(3, 3, -3, -4.5)
        if enabled:
            body.translate(0, 1.5 * press)
        if solid and enabled:
            if press < 0.98:  # it stands above the panel until it is pressed
                kit.rounded(painter, QRectF(body).translated(0, 1.8 * (1 - press) + 0.4), 6,
                            QColor(0, 0, 0, round(80 * (1 - press))))
            ground = QLinearGradient(0, body.top(), 0, body.bottom())
            lift = hover * (1 - press) * (0.5 if stop else 1.0)
            ground.setColorAt(0.0, kit.blend("#2B2D32", "#41444B", lift))
            ground.setColorAt(1.0, kit.blend("#121316", "#1E2024", lift))
            kit.rounded(painter, body, 6, ground)
            if hover > 0.01:  # a little light under the pointer
                sheen = QRadialGradient(QPointF(light, body.top()), body.height() * 1.6)
                sheen.setColorAt(0.0, QColor(255, 255, 255, round(34 * hover)))
                sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
                kit.rounded(painter, body, 6, sheen)
            colour = QColor(STOP if stop else LETTER)
        elif solid:
            kit.rounded(painter, body.adjusted(0.5, 0.5, -0.5, -0.5), 6, "#C6CAD0", pen="#AEB3BB")
            colour = QColor("#5E636B")
        else:
            fill = QColor(255, 255, 255, round(70 + 110 * hover - 50 * press)) if enabled else QColor(255, 255, 255, 30)
            kit.rounded(painter, body.adjusted(0.75, 0.75, -0.75, -0.75), 6, fill,
                        pen=INK if enabled else "#8A9099", pen_width=1.5)
            colour = QColor(INK if enabled else "#5E636B")
        left, room = body.left() + 18, body.width() - 36
        if _lamped(button):
            lit = RED if stop else GREEN if checked else "#3A3C41"
            _lamp(painter, body.left() + 19, body.center().y(), 4.0, lit, bezel=not solid or not enabled)
            left, room = left + 16, room - 16
        label = _fitted(label, face, room)
        kit.text(painter, left + (room - kit.advance(label, face)) / 2, body.center().y() + 5, label, face, colour)
        if button.keyboard_focus:
            painter.setPen(QPen(QColor(INK), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), 8.5, 8.5)
        return True

    def paint_keycap(self, painter: QPainter, key, down: float, hover: float) -> bool:
        """The key as a short row of flaps on a black plate. Their leaves tip while the real key is down."""
        plate = QRectF(key.rect()).adjusted(1, 1, -1, -1)
        words = key.text().upper()
        count, pad, ratio = max(1, len(words)), 5.0 + key.scale, _ratio(painter)
        w = max(4, min(int((plate.width() - 2 * pad + 1) / count) - 1, round(10 * key.scale)))
        h = max(8, min(int(plate.height() - 2 * pad), round(24 * key.scale)))
        kit.rounded(painter, plate.adjusted(-0.5, -0.5, 0.5, 1.5), 6.5, QColor(255, 255, 255, 110))
        kit.rounded(painter, plate, 6, kit.blend(BOARD, "#202227", hover))
        x = round(plate.center().x() - (count * (w + 1) - 1) / 2)
        y = round(plate.center().y() - h / 2)
        for index, char in enumerate(words):
            if down > 0.01:
                _flap(painter, x + index * (w + 1), y, w, h, char, LETTER, ratio, char, 0.22 * min(1.0, down))
            else:
                _flap(painter, x + index * (w + 1), y, w, h, char, LETTER, ratio)
        return True


DESIGN = Departures()
