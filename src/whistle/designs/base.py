"""What a design is made of, and the parts it can replace.

`Scene` is the painted home: the window hands it what there is to say (`Facts`) and the
real buttons, and the scene decides where everything stands and how it moves. `PillLook`
paints the floating pill from `PillFacts`. `NavLook` draws the line the window's places
stand on.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .. import theme

ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
STATES = ("idle", "loading", "listening", "handsfree", "working", "done", "problem")
# One word for each of them, as a heading beside the app's own sentence about now.
TITLES = {"idle": "Ready", "loading": "Loading", "listening": "Listening", "handsfree": "Hands-free",
          "working": "Writing", "done": "Written", "problem": "Problem"}
LIVE = ("listening", "handsfree")  # the microphone is on


def title(state: str, facts: Facts) -> str:
    """The heading for `state`. A dictation that waits on the clipboard was not written yet."""
    return "Copied" if state == "done" and facts.copied else TITLES[state]


def aside(state: str, facts: Facts) -> str:
    """The sentence beside the heading: what the app says, less what the heading and the picture already say.

    While the microphone is on, a scene shows how the dictation ends (`Facts.ends`), so the
    app's "Listening — let go to finish." would say it twice. What is left to say is the way out."""
    words = facts.status.strip()
    if state in LIVE and " — " in words:
        keep = state == "listening" and facts.mode == "hold_or_toggle" and facts.ends == "release"
        return ("Tap the key to keep recording. " if keep else "") + ("Escape cancels." if facts.escape else "")
    head = title(state, facts)
    for lead in (f"{head}. ", f"{head} — "):
        if words.startswith(lead) and len(words) > len(lead):
            return words[len(lead):]
    return words


def line(facts: Facts) -> tuple[str, str]:
    """The languages and the speech model, apart. The model is "" while the app's sentence names
    it. A model that is on its way is said in the model's place: that is the news."""
    languages, _, model = facts.line.partition("   ·   ")
    model = model.strip()
    if facts.fetch:
        return languages.strip(), facts.fetch
    return languages.strip(), "" if model and model in facts.status else model


@dataclass(frozen=True)
class Facts:
    """Everything the home page says, as plain words. The window's own controls hold them."""

    verb: str = "Hold"                # "Hold" or "Press"
    key: str = "Right Ctrl"
    tail: str = "and speak."
    hint: str = ""                    # what letting go, a double tap and Escape do
    status: str = ""                  # the app's sentence about now
    line: str = ""                    # languages and speech model
    fetch: str = ""                   # a model that is being downloaded, and how far: "" when none is
    last: str = ""                    # the last dictation, "" when there is none
    last_words: int = 0               # how many words it has, counted before it was shortened for the page
    copied: bool = False              # it was put on the clipboard for the user to paste, not written
    figures: tuple[tuple[str, str], ...] = ()  # (number as shown, caption), four of them
    privacy_title: str = "On this PC"
    privacy: str = ""
    local: bool = True                # nothing leaves the computer
    mode: str = "hold_or_double_tap"  # config.SHORTCUT_MODES
    pressed: bool = False             # the dictation key is down
    ends: str = "release"             # while the microphone is on: letting go of the key ends it, or a "press"
    escape: bool = True               # Escape cancels a dictation
    page: str = "home"                # "home", "history" or "guide"


@dataclass(frozen=True)
class PillFacts:
    """What the floating pill shows at this moment."""

    text: str = ""
    state: str = "info"     # "listening", "handsfree", "working", "done", "problem" or "info"
    mode: str = "level"     # of the meter: "level", "dots" or "check"
    meter: bool = False     # the meter is on show
    level: float = 0.0      # 0..1
    clipping: bool = False
    phase: float = 0.0      # seconds the pill has been animating
    tick: float = 0.0       # 0..1, how far the tick of "done" is drawn
    chip: str = ""          # a language code, or ""


