"""The sand plate: grains of light that draw the sound.

A pure tone makes a plate vibrate in a standing wave. Sand on it is thrown off the
parts that move and comes to rest on the lines that stay still, which draws a Chladni
figure. This widget is that plate. Louder speech shakes the sand harder, a pause lets
it settle into a figure, the pointer pushes grains aside, and while the text is being
written the figure travels sideways.

Words that lie on the plate keep a clearing: the sand is swept out of it, and a share
of the grains lines up along its edge, so the edge of a panel is drawn by the sand
itself. The sand can be asked to lie in any shape (`SandField.form`); that is how the
edges are drawn, and the mark when the window opens.

`SandField` is the simulation (numpy only, no Qt), so it can be tested by itself.
"""
from __future__ import annotations

import math
import time

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import motion

# (waves along the width, waves along the height, sign): each pair draws a different figure
FIGURES = ((5, 2, 1), (7, 3, -1), (6, 2, -1), (8, 3, 1), (4, 1, 1), (9, 4, -1), (7, 2, 1), (6, 3, 1))
PULL, SHAKE, DRAG = 3.2, 1.25, 6.0
PUSH, REACH = 12.0, 0.2  # how hard and how far the pointer pushes grains (plate heights)
SPRINKLE, SPRINKLE_LOUD = 0.04, 0.2  # share of the grains strewn afresh each second: at rest, and more when loud
MAX_PIXELS = 460_000  # the sand is drawn no larger than this and scaled up, so a big window costs no more per frame
RIM, SWEEP = 0.03, 11.0  # how far from its edge sand swept out of a clearing lands (plate heights), and how hard it is swept
FORM = 4.2  # how fast grains run to the place they were asked to lie in
EDGE_GRAINS, EDGE_SHARE = 1.15, 0.34  # grains for each pixel of a clearing's edge, and the most of all grains that may line up

PLATE_TOP, PLATE_BOTTOM, PLATE_EDGE = "#0B1136", "#050718", "#2A3470"
TINTS = {  # state -> (resting grain, gathered sand, hottest)
    "sand": ("#B97F2A", "#FFC55A", "#FFF6DE"),
    "ice": ("#3F7FB8", "#8FD3FF", "#F2FBFF"),
    "ember": ("#B23A48", "#FF7A85", "#FFE9EC"),
}
DAY_TOP, DAY_BOTTOM = "#F4F6FD", "#E3E8F7"
DAY_TINTS = {  # the same sand by day: ink on a pale plate
    "sand": ("#9AA5D6", "#2C3C96", "#0A0E2A"),
    "ice": ("#8FBCE0", "#1C6CB3", "#0A3560"),
    "ember": ("#E6A3AC", "#C22F45", "#6B0E1D"),
}
STATE_TINT = {"handsfree": "ice", "problem": "ember"}
STATES = ("idle", "loading", "listening", "handsfree", "working", "done", "problem")