class Scene(QWidget):
    """The painted home of a design. In full it is the whole page; above the history and the
    first-run guide it is a ribbon `RIBBON` pixels high that still shows what is going on."""

    RIBBON = 84

    def __init__(self, host):
        super().__init__()
        self.host = host            # the main window
        self.state = "idle"
        self.level = 0.0
        self.facts = host.facts()
        self.buttons: tuple = ()    # the window's real buttons while they stand in the scene
        self.setMouseTracking(True)

    @property
    def full(self) -> bool:
        return self.facts.page == "home"

    def set_state(self, state: str) -> None:
        state = state if state in STATES else "idle"
        if state != self.state:
            before, self.state = self.state, state
            self.state_changed(before)
            self.update()

    def set_level(self, level: float) -> None:
        self.level = min(1.0, max(0.0, float(level)))
        self.level_changed()

    def refresh(self) -> None:
        """The window has something new to say."""
        before, self.facts = self.facts, self.host.facts()
        self.facts_changed(before)
        self.setAccessibleName(self.facts.status)
        self.setAccessibleDescription(self.facts.last)
        self.place()
        self.update()

    def seat(self, buttons) -> None:
        """Take the window's buttons in, or give them back with an empty list."""
        self.buttons = tuple(buttons)
        self.place()

    def shown_buttons(self) -> list:
        return [button for button in self.buttons if not button.isHidden()]

    # ---- for a design to fill in -----------------------------------------------------------

    def state_changed(self, before: str) -> None:
        pass

    def level_changed(self) -> None:
        self.update()

    def facts_changed(self, before: Facts) -> None:
        pass

    def place(self) -> None:
        """Put the seated buttons where they belong."""

    # ---- housekeeping ------------------------------------------------------------------------

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:  # a seated button changed its words or was shown
            self.place()
            self.update()
        return super().event(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.place()


class PillLook:
    """How a design draws the floating pill. The pill keeps its place, size limits and timing."""

    HEIGHT = 48

    def width(self, facts: PillFacts) -> int:
        raise NotImplementedError

    def height(self, facts: PillFacts, width: int) -> int:
        """The pill's height at `width` pixels; more than HEIGHT only where a sentence needs a second line."""
        return self.HEIGHT

    def paint(self, painter: QPainter, rect: QRectF, facts: PillFacts) -> None:
        raise NotImplementedError


class NavLook:
    """How a design draws the bar with the window's places and tools."""

    column = 1120   # the names keep to this width in the middle of a very wide window; 0: they run to the edges
    margin = 22     # what stays free at each end of the bar

    def paint_bar(self, painter: QPainter, nav: QWidget, at: float, span: float) -> None:
        """`at` and `span`: the middle and the width of the place on show, as they move there."""
        raise NotImplementedError

    def paint_note(self, painter: QPainter, note: QWidget, hover: float, chosen: float, focus: bool) -> None:
        raise NotImplementedError


class Design:
    """One look. Every method has an answer that means "as the sand design does it"."""

    id = ""
    label = ""
    blurb = ""                 # one line for the menu and Settings
    appearances = False        # True: it has a light and a dark palette (Settings > Appearance)
    nav: NavLook | None = None
    pill: PillLook | None = None
    FOOT = 0                   # height of the footer it paints under the first-run guide; 0: the window's words

    def paint_foot(self, painter: QPainter, rect: QRectF, facts: Facts) -> None:
        """The last line of the window (privacy, and that closing keeps the tray), where FOOT gives it room."""

    def palette(self, appearance: str = "dark") -> theme.Palette:
        raise NotImplementedError

    def stylesheet(self, palette: theme.Palette) -> str:
        return theme.stylesheet(palette)

    def scene(self, host) -> Scene | None:
        """The painted home for the main window `host`, or None to keep the window's own."""
        return None

    def mark(self, painter: QPainter, rect: QRectF, recording: bool = False) -> None:
        """The app's mark in `rect`, as this design draws it."""
        raise NotImplementedError

    def pixmap(self, size: int = 64, recording: bool = False) -> QPixmap:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.mark(painter, QRectF(0, 0, size, size), recording)
        painter.end()
        return pixmap

    def icon(self, recording: bool = False) -> QIcon:
        icon = QIcon()
        for size in ICON_SIZES:
            icon.addPixmap(self.pixmap(size, recording))
        return icon

    def button_size(self, button, words: float, line: float) -> QSize | None:
        """The size of a button whose words are `words` wide and `line` high, or None for the usual one."""
        return None

    def paint_button(self, painter: QPainter, button, hover: float, press: float, light: float) -> bool:
        """Draw `button` and say True, or say False to have it drawn the usual way."""
        return False

    def paint_keycap(self, painter: QPainter, key, down: float, hover: float) -> bool:
        return False