class SandField:
    """Grains on a plate `aspect` times as wide as it is high; positions run 0..1 both ways."""

    def __init__(self, grains: int = 5200, aspect: float = 3.0, seed: int = 11):
        self.rng = np.random.default_rng(seed)
        self.position = self.rng.random((grains, 2), dtype=np.float32)
        self.velocity = np.zeros((grains, 2), np.float32)
        self.speed = np.zeros(grains, np.float32)
        self.aspect = aspect
        self.figure = 0
        self.energy = 0.0    # how hard the plate shakes: 0 still, 1 loud
        self.flow = 0.0      # sideways travel of the figure, plate widths per second
        self.gravity = 0.0   # above 0 the sand falls
        self.cursor: tuple[float, float] | None = None
        self.stirred = 0.0   # 1 while the pointer pushes sand about; fades once it has gone
        self._pushed = np.zeros(grains, bool)          # grains the pointer has moved out of its way
        self._home = np.zeros((grains, 2), np.float32)  # and where each of them lay before
        self._phase = 0.0
        # Places kept free of sand: (middle across, middle down, half width, half height, corner radius),
        # all in plate heights. `opening` runs from 0 (not there yet) to 1 (fully open).
        self.clearings: list[tuple[float, float, float, float, float]] = []
        self.opening = 1.0
        self._formed = np.zeros(grains, bool)             # grains that were asked to lie in a shape
        self._place = np.zeros((grains, 2), np.float32)   # and where
        self._order: np.ndarray | None = None             # which grain has which of the places last asked for

    def clear_of(self, across: np.ndarray, down: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """For points given in plate heights: how far each lies outside the nearest clearing
        (negative inside it), and the direction that leads out of it."""
        far = np.full(len(across), 9.0, np.float32)
        out_across, out_down = np.zeros(len(across), np.float32), np.zeros(len(across), np.float32)
        for middle_across, middle_down, half_width, half_height, radius in self.clearings:
            half_width, half_height = half_width * self.opening, half_height * self.opening
            radius = min(radius * self.opening, half_width, half_height)
            if half_width <= 1e-4 or half_height <= 1e-4:
                continue
            from_across, from_down = across - middle_across, down - middle_down
            past_across = np.abs(from_across) - (half_width - radius)
            past_down = np.abs(from_down) - (half_height - radius)
            corner_across, corner_down = np.maximum(past_across, 0), np.maximum(past_down, 0)
            round_corner = np.hypot(corner_across, corner_down)
            distance = round_corner + np.minimum(np.maximum(past_across, past_down), 0) - radius
            at_corner = round_corner > 1e-6
            safe = np.where(at_corner, round_corner, 1.0)
            way_across = np.where(at_corner, corner_across / safe, past_across > past_down)
            way_down = np.where(at_corner, corner_down / safe, past_across <= past_down)
            way_across = way_across * np.where(from_across < 0, -1.0, 1.0)
            way_down = way_down * np.where(from_down < 0, -1.0, 1.0)
            nearer = distance < far
            far[nearer] = distance[nearer]
            out_across[nearer], out_down[nearer] = way_across[nearer], way_down[nearer]
        return far, out_across, out_down

    def keep_clear(self, chosen: np.ndarray | slice = slice(None)) -> None:
        """Move the chosen grains that lie in a clearing straight to its edge (fresh sand never falls on the words)."""
        if not self.clearings or self.opening <= 0.01:
            return
        places = self.position[chosen]
        distance, way_across, way_down = self.clear_of(places[:, 0] * self.aspect, places[:, 1])
        inside = distance < 0
        if inside.any():
            step = (-distance[inside]) + self.rng.random(int(inside.sum()), dtype=np.float32) * (RIM * 0.6)
            places[inside, 0] += way_across[inside] * step / self.aspect
            places[inside, 1] += way_down[inside] * step
            np.clip(places, 0, 1, out=places)
            self.position[chosen] = places

    def form(self, places: np.ndarray | None, seed: int = 3, keep: bool = False) -> None:
        """Ask as many grains as there are `places` (0..1 both ways) to go and lie there; None lets them go.

        `keep` moves the grains that already lie in a shape to the new places, one for one,
        when there are as many as before: a shape that changes size keeps its sand."""
        if places is None or not len(places):
            self._formed[:] = False
            self._order = None
            return
        count = min(len(places), len(self.position))
        if keep and self._order is not None and len(self._order) == count:
            self._place[self._order] = places[:count]
            return
        self._formed[:] = False
        chosen = np.random.default_rng(seed).permutation(len(self.position))[:count]
        # Grains and places are paired from left to right, so the sand streams in and does not cross itself.
        chosen = chosen[np.argsort(self.position[chosen, 0])]
        grain_of = np.empty(count, np.intp)
        grain_of[np.argsort(places[:count, 0])] = chosen
        self._formed[chosen] = True
        self._place[grain_of] = places[:count]
        self._order = grain_of
        self._pushed[chosen] = False

    @property
    def formed(self) -> int:
        """How many grains are lying, or on their way to lie, in a shape."""
        return int(np.count_nonzero(self._formed))

    def height_at(self, u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """How far the plate moves at each point, and the slope of that along width and height."""
        waves_u, waves_v, sign = FIGURES[self.figure % len(FIGURES)]
        a, b = math.pi * waves_u, math.pi * waves_v
        cos_au, sin_au, cos_bv, sin_bv = np.cos(a * u), np.sin(a * u), np.cos(b * v), np.sin(b * v)
        cos_bu, sin_bu, cos_av, sin_av = np.cos(b * u), np.sin(b * u), np.cos(a * v), np.sin(a * v)
        height = cos_au * cos_bv + sign * cos_bu * cos_av
        slope_u = (-a * sin_au * cos_bv - sign * b * sin_bu * cos_av) / self.aspect
        slope_v = -b * cos_au * sin_bv - sign * a * cos_bu * sin_av
        return height, slope_u, slope_v

    def step(self, seconds: float, sprinkle: bool = True) -> None:
        seconds = min(0.05, seconds)
        self._phase += self.flow * seconds
        position, velocity = self.position, self.velocity
        self.stirred = 1.0 if self.cursor is not None else self.stirred * math.exp(-1.5 * seconds)
        if sprinkle and not self.gravity:
            # A few grains are strewn afresh all the time. Without that the sand would stay wherever
            # a travelling figure or a fall left it, and parts of the plate would go bare.
            fresh = self.rng.random(len(position)) < (SPRINKLE + SPRINKLE_LOUD * min(1.0, self.energy)) * seconds
            fresh &= ~self._formed  # sand that lies in a shape stays in it
            count = int(np.count_nonzero(fresh))
            if count:
                position[fresh] = self.rng.random((count, 2), dtype=np.float32)
                velocity[fresh] = 0.0
                self._pushed[fresh] = False
                self.keep_clear(fresh)
        height, slope_u, slope_v = self.height_at(position[:, 0] - self._phase, position[:, 1])
        steepness = np.sqrt(slope_u * slope_u + slope_v * slope_v) + 1e-5
        pull = (-PULL * seconds) * height / steepness  # downhill, towards the still lines
        velocity[:, 0] += pull * slope_u
        velocity[:, 1] += pull * slope_v
        if self.energy > 0:
            # Sand is thrown about where the plate moves most and left alone on the still lines.
            kick = (self.energy * SHAKE * math.sqrt(seconds)) * (np.abs(height) + 0.02)
            velocity += self.rng.standard_normal(velocity.shape, dtype=np.float32) * kick[:, None]
        if self.gravity:
            velocity[:, 1] += self.gravity * seconds
        if self.clearings and self.opening > 0.01:  # sand is swept out of the clearings
            distance, way_across, way_down = self.clear_of(position[:, 0] * self.aspect, position[:, 1])
            inside = distance < 0
            if inside.any():
                sweep = SWEEP * seconds * (1.0 + 6.0 * -distance[inside])
                velocity[inside, 0] += way_across[inside] * sweep
                velocity[inside, 1] += way_down[inside] * sweep
        formed = self._formed
        if formed.any():
            # Grains that were asked to lie in a shape run there, whatever the plate does. They
            # tremble with the sound, and the pointer below can still push them aside.
            to_place = self._place[formed] - position[formed]
            velocity[formed, 0] = to_place[:, 0] * (FORM * self.aspect)
            velocity[formed, 1] = to_place[:, 1] * FORM
            tremble = 0.012 + 0.16 * min(1.0, self.energy)
            velocity[formed] += self.rng.standard_normal((int(formed.sum()), 2), dtype=np.float32) * tremble
        released = arrived = self._pushed
        if self.cursor is not None:
            away_u = (position[:, 0] - self.cursor[0]) * self.aspect
            away_v = position[:, 1] - self.cursor[1]
            distance = away_u * away_u + away_v * away_v
            push = (PUSH * seconds) * np.exp(-distance / (REACH * REACH)) / np.sqrt(distance + 1e-4)
            velocity[:, 0] += push * away_u
            velocity[:, 1] += push * away_v
            reach = (1.7 * REACH) ** 2  # further out the pointer no longer moves a grain
            new = (distance < reach) & ~self._pushed
            self._home[new] = position[new]
            self._pushed |= new
            # A grain stays out of the way for as long as the pointer is over the place it came from.
            home_u = (self._home[:, 0] - self.cursor[0]) * self.aspect
            home_v = self._home[:, 1] - self.cursor[1]
            released = self._pushed & (home_u * home_u + home_v * home_v >= reach)
            arrived = released & (distance >= reach)  # clear of the pointer: it cannot be caught on its way back
        if released.any():
            # The pointer has moved on: the sand it pushed aside runs back to where it lay.
            back = self._home[released] - position[released]
            velocity[released, 0] = back[:, 0] * (DRAG * self.aspect)  # with this drag a grain travels velocity / DRAG
            velocity[released, 1] = back[:, 1] * DRAG
            self._pushed[arrived] = False
        velocity *= math.exp(-DRAG * seconds)
        position[:, 0] += velocity[:, 0] * (seconds / self.aspect)
        position[:, 1] += velocity[:, 1] * seconds
        if self.flow:  # a travelling figure carries its sand round: out at one side, in at the other
            position[:, 0] %= 1.0
        for axis in (0, 1):  # grains bounce off the rim
            low, high = position[:, axis] < 0, position[:, axis] > 1
            position[low, axis] *= -1
            position[high, axis] = 2 - position[high, axis]
            velocity[low | high, axis] *= -0.5
        np.clip(position, 0, 1, out=position)
        self.speed = np.hypot(velocity[:, 0], velocity[:, 1])

    def burst(self, strength: float = 0.5) -> None:
        """Throw every grain a little way: the moment a dictation lands."""
        self.velocity += self.rng.standard_normal(self.velocity.shape, dtype=np.float32) * strength

    def toss(self) -> None:
        """Throw the sand up so that it comes down all over the plate (after it has fallen)."""
        goal = self.rng.random(self.position.shape, dtype=np.float32)
        self.form(None)
        self.velocity[:] = (goal - self.position) * DRAG  # with this drag a grain travels velocity / DRAG
        self.velocity[:, 0] *= self.aspect

    def unrest(self) -> float:
        """Mean distance of the plate's movement under the grains: near 0 once a figure has formed."""
        return float(np.mean(np.abs(self.height_at(self.position[:, 0] - self._phase, self.position[:, 1])[0])))

    def settle(self, steps: int = 90) -> None:
        """Form the figure without showing the way there (used when motion is switched off).

        It starts from evenly strewn sand and a figure that stands still, and the sand does
        not fall: without animation a heap at the bottom would only look like an empty plate."""
        energy, gravity, flow = self.energy, self.gravity, self.flow
        self.gravity = self.flow = 0.0
        self.position[:] = self.rng.random(self.position.shape, dtype=np.float32)
        self.velocity[:] = 0.0
        self.keep_clear()
        self.position[self._formed] = self._place[self._formed]  # sand that lies in a shape is there already
        for index in range(steps):
            self.energy = 0.5 * (1 - index / steps)
            self.step(1 / 30, sprinkle=False)
        self.energy, self.gravity, self.flow = energy, gravity, flow


def _outline(along: np.ndarray, half_width: float, half_height: float, radius: float,
             straight_across: float, straight_down: float) -> tuple[np.ndarray, np.ndarray]:
    """Points on the edge of a rounded rectangle about (0, 0), `along` its edge from the left end of its
    upper side clockwise, and the direction that points out of it at each."""
    quarter = math.tau * radius / 4
    points, outward = np.zeros((len(along), 2)), np.zeros((len(along), 2))
    start = 0.0
    sides = (  # where a straight side begins, the way it runs, the way out; then the middle of the corner after it
        ((-half_width + radius, -half_height), (1, 0), (0, -1), straight_across, (half_width - radius, -half_height + radius), -math.pi / 2),
        ((half_width, -half_height + radius), (0, 1), (1, 0), straight_down, (half_width - radius, half_height - radius), 0.0),
        ((half_width - radius, half_height), (-1, 0), (0, 1), straight_across, (-half_width + radius, half_height - radius), math.pi / 2),
        ((-half_width, half_height - radius), (0, -1), (-1, 0), straight_down, (-half_width + radius, -half_height + radius), math.pi),
    )
    for begin, run, out, length, corner, angle in sides:
        on_side = (along >= start) & (along < start + length)
        far = along[on_side] - start
        points[on_side] = np.column_stack((begin[0] + run[0] * far, begin[1] + run[1] * far))
        outward[on_side] = out
        start += length
        on_corner = (along >= start) & (along < start + quarter + 1e-9)
        if radius > 1e-6:
            turn = angle + (along[on_corner] - start) / radius
            outward[on_corner] = np.column_stack((np.cos(turn), np.sin(turn)))
            points[on_corner] = np.column_stack((corner[0] + radius * np.cos(turn), corner[1] + radius * np.sin(turn)))
        start += quarter
    return points, outward


def _blend(first: str, second: str, share: float) -> tuple[float, float, float]:
    a, b = QColor(first), QColor(second)
    return (motion.mix(a.red(), b.red(), share), motion.mix(a.green(), b.green(), share),
            motion.mix(a.blue(), b.blue(), share))


def colour_table(tint: str, other: str | None = None, share: float = 0.0, day: bool = False) -> np.ndarray:
    """256 premultiplied colours (0xAARRGGBB) from nothing, through resting sand, to the hottest grain.

    One 32-bit number per colour: looking a whole frame up in it is one pass over the pixels."""
    tints = DAY_TINTS if day else TINTS
    rest, gathered, hot = tints[tint]
    if other is not None and share > 0:
        rest, gathered, hot = (QColor.fromRgbF(*(c / 255 for c in _blend(x, y, share))).name()
                               for x, y in zip(tints[tint], tints[other], strict=True))
    table = np.zeros(256, np.uint32)
    for index in range(256):
        t = index / 255
        red, green, blue = _blend(rest, gathered, t * 2) if t < 0.5 else _blend(gathered, hot, t * 2 - 1)
        alpha = min(1.0, t * 2.4)
        table[index] = (int(255 * alpha) << 24) | (int(red * alpha) << 16) | (int(green * alpha) << 8) | int(blue * alpha)
    return table


class Plate(QWidget):
    """The plate on screen. `set_state` and `set_level` are all the application has to call.

    Framed, it is a dark plate with a rim, set into a page. Unframed, it is only the sand:
    whatever lies behind it is the plate, and by `day` the sand is ink on a pale ground."""

    IDLE_FIGURE_SECONDS = 9.0
    RADIUS = 22.0
    MARK_GATHERS, MARK_STAYS = 1.15, 0.75  # seconds the sand takes to draw the mark, and how long it then lies

    def __init__(self, grains: int = 5200, framed: bool = True):
        super().__init__()
        self.setMinimumHeight(110)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.field = SandField(grains)
        self.framed = framed
        self.day = False
        self.ground = QColor(PLATE_TOP)  # what lies behind an unframed plate; its upper edge fades into it
        self._clear: list[tuple[QRectF, float]] = []  # the clearings as the window gave them, in this widget's pixels
        self._opening = motion.Spring(1.0, stiffness=70, damping=15)
        self._marking = False  # the sand is drawing the mark
        self._mark_left = 0.0  # seconds until it is let go
        self.mark_done = None  # called once when the sand lets go of the mark
        self.state = "idle"
        self._level = 0.0        # microphone level, 0..1, as last reported
        self._heard = 0.0        # the same, smoothed
        self._bump = 0.9         # energy that fades by itself: sand pours in when the window opens
        self._since_figure = 0.0
        self._since_state = 0.0
        self._loud = False
        self._tint = "sand"
        self._tint_from: str | None = None
        self._tint_mix = motion.Spring(0.0, stiffness=120, damping=22)
        self._table = colour_table("sand")
        self._table_day = False
        self._trail: np.ndarray | None = None
        self._pixels: np.ndarray | None = None
        self._halo_pixels: np.ndarray | None = None
        self._scratch: np.ndarray | None = None
        self._settled = False
        self._frame_seconds = 1 / 60
        self._waited = 0.0
        self._paint_seconds = 0.0  # what one frame costs to draw, smoothed

    # ---- what the application calls -------------------------------------------------

    def set_state(self, state: str) -> None:
        state = state if state in STATES else "idle"
        if state == self.state:
            return
        previous, self.state = self.state, state
        self._since_state = 0.0
        field = self.field
        field.flow = {"working": 0.16, "loading": 0.05}.get(state, 0.0)
        field.gravity = 1.8 if state == "problem" else 0.0
        if state == "problem":
            self._let_go_of_mark()
            field.form(None)  # everything falls, the edges as well
        if previous == "problem":
            field.toss()  # the fallen sand is thrown back over the plate, whatever comes next
            self._bump = max(self._bump, 0.5)
            self._line_up()
        if state in ("listening", "handsfree"):
            self._next_figure()
        elif state == "done":
            field.burst(0.45)
            self._bump = max(self._bump, 0.5)
        self._set_tint(STATE_TINT.get(state, "sand"))
        self._settled = False
        self._wake()

    def set_level(self, level: float) -> None:
        """Microphone level, 0 (silence) to 1 (as loud as it gets)."""
        self._level = min(1.0, max(0.0, level))
        if self._level > 0.02:
            self._wake()

    def set_day(self, day: bool, ground: str | None = None) -> None:
        """Ink on a pale plate (the light theme) or light on the night plate; `ground` is the colour behind it."""
        if ground is not None:
            self.ground = QColor(ground)
        if day != self.day:
            self.day = day
            self._table = colour_table(self._tint, day=day)
        self.update()

    def set_clearings(self, clearings: list[tuple[QRectF, float]], animated: bool = False) -> None:
        """Keep these rounded rectangles (in this widget's pixels, each with its corner radius) free of sand.

        `animated` opens them from nothing, which pushes the sand that lies there out to their edges."""
        self._clear = [(QRectF(rect), float(radius)) for rect, radius in clearings]
        if animated and motion.clock().enabled:
            self._opening.snap(0.0)
            self._opening.target = 1.0
            self.field.opening = 0.0
        else:
            self._opening.snap(1.0)
            self.field.opening = 1.0
        self._place_clearings()
        if not motion.clock().enabled:
            self.field.keep_clear()  # no animation to sweep the sand out: it is simply not there
            if self._settled:
                self.field.position[self.field._formed] = self.field._place[self.field._formed]
        self._wake()

    def _place_clearings(self) -> None:
        height = max(1, self.height())
        self.field.clearings = [(rect.center().x() / height, rect.center().y() / height, rect.width() / 2 / height,
                                 rect.height() / 2 / height, radius / height) for rect, radius in self._clear]
        self._line_up()

    def _line_up(self) -> None:
        """Have a share of the sand lie along the edges of the clearings (unless it is drawing the mark,
        or has fallen)."""
        if self._marking or self.state == "problem":
            return
        width, height = self.width(), self.height()
        opening = self.field.opening
        if width < 8 or height < 8 or not self._clear or opening <= 0.01:
            self.field.form(None)
            return
        rng = np.random.default_rng(5)  # the same every time: an edge that moves keeps its grains
        parts = []
        for rect, radius in self._clear:
            middle = rect.center()
            # As many grains as the whole edge needs, also while the clearing is still opening.
            whole = 2 * (rect.width() + rect.height()) - (8 - math.tau) * min(radius, rect.width() / 2, rect.height() / 2)
            count = max(8, int(whole * EDGE_GRAINS))
            half_width, half_height = rect.width() / 2 * opening, rect.height() / 2 * opening
            radius = min(radius * opening, half_width, half_height)
            straight_across, straight_down = 2 * (half_width - radius), 2 * (half_height - radius)
            around = 2 * straight_across + 2 * straight_down + math.tau * radius
            along = (np.arange(count) + 0.5) / count * around
            points, outward = _outline(along, half_width, half_height, radius, straight_across, straight_down)
            wide = rng.random(count) < 0.2  # most grains lie close to the edge, some a little way off
            offset = np.abs(rng.standard_normal(count)) * np.where(wide, 8.0, 2.6) - 1.0
            points += outward * offset[:, None]
            points += (middle.x(), middle.y())
            on_plate = (points[:, 0] >= 0) & (points[:, 0] <= width) & (points[:, 1] >= 0) & (points[:, 1] <= height)
            parts.append(points[on_plate])
        places = np.vstack(parts).astype(np.float32)
        most = int(len(self.field.position) * EDGE_SHARE)
        if len(places) > most:
            places = places[np.linspace(0, len(places) - 1, most).astype(np.intp)]
        places[:, 0] /= width
        places[:, 1] /= height
        self.field.form(places, keep=True)

    def show_mark(self, places: np.ndarray, side: float = 0.6) -> bool:
        """Let the sand draw a shape in the middle of the plate, hold it a moment and let go.

        `places` are points in a square (0..1 both ways); the square is `side` plate heights high.
        Without animation nothing happens and False is returned."""
        if not motion.clock().enabled or not len(places):
            return False
        aspect = self.field.aspect
        on_plate = np.empty((len(places), 2), np.float32)
        on_plate[:, 0] = 0.5 + (places[:, 0] - 0.5) * side / aspect
        on_plate[:, 1] = 0.5 + (places[:, 1] - 0.5) * side
        self.field.form(on_plate, seed=9)
        self._marking = True
        self._mark_left = self.MARK_GATHERS + self.MARK_STAYS
        self._wake()
        return True

    # ---- animation ------------------------------------------------------------------

    def _set_tint(self, tint: str) -> None:
        if tint == self._tint:
            return
        self._tint_from, self._tint = self._tint, tint
        self._tint_mix.snap(0.0)
        self._tint_mix.target = 1.0

    def _next_figure(self) -> None:
        self.field.figure = (self.field.figure + 1) % len(FIGURES)
        self._since_figure = 0.0
        self._bump = max(self._bump, 0.55)

    def _wake(self) -> None:
        if self.isVisible():
            motion.clock().add(self._advance)
        self.update()

    def _resting(self) -> bool:
        """Nothing is moving and nobody is watching: no reason to keep drawing frames."""
        window = self.window()
        return (self.state == "idle" and self.field.cursor is None and self._bump < 0.01
                and self.field.stirred < 0.02 and not self._marking and not self._opening.moving
                and not (window is not None and window.isActiveWindow()))

    def _advance(self, seconds: float) -> bool:
        if not math.isfinite(seconds):  # motion is off: the next paint shows the finished figure
            self._tint_from = None
            self._table = colour_table(self._tint, day=self.day)
            self._let_go_of_mark()
            self._opening.snap(1.0)
            self.field.opening = 1.0
            self.update()
            return False
        if not self.isVisible():
            return False
        calm = (self.state == "idle" and self.field.cursor is None and self._bump < 0.05
                and self.field.stirred < 0.05 and not self._marking and not self._opening.moving)
        if calm or self._paint_seconds > 0.008:
            # A calm plate only breathes: half the frames are plenty and cost half as much.
            # The same holds where a frame is dear to draw (a very large or very dense window).
            self._waited += seconds
            if self._waited < 1 / 32:
                return True
            seconds, self._waited = self._waited, 0.0
        field = self.field
        self._since_state += seconds
        self._since_figure += seconds
        self._bump *= math.exp(-2.2 * seconds)
        rise = 18.0 if self._level > self._heard else 5.0
        self._heard += (self._level - self._heard) * min(1.0, rise * seconds)
        if self.state in ("listening", "handsfree"):
            base = 0.10 + 0.95 * self._heard
            if self._heard > 0.5 and not self._loud and self._since_figure > 0.7:
                self._next_figure()  # each new burst of speech draws a new figure
            self._loud = self._heard > 0.5 if not self._loud else self._heard > 0.3
        elif self.state == "working":
            base = 0.22
        elif self.state == "loading":
            base = 0.12
        elif self.state == "problem":
            base = 0.0
        else:
            base = 0.035 + 0.03 * math.sin(motion.clock().seconds * 0.7)  # the plate breathes
            if self.state == "idle" and self._since_figure > self.IDLE_FIGURE_SECONDS:
                self._next_figure()
        if self.state in ("done", "problem") and self._since_state > (1.0 if self.state == "done" else 2.6):
            self.set_state("idle")
        if self._marking:
            self._mark_left -= seconds
            base = 0.0  # the plate holds still while the sand draws
            if self._mark_left <= 0 or self.state not in ("idle", "loading"):
                self._let_go_of_mark()
        if self._opening.moving:
            self._opening.step(seconds)
            field.opening = min(1.0, max(0.0, self._opening.value))
            self._line_up()  # the edge grows with its clearing
        field.energy = base + (0.0 if self._marking else self._bump)
        field.step(seconds, sprinkle=not self._marking)
        if self._tint_from is not None:
            moving = self._tint_mix.step(seconds)
            self._table = colour_table(self._tint_from, self._tint, self._tint_mix.value, day=self.day)
            if not moving:
                self._tint_from = None
                self._table = colour_table(self._tint, day=self.day)
        self._frame_seconds = seconds
        self.update()
        return not self._resting()

    def _let_go_of_mark(self) -> None:
        if self._marking:
            self._marking = False
            self._mark_left = 0.0
            self.field.form(None)
            self._bump = max(self._bump, 0.35)
            self._since_figure = 0.0
            self._line_up()
        done, self.mark_done = self.mark_done, None
        if done is not None:
            done()

    # ---- events ---------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._wake()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            self._wake()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._wake()

    def mouseMoveEvent(self, event) -> None:
        position = event.position()
        self.field.cursor = (position.x() / max(1, self.width()), position.y() / max(1, self.height()))
        self._wake()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self.field.cursor = None
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:
        self.field.aspect = max(0.5, self.width() / max(1, self.height()))
        self._place_clearings()
        self._trail = None
        super().resizeEvent(event)

    # ---- drawing --------------------------------------------------------------------

    def _sand_images(self, width: int, height: int, grain: int) -> tuple[QImage, QImage]:
        """The grains at full sharpness, and a quarter-size copy that becomes their glow."""
        field = self.field
        animated = motion.clock().enabled
        if self._trail is None or self._trail.shape != (height, width):
            self._trail = np.zeros((height, width), np.float32)
            self._scratch = np.zeros((height, width), np.float32)
        trail = self._trail
        keep = math.exp(-13.0 * self._frame_seconds) if animated else 0.0  # moving grains leave short trails
        trail *= keep
        x = np.minimum((field.position[:, 0] * width).astype(np.intp), width - 1)
        y = np.minimum((field.position[:, 1] * height).astype(np.intp), height - 1)
        # The same sand on fewer pixels would burn out to white, and on more it would fade:
        # the light of a grain follows the size of the plate in pixels and the size of a grain.
        exposure = min(1.6, max(0.4, math.sqrt(width * height) / 822.0 * 2.0 / grain))
        exposure *= min(1.0, 5200 / len(field.position)) ** 0.75
        light = (0.55 + np.minimum(field.speed * 2.4, 1.0)) * ((1.0 - keep) * exposure)  # moving grains burn hotter
        middle = (grain - 1) / 2
        for down in range(grain):  # a grain is a small soft square, brightest in its middle
            rows = np.minimum(y + down, height - 1)
            for across in range(grain):
                share = 1.0 - 0.22 * (abs(down - middle) + abs(across - middle))
                np.add.at(trail, (rows, np.minimum(x + across, width - 1)), light * share)
        np.multiply(trail, 190.0, out=self._scratch)
        np.minimum(self._scratch, 255.0, out=self._scratch)
        self._pixels = self._table[self._scratch.astype(np.uint8)]  # kept alive: the images below read this memory
        rows, columns = height // 4, width // 4
        down, across = rows * 4, columns * 4  # four samples of every 4 x 4 block are enough for a glow
        gathered = (trail[0:down:4, 0:across:4] + trail[1:down:4, 2:across:4]
                    + trail[2:down:4, 1:across:4] + trail[3:down:4, 3:across:4])
        self._halo_pixels = self._table[np.minimum(gathered * 105.0, 255.0).astype(np.uint8)]
        style = QImage.Format.Format_ARGB32_Premultiplied
        return (QImage(self._pixels.data, width, height, width * 4, style),
                QImage(self._halo_pixels.data, columns, rows, columns * 4, style))

    def paintEvent(self, _event) -> None:
        if not motion.clock().enabled and not self._settled:
            self.field.settle()  # no animation: draw the finished figure
            self._settled = True
        started = time.perf_counter()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        if self.framed:
            shape.addRoundedRect(rect, self.RADIUS, self.RADIUS)
            ground = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            ground.setColorAt(0.0, QColor(PLATE_TOP))
            ground.setColorAt(1.0, QColor(PLATE_BOTTOM))
            painter.fillPath(shape, ground)
            painter.setClipPath(shape)
        else:  # only depth: the middle of the plate is a little lighter, and its edges are what lies around it
            depth = QRadialGradient(QPointF(0, 0), 1.0)
            lighter = QColor(255, 255, 255, 190) if self.day else QColor(54, 68, 168, 92)
            depth.setColorAt(0.0, lighter)
            lighter.setAlpha(lighter.alpha() // 3)
            depth.setColorAt(0.55, lighter)
            lighter.setAlpha(0)
            depth.setColorAt(1.0, lighter)
            painter.save()
            painter.translate(rect.center())
            painter.scale(rect.width() * 0.62, rect.height() * 0.5)  # an oval that ends where the plate does
            painter.fillRect(QRectF(-1, -1, 2, 2), depth)
            painter.restore()
        ratio = self.devicePixelRatioF()
        across, down = max(8, int(self.width() * ratio)), max(8, int(self.height() * ratio))
        shrink = min(1.0, math.sqrt(MAX_PIXELS / (across * down)))  # below 1 on large or dense screens
        width, height = max(8, int(across * shrink)), max(8, int(down * shrink))
        # A grain is about a pixel and a half at the screen's own scale, and never a single dot.
        image, halo = self._sand_images(width, height, max(2, round(1.5 * ratio * shrink)))
        if self.field.cursor is not None and not self.day:  # a pool of light under the pointer, where the sand gives way
            spot = QPointF(self.field.cursor[0] * self.width(), self.field.cursor[1] * self.height())
            pool = QRadialGradient(spot, self.height() * REACH * 1.6)
            pool.setColorAt(0.0, QColor(255, 220, 150, 46))
            pool.setColorAt(1.0, QColor(255, 220, 150, 0))
            painter.fillRect(rect, pool)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(0.28 if self.day else 0.6)
        painter.drawImage(QRectF(0, 0, halo.width() * 4 * self.width() / width,
                                 halo.height() * 4 * self.height() / height), halo)
        painter.setOpacity(1.0)
        if shrink < 1.0:
            painter.drawImage(QRectF(0, 0, self.width(), self.height()), image)
        else:  # pixel for pixel: nothing is resampled
            image.setDevicePixelRatio(ratio)
            painter.drawImage(QPointF(0, 0), image)
        if not self.framed:  # the sand thins out under the string, where the plate begins
            soft = QLinearGradient(QPointF(0, 0), QPointF(0, 26))
            cover = QColor(self.ground)
            soft.setColorAt(0.0, cover)
            cover.setAlpha(0)
            soft.setColorAt(1.0, cover)
            painter.fillRect(QRectF(0, 0, self.width(), 26), soft)
        if self.framed:
            shade = QLinearGradient(QPointF(0, rect.bottom() - 96), QPointF(0, rect.bottom()))  # words stay readable
            shade.setColorAt(0.0, QColor(5, 7, 24, 0))
            shade.setColorAt(0.75, QColor(5, 7, 24, 215))
            shade.setColorAt(1.0, QColor(5, 7, 24, 235))
            painter.fillRect(QRectF(0, rect.bottom() - 96, rect.width() + 1, 97), shade)
            painter.setClipping(False)
            lit = min(1.0, self.field.energy * 1.3)  # the rim lights up with the sound
            edge = QColor(*(int(c) for c in _blend(PLATE_EDGE, TINTS[self._tint][1], lit * 0.85)))
            painter.setPen(QPen(edge, 1.0 + lit * 0.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)
        painter.end()
        self._paint_seconds += (time.perf_counter() - started - self._paint_seconds) * 0.2
