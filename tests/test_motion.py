"""The animation clock and springs, the plate of sand and the self-painted controls.

The suite runs on Qt's offscreen platform, where motion is switched off: every spring
jumps to its target. Tests that need moving frames put a hand-driven clock in place.
"""
from __future__ import annotations

import math
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QEnterEvent, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from whistle_dictation import brand, motion, plate, theme, ui, widgets  # noqa: E402
from whistle_dictation.config import Settings  # noqa: E402

FRAME = 1 / 60


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication(["whistle-motion-tests"])


@pytest.fixture
def moving(monkeypatch):
    """A clock with animation on that only moves when the test advances it."""
    clock = motion.Clock()
    clock.enabled, clock.manual = True, True
    monkeypatch.setattr(motion, "_clock", clock)
    return clock


def run(clock: motion.Clock, seconds: float) -> None:
    for _ in range(round(seconds / FRAME)):
        clock.advance(FRAME)


def pointer_enters(widget: QWidget, x: float = 5, y: float = 5) -> None:
    spot = QPointF(x, y)
    QApplication.sendEvent(widget, QEnterEvent(spot, spot, QPointF(widget.mapToGlobal(QPoint(int(x), int(y))))))


def pointer_moves(widget: QWidget, x: int, y: int) -> None:
    spot = QPoint(x, y)
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, QPointF(spot), QPointF(widget.mapToGlobal(spot)),
                                               Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                               Qt.KeyboardModifier.NoModifier))


def pointer_leaves(widget: QWidget) -> None:
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


# ---- motion ---------------------------------------------------------------------------


def test_spring_reaches_its_target_and_stops():
    spring = motion.Spring(0.0)
    spring.target = 1.0
    seen, frames = [], 0
    while spring.step(FRAME):
        seen.append(spring.value)
        frames += 1
        assert frames < 240, "the spring never came to rest"
    assert spring.value == 1.0 and spring.velocity == 0.0
    assert max(seen) < 1.2  # it lands softly instead of swinging far past


def test_spring_finishes_at_once_when_motion_is_off_and_survives_a_stalled_frame():
    spring = motion.Spring(0.0, stiffness=330, damping=26)
    spring.target = 5.0
    assert spring.step(motion.SNAP) is False and spring.value == 5.0
    spring.target = 0.0
    for _ in range(40):
        spring.step(0.05)  # a long frame is cut into small steps, so a stiff spring stays stable
        assert math.isfinite(spring.value) and -1.0 < spring.value <= 5.0
    assert spring.value == 0.0


def test_motion_is_off_for_tests_on_request_and_when_windows_says_so(monkeypatch):
    assert motion.wanted() is False  # the offscreen platform these tests run on
    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
    monkeypatch.setattr(motion, "system_animations", lambda: True)
    assert motion.wanted() is True
    monkeypatch.setenv("WHISTLE_MOTION", "off")
    assert motion.wanted() is False
    monkeypatch.delenv("WHISTLE_MOTION")
    monkeypatch.setattr(motion, "system_animations", lambda: False)
    assert motion.wanted() is False
    assert isinstance(motion.system_animations(), bool)


def test_clock_without_motion_finishes_every_step_at_once(application):
    clock = motion.Clock()
    assert clock.enabled is False
    seen = []
    clock.add(lambda seconds: seen.append(seconds) or True)
    assert seen == [motion.SNAP] and not clock.busy


def test_clock_runs_steps_until_they_finish_and_drops_dead_widgets(application):
    clock = motion.Clock()
    clock.enabled, clock.manual = True, True
    left = [3]

    def counting(seconds: float) -> bool:
        left[0] -= 1
        return left[0] > 0

    def deleted(_seconds: float) -> bool:
        raise RuntimeError("Internal C++ object already deleted")

    clock.add(counting)
    clock.add(counting)  # the same step is never run twice a frame
    clock.add(deleted)
    assert clock.busy
    run(clock, 4 * FRAME)
    assert left == [0] and not clock.busy
    assert clock.seconds == pytest.approx(4 * FRAME)


def test_widget_springs_jump_without_animation_and_glide_with_it(application, moving):
    widget = QWidget()
    try:
        springs = motion.Motion(widget, hover=motion.Spring(0.0))
        widget.show()
        springs.to("hover", 1.0)
        assert springs["hover"] == 0.0 and springs.target("hover") == 1.0 and moving.busy
        run(moving, 0.1)
        assert 0.0 < springs["hover"] < 1.0
        run(moving, 1.5)
        assert springs["hover"] == 1.0 and not moving.busy
        widget.hide()
        springs.to("hover", 0.0)
        moving.advance(FRAME)  # nobody can see it: it finishes in one frame and frees the clock
        assert springs["hover"] == 0.0 and not moving.busy
    finally:
        widget.deleteLater()


def test_widget_springs_are_complete_when_the_call_returns_without_animation(application):
    widget = QWidget()
    try:
        springs = motion.Motion(widget, hover=motion.Spring(0.0))
        springs.to("hover", 1.0)
        assert springs["hover"] == 1.0 and not motion.clock().busy
    finally:
        widget.deleteLater()


def test_easing_helpers():
    assert motion.ease_out(-1) == 0.0 and motion.ease_out(2) == 1.0
    assert motion.ease_out(0.5) > 0.5  # most of the way is covered early
    assert motion.mix(10, 20, 0.25) == 12.5


# ---- the sand -------------------------------------------------------------------------


def spread(field: plate.SandField) -> np.ndarray:
    """Share of the sand in each of 6 x 3 parts of the plate; 1.0 is an even share."""
    counts, _, _ = np.histogram2d(field.position[:, 0], field.position[:, 1], bins=(6, 3), range=((0, 1), (0, 1)))
    return counts / counts.sum() * counts.size


def simulate(field: plate.SandField, seconds: float, energy: float = 0.05, fading: float = 0.0) -> None:
    for _ in range(round(seconds / FRAME)):
        fading *= math.exp(-2.2 * FRAME)
        field.energy = energy + fading
        field.step(FRAME)


def test_sand_gathers_on_the_lines_that_stand_still():
    field = plate.SandField(grains=1500)
    strewn = field.unrest()
    field.settle()
    assert strewn > 0.3 and field.unrest() < 0.03
    assert field.position.min() >= 0.0 and field.position.max() <= 1.0
    for figure in range(len(plate.FIGURES)):  # every figure can be drawn
        field.figure = figure
        field.settle()
        assert field.unrest() < 0.03 and spread(field).min() > 0.2


def test_louder_speech_shakes_the_sand_harder():
    quiet, loud = plate.SandField(grains=1500), plate.SandField(grains=1500)
    for field, energy in ((quiet, 0.1), (loud, 1.0)):
        field.settle()
        simulate(field, 1.0, energy)
    assert loud.unrest() > 3 * quiet.unrest()
    assert float(loud.speed.mean()) > 3 * float(quiet.speed.mean())


def test_sand_stays_spread_over_the_plate_while_the_figure_travels():
    field = plate.SandField(grains=1500)
    field.settle()
    for _ in range(6):  # six slow dictations: the text takes five seconds each time
        field.flow = 0.16
        simulate(field, 5.0, 0.22)
        field.flow = 0.0
        field.figure += 1
        simulate(field, 2.0, fading=0.55)
        assert 0.38 < float((field.position[:, 0] < 0.5).mean()) < 0.62
    assert spread(field).min() > 0.2


def test_fallen_sand_is_thrown_back_over_the_plate():
    field = plate.SandField(grains=1500)
    field.settle()
    field.gravity = 1.8
    simulate(field, 2.6, 0.0)
    assert float(field.position[:, 1].mean()) > 0.65  # it fell
    field.gravity = 0.0
    field.toss()
    simulate(field, 3.0, fading=0.5)
    assert 0.42 < float(field.position[:, 1].mean()) < 0.58
    assert spread(field).min() > 0.2 and field.unrest() < 0.05


def test_pointer_pushes_grains_away_and_they_run_back_when_it_has_gone():
    field = plate.SandField(grains=3000)
    field.settle()

    def near(across: float) -> int:
        along = (field.position[:, 0] - across) * field.aspect
        return int((along * along + (field.position[:, 1] - 0.5) ** 2 < 0.15 ** 2).sum())

    before = near(0.5)
    assert before > 30
    field.cursor = (0.5, 0.5)
    simulate(field, 3.0)
    assert near(0.5) < before / 8  # a resting pointer keeps its place clear
    field.cursor = None
    simulate(field, 1.0)
    assert near(0.5) > 0.7 * before and not field._pushed.any()


def test_sand_closes_in_behind_a_moving_pointer():
    field = plate.SandField(grains=3000)
    field.settle()
    before = spread(field)
    for index in range(180):  # three seconds from left to right
        field.cursor = (0.2 + 0.6 * index / 180, 0.5)
        field.energy = 0.05
        field.step(FRAME)
    passed = (field.position[:, 0] - 0.3) * field.aspect
    assert int((passed * passed + (field.position[:, 1] - 0.5) ** 2 < 0.15 ** 2).sum()) > 20  # refilled already
    field.cursor = None
    simulate(field, 1.0)
    assert float(np.abs(spread(field) - before).max()) < 0.3  # the figure is whole again, not ploughed aside


def test_settling_without_animation_ignores_falling_and_travelling():
    field = plate.SandField(grains=1500)
    field.gravity, field.flow = 1.8, 0.16
    field.settle()
    assert field.gravity == 1.8 and field.flow == 0.16  # put back for the animated case
    assert 0.42 < float(field.position[:, 1].mean()) < 0.58 and field.unrest() < 0.03


def test_colour_table_runs_from_nothing_to_the_hottest_grain():
    table = plate.colour_table("sand")
    assert table.shape == (256,) and table.dtype == np.uint32
    assert table[0] == 0 and table[255] >> 24 == 255
    alpha = table >> 24
    for shift in (16, 8, 0):  # premultiplied: no channel is brighter than its alpha
        assert np.all((table >> shift) & 0xFF <= alpha)
    assert np.all(np.diff(alpha.astype(int)) >= 0)
    assert np.array_equal(plate.colour_table("sand", "ice", 1.0), plate.colour_table("ice"))
    halfway = plate.colour_table("sand", "ice", 0.5)
    assert not np.array_equal(halfway, table) and not np.array_equal(halfway, plate.colour_table("ice"))


def test_text_on_the_plate_is_readable():
    def luminance(colour: str) -> float:
        value = QColor(colour)
        parts = [channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4
                 for channel in (value.redF(), value.greenF(), value.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    def contrast(first: str, second: str) -> float:
        lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
        return (lighter + 0.05) / (darker + 0.05)

    for ground in (plate.PLATE_TOP, plate.PLATE_BOTTOM, theme.PILL):
        assert contrast(theme.DARK.text, ground) >= 4.5 and contrast(theme.DARK.muted, ground) >= 4.5


# ---- the plate widget -----------------------------------------------------------------


def test_plate_shows_each_state_at_once_without_animation(application):
    board = plate.Plate(grains=600)
    try:
        board.resize(600, 200)
        board.show()
        assert board.state == "idle" and board.field.aspect == pytest.approx(3.0)
        figure = board.field.figure
        board.set_state("listening")
        assert board.state == "listening" and board.field.figure != figure
        board.set_state("handsfree")
        assert np.array_equal(board._table, plate.colour_table("ice"))  # no blend left half-way
        board.set_state("working")
        assert board.field.flow > 0 and np.array_equal(board._table, plate.colour_table("sand"))
        board.set_state("problem")
        assert board.field.gravity > 0 and board.field.flow == 0
        assert np.array_equal(board._table, plate.colour_table("ember"))
        image = board.grab().toImage()
        assert not image.isNull() and board.field.unrest() < 0.05  # a finished figure, not a heap
        board.set_state("no such state")
        assert board.state == "idle" and board.field.gravity == 0
        board.set_level(7)
        assert board._level == 1.0
        board.set_level(-1)
        assert board._level == 0.0
        assert not motion.clock().busy
    finally:
        board.deleteLater()


def test_plate_paints_sand_in_the_colour_of_its_state(application):
    board = plate.Plate(grains=2500)
    try:
        board.resize(600, 200)
        board.show()

        def sand_colour(image):
            """Mean red and blue of the lit pixels, and how many there are."""
            lit = [colour for colour in (image.pixelColor(x, y) for x in range(0, 600, 2) for y in range(4, 150, 2))
                   if colour.lightness() > 90]
            return (sum(colour.red() for colour in lit) / len(lit), sum(colour.blue() for colour in lit) / len(lit),
                    len(lit))

        red, blue, lit = sand_colour(board.grab().toImage())
        assert lit > 100 and red > blue + 40  # gold sand on the dark plate
        board.set_state("handsfree")
        red, blue, lit = sand_colour(board.grab().toImage())
        assert lit > 100 and blue > red + 40  # ice
    finally:
        board.deleteLater()


def test_plate_moves_with_the_voice_and_returns_to_rest_by_itself(application, moving):
    board = plate.Plate(grains=600)
    try:
        board.resize(600, 200)
        board.show()
        run(moving, 3.0)
        settled = board.field.unrest()
        board.set_state("listening")
        board.set_level(0.9)
        run(moving, 1.0)
        assert board.field.unrest() > 2 * settled and board.field.energy > 0.5
        board.set_level(0.0)
        board.set_state("done")
        run(moving, 0.5)
        assert board.state == "done"
        run(moving, 0.8)
        assert board.state == "idle"  # the tick does not stay for ever
        board.set_state("problem")
        run(moving, 1.0)
        assert board.state == "problem" and float(board.field.position[:, 1].mean()) > 0.55
        run(moving, 2.0)
        assert board.state == "idle"
        run(moving, 3.0)
        assert 0.4 < float(board.field.position[:, 1].mean()) < 0.6  # the sand is back
        board.set_state("problem")
        run(moving, 1.5)
        board.set_state("listening")  # a new dictation straight after a failure
        run(moving, 1.0)
        assert 0.4 < float(board.field.position[:, 1].mean()) < 0.6
        assert not board.grab().toImage().isNull()
    finally:
        board.deleteLater()


def test_hidden_plate_costs_no_frames(application, moving):
    board = plate.Plate(grains=600)
    try:
        board.set_state("listening")
        board.set_level(0.8)
        assert not moving.busy  # never shown: nothing to animate
        board.resize(600, 200)
        board.show()
        assert moving.busy
        board.hide()
        moving.advance(FRAME)
        assert not moving.busy
    finally:
        board.deleteLater()


# ---- controls -------------------------------------------------------------------------


def test_numbers_show_their_final_value_at_once(application):
    number = widgets.StatNumber("words today", lambda value: f"{value:.0f}")
    try:
        number.set_number(412)
        assert number.text() == "412" and number.caption == "words today"
        number.set_number(413)
        assert number.text() == "413"
        number.resize(number.sizeHint())
        assert not number.grab().toImage().isNull()
    finally:
        number.deleteLater()


def test_numbers_count_up_when_animation_is_on(application, moving):
    number = widgets.StatNumber("words today", lambda value: f"{value:.0f}")
    try:
        number.show()
        number.set_number(400)
        assert number.text() == "400"  # what a screen reader and the tests read is never half-way
        assert number._motion["count"] == 0.0 and moving.busy
        run(moving, 3.0)
        assert number._motion["count"] == 1.0 and not moving.busy
    finally:
        number.deleteLater()


def test_key_cap_goes_down_with_the_key(application):
    cap = widgets.KeyCap("Right Ctrl")
    try:
        assert cap.pressed is False
        cap.set_pressed(True)
        assert cap.pressed is True and cap._motion["down"] == 1.0
        cap.set_pressed(False)
        assert cap.pressed is False and cap._motion["down"] == 0.0
        cap.resize(cap.sizeHint())
        assert not cap.grab().toImage().isNull()
    finally:
        cap.deleteLater()


@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT], ids=["dark", "light"])
def test_buttons_are_easy_to_hit_and_paint_in_both_themes(application, palette):
    before = theme.active()
    theme.use(palette)
    buttons = []
    try:
        for name in ("primary", "ghost", ""):
            button = widgets.GlowButton("Test microphone")
            button.setObjectName(name)
            buttons.append(button)
            assert button.sizeHint().height() >= 38 or name == "ghost"
            assert button.sizeHint().width() > button.fontMetrics().horizontalAdvance("Test microphone")
            button.resize(button.sizeHint())
            assert not button.grab().toImage().isNull()
            button.setEnabled(False)
            assert not button.grab().toImage().isNull()
        on_plate = widgets.GlowButton("Cancel")
        buttons.append(on_plate)
        on_plate.fixed_palette = theme.DARK  # the plate is dark in both themes
        assert on_plate._palette() is theme.DARK
        assert buttons[0]._palette() is palette
    finally:
        theme.use(before)
        for button in buttons:
            button.deleteLater()


def test_one_line_label_keeps_its_words_and_shortens_only_what_is_drawn(application):
    words = "English + German   ·   Whisper large-v3-turbo · Intel GPU"
    line = widgets.OneLine(theme.DARK.muted, words)
    try:
        line.resize(90, 20)
        assert not line.grab().toImage().isNull()
        assert line.text() == words and line.toolTip() == words  # the whole line is one hover away
        line.resize(line.sizeHint().width() + 20, 20)
        line.grab()
        assert line.toolTip() == ""
        assert line.minimumSizeHint().width() == 0  # it never forces the window wider
    finally:
        line.deleteLater()


def test_drop_downs_and_number_fields_paint_and_still_work(application):
    choice, number = widgets.Choice(), widgets.Number()
    try:
        for label in ("Dark", "Light", "Match Windows"):
            choice.addItem(label, label.lower())
        choice.setCurrentIndex(choice.findData("light"))
        choice.resize(240, 40)
        assert choice.currentData() == "light" and not choice.grab().toImage().isNull()
        choice.setEnabled(False)
        assert not choice.grab().toImage().isNull()
        number.setRange(5, 600)
        number.setValue(300)
        number.stepUp()  # arrow keys and the wheel still change it; only the tiny buttons are gone
        assert number.value() == 301
        assert number.buttonSymbols() == widgets.QSpinBox.ButtonSymbols.NoButtons
        number.resize(240, 40)
        assert not number.grab().toImage().isNull()
    finally:
        choice.deleteLater()
        number.deleteLater()


def string_with_names() -> tuple:
    string = widgets.StringNav()
    home, history = string.add_place("Home"), string.add_place("History")
    string.add_gap()
    tool = string.add_tool("Settings")
    string.resize(700, string.HEIGHT)
    return string, home, history, tool


def test_string_loop_stands_under_the_chosen_place(application):
    string, home, history, tool = string_with_names()
    try:
        assert string.chosen() is None
        home.setChecked(True)
        string.show()
        assert string.chosen() is home and not tool.isCheckable()
        assert string._motion["at"] == pytest.approx(home.geometry().center().x())
        assert string._motion["span"] == pytest.approx(home.geometry().width())
        history.click()  # without animation the loop is there at once, and nothing keeps running
        assert string.chosen() is history and not home.isChecked()
        assert string._motion["at"] == pytest.approx(history.geometry().center().x())
        assert not motion.clock().busy
        lit = QColor(theme.active().accent)
        image = string.grab().toImage()
        line = string.height() - string.LINE

        def gold(left: int, right: int) -> int:
            return sum(1 for x in range(left, right) for y in range(line - 9, line + 10)
                       if abs(image.pixelColor(x, y).red() - lit.red()) < 40
                       and abs(image.pixelColor(x, y).blue() - lit.blue()) < 60)

        there, elsewhere = history.geometry(), home.geometry()
        assert gold(there.left(), there.right()) > 40 > gold(elsewhere.left() + 6, elsewhere.right() - 6)
        string.resize(1900, string.HEIGHT)  # in a wide window the names keep together and the loop goes with them
        assert string._motion["at"] == pytest.approx(history.geometry().center().x())
    finally:
        string.deleteLater()


def test_string_loop_travels_to_the_new_place_and_a_tool_plucks_it(application, moving):
    string, home, history, tool = string_with_names()
    try:
        home.setChecked(True)
        string.show()
        run(moving, 1.0)
        start, goal = home.geometry().center().x(), history.geometry().center().x()
        history.click()
        run(moving, 0.08)
        assert start < string._motion["at"] < goal and string._motion["stir"] > 0  # on its way, and disturbed
        run(moving, 3.0)
        assert string._motion["at"] == pytest.approx(goal) and string._motion["stir"] == 0.0
        QTest.mousePress(tool, Qt.MouseButton.LeftButton)
        assert string._plucked[tool].value == 1.0
        run(moving, 0.3)
        assert not string.grab().toImage().isNull()
        QTest.mouseRelease(tool, Qt.MouseButton.LeftButton)
        run(moving, 6.0)
        assert abs(string._plucked[tool].value) < 0.01  # one pluck, and it dies away
        string.hide()
        run(moving, 0.5)
        assert not moving.busy  # a string nobody sees costs no frames
    finally:
        string.deleteLater()


@pytest.mark.parametrize("make", [lambda: widgets.GlowButton("Test microphone"), lambda: widgets.StringNote("History"),
                                  lambda: widgets.KeyCap("Right Ctrl"),
                                  lambda: widgets.KeyCap("Right Ctrl", scale=1.9),
                                  lambda: widgets.StatNumber("words today", lambda value: f"{value:.0f}"),
                                  lambda: widgets.StatNumber("words today", lambda value: f"{value:.0f}",
                                                             inline=True)],
                         ids=["button", "name on the string", "key cap", "large key cap", "number",
                              "number in a line"])
def test_controls_answer_the_pointer_and_let_go_again(application, moving, make):
    control = make()
    try:
        control.resize(control.sizeHint())
        control.show()
        run(moving, 2.0)  # whatever showing it started has finished
        assert control._motion["hover"] == 0.0
        pointer_enters(control)
        assert control._motion.target("hover") == 1.0 and moving.busy
        run(moving, 0.05)
        assert 0.0 < control._motion["hover"] < 1.0  # on its way: a glide, not a jump
        assert not control.grab().toImage().isNull()
        run(moving, 1.5)
        assert control._motion["hover"] == 1.0
        pointer_leaves(control)
        run(moving, 1.5)
        assert control._motion["hover"] == 0.0 and not moving.busy
    finally:
        control.deleteLater()


def test_button_light_follows_the_pointer_and_the_button_gives_when_pressed(application, moving):
    button = widgets.GlowButton("Test microphone")
    clicks = []
    button.clicked.connect(lambda: clicks.append(1))
    try:
        button.resize(button.sizeHint())
        button.show()
        pointer_enters(button)
        pointer_moves(button, 30, 10)
        assert button._motion.target("light") == pytest.approx(30, abs=1)
        QTest.mousePress(button, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
        assert button._motion.target("press") == 1.0
        run(moving, 0.3)
        assert button._motion["press"] > 0.5
        QTest.mouseRelease(button, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
        assert button._motion.target("press") == 0.0 and clicks == [1]
        run(moving, 1.5)
        assert button._motion["press"] == 0.0 and button._motion["light"] == pytest.approx(30, abs=1)
    finally:
        button.deleteLater()


def test_pointer_over_the_plate_moves_the_sand(application, moving):
    board = plate.Plate(grains=3000)
    try:
        board.resize(600, 200)
        board.show()
        run(moving, 3.0)

        def near_the_pointer() -> int:
            across = (board.field.position[:, 0] - 0.5) * board.field.aspect
            return int((across * across + (board.field.position[:, 1] - 0.5) ** 2 < 0.15 ** 2).sum())

        before = near_the_pointer()
        pointer_enters(board, 300, 100)
        pointer_moves(board, 300, 100)
        assert board.field.cursor == pytest.approx((0.5, 0.5), abs=0.01) and moving.busy
        run(moving, 1.5)
        assert before > 20 and near_the_pointer() < before / 4
        assert not board.grab().toImage().isNull()  # with the pool of light under the pointer
        pointer_leaves(board)
        assert board.field.cursor is None
    finally:
        board.deleteLater()


def test_pill_does_not_animate_by_itself_when_animation_is_off(application):
    pill = ui.Indicator()
    try:
        pill.display("Writing…", application.primaryScreen(), state="working")
        assert pill.isVisible() and not pill._timer.isActive() and pill.windowOpacity() == 1.0
        pill.display("Listening", application.primaryScreen(), meter=True)
        pill.meter.set_level(0.2)
        assert pill.meter._level > 0.5  # the ribbon still shows the level
        assert not pill.grab().toImage().isNull()
    finally:
        pill.deleteLater()


def test_pill_animates_when_animation_is_on(application, moving):
    pill = ui.Indicator()
    try:
        pill.display("Listening", application.primaryScreen(), meter=True)
        assert pill._timer.isActive() and pill._pop.value == 0.0  # it fades and slides in
        pill.hide()
        assert not pill._timer.isActive()  # no frames while nothing is on screen
    finally:
        pill.deleteLater()


# ---- the window and the pill ----------------------------------------------------------


def test_overlay_reports_what_it_shows(application):
    pill = ui.Indicator()
    seen: list[str] = []
    pill.activity.connect(seen.append)
    screen = application.primaryScreen()
    try:
        pill.display("Listening", screen, meter=True)
        pill.display("Listening  2s", screen, meter=True)  # the same state is reported once
        pill.display("Hands-free", screen, meter=True, state="handsfree")
        pill.display("Writing…", screen, state="working")
        pill.display("Inserted", screen, state="done", hide_after_ms=20)
        assert seen == ["listening", "handsfree", "working", "done"]
        for _ in range(100):  # 20 ms on a quiet computer; a busy one needs longer
            QTest.qWait(30)
            if seen[-1] == "idle":
                break
        assert seen[-1] == "idle" and not pill.isVisible()
        pill.display("Hold the key to talk", screen)  # a hint is not an activity
        assert seen[-1] == "idle"
        pill.display("Not inserted", screen, state="problem")
        pill.hide()
        assert seen[-2:] == ["problem", "idle"]
    finally:
        pill.deleteLater()


def test_hidden_overlay_still_reports_and_still_ends_its_messages(application):
    pill = ui.Indicator()
    pill.position = "off"
    seen: list[str] = []
    pill.activity.connect(seen.append)
    try:
        pill.display("Listening", application.primaryScreen(), meter=True)
        pill.display("Inserted", application.primaryScreen(), state="done", hide_after_ms=20)
        assert seen == ["listening", "done"] and not pill.isVisible() and pill.temporary
        QTest.qWait(120)
        assert seen == ["listening", "done", "idle"] and not pill.temporary and not pill.isVisible()
        pill.display("Not inserted", application.primaryScreen(), state="problem", hide_after_ms=4500)
        pill.hide()  # cancelled: the message ends now, not four seconds later
        assert seen[-2:] == ["problem", "idle"] and not pill.temporary
    finally:
        pill.deleteLater()


def test_window_plate_follows_activity_and_level(application):
    window = ui.MainWindow()
    try:
        window.show_activity("handsfree")
        window.show_level(0.7)
        assert window.plate.state == "handsfree" and window.plate._level == pytest.approx(0.7)
        window.show_activity("idle")
        assert window.plate.state == "idle"
        assert isinstance(window.shortcut, widgets.OneLine)
        for button in (window.cancel_button, window.retry_button, window.preview_button):
            assert button.fixed_palette is None  # they stand under the plate, on the page, and follow the theme
        assert window.keycap.parentWidget() is window.hero and window.hero.parentWidget() is window.plate
    finally:
        window.deleteLater()


# ---- clearings, shapes the sand is asked to draw, and the mark -------------------------


def test_sand_keeps_out_of_a_clearing():
    field = plate.SandField(grains=3000)
    field.clearings = [(1.5, 0.5, 0.5, 0.22, 0.22)]  # a stadium in the middle of the plate

    def outside() -> np.ndarray:
        """How far each grain lies outside the clearing; negative inside it."""
        return field.clear_of(field.position[:, 0] * field.aspect, field.position[:, 1])[0]

    assert float((outside() < 0).mean()) > 0.05  # strewn sand lies everywhere
    field.settle()
    assert float(outside().min()) > -0.01  # nothing lies inside (a grain may rest a hair over the edge)
    simulate(field, 2.0, 0.6)  # loud speech throws sand about, and none of it stays in the clearing
    simulate(field, 1.5, fading=0.5)
    assert float((outside() < -0.01).mean()) < 0.01
    assert spread(field).min() > 0.15  # and the rest of the plate keeps its sand
    middle = (np.array([1.5], np.float32), np.array([0.5], np.float32))
    assert float(field.clear_of(*middle)[0][0]) == pytest.approx(-0.22, abs=1e-4)
    field.opening = 0.0  # a clearing that has not opened yet holds nothing back
    assert float(field.clear_of(*middle)[0][0]) > 0


def test_sand_lies_where_it_is_asked_to_and_is_let_go_again():
    field = plate.SandField(grains=2000)
    field.settle()
    ring = np.linspace(0, 2 * np.pi, 600, endpoint=False)
    places = np.stack([0.5 + 0.1 * np.cos(ring), 0.5 + 0.3 * np.sin(ring)], axis=1)
    field.form(places)
    assert field.formed == 600
    simulate(field, 2.5, 0.0)
    chosen = field._formed
    away = np.hypot((field.position[chosen, 0] - 0.5) * field.aspect, field.position[chosen, 1] - 0.5) - 0.3
    assert float(np.abs(away).mean()) < 0.03  # the asked grains lie on the ring
    free = field.position[~chosen]
    assert 0.35 < float((free[:, 0] < 0.5).mean()) < 0.65  # the others still lie on the figure, all over the plate
    field.form(places + [0.2, 0.0], keep=True)  # the same grains, asked to lie elsewhere
    assert field.formed == 600 and np.array_equal(field._formed, chosen)
    field.form(None)
    assert field.formed == 0
    field.form(places)
    field.toss()  # throwing the sand back over the plate lets go of every shape
    assert field.formed == 0


def test_window_plate_has_no_frame_and_lines_the_sand_up_along_its_clearings(application):
    stage = QWidget()  # the plate paints no ground of its own: it lies on the window
    stage.setStyleSheet(f"background: {theme.DARK.window};")
    board = plate.Plate(grains=3000, framed=False)
    try:
        board.setParent(stage)
        stage.resize(900, 400)
        board.setGeometry(0, 0, 900, 400)
        board.set_day(False, theme.DARK.window)
        stage.show()
        board.set_clearings([(QRectF(-90, 391, 1080, 90), 0.0), (QRectF(250, 110, 400, 180), 90.0)])
        field = board.field
        assert len(field.clearings) == 2 and field.opening == 1.0
        assert 0 < field.formed <= plate.EDGE_SHARE * len(field.position) + 1
        image = stage.grab().toImage()
        edge = field.position[field._formed]
        away = field.clear_of(edge[:, 0] * field.aspect, edge[:, 1])[0]
        assert float(np.abs(away).mean()) < 0.03  # they lie along the edges, not inside and not far off
        rest = field.position[~field._formed]
        assert float(field.clear_of(rest[:, 0] * field.aspect, rest[:, 1])[0].min()) > -0.01
        ground, corner = QColor(theme.DARK.window), image.pixelColor(1, 1)
        # No dark rounded plate with a rim: the window's own colour reaches the corners.
        assert abs(corner.red() - ground.red()) + abs(corner.green() - ground.green()) < 12
        assert all(image.pixelColor(x, 200).red() < 90 for x in range(300, 600, 10))  # the clearing is empty
        sandy = sum(image.pixelColor(x, y).red() > 150 for x in range(0, 900, 3) for y in range(40, 380, 3))
        assert sandy > 300  # and around it lies gold sand
        board.set_state("problem")  # fallen sand is let go of
        assert field.formed == 0
        board.set_state("idle")
        assert field.formed > 0
        board.set_clearings([])
        assert field.formed == 0 and field.clearings == []
    finally:
        stage.deleteLater()


def test_day_plate_draws_dark_sand_on_a_pale_ground(application):
    stage = QWidget()  # the light window the plate lies on
    stage.setStyleSheet(f"background: {theme.LIGHT.window};")
    board = plate.Plate(grains=3000, framed=False)
    try:
        board.setParent(stage)
        stage.resize(600, 240)
        board.setGeometry(0, 0, 600, 240)
        board.set_day(True, theme.LIGHT.window)
        stage.show()
        assert board.day and np.array_equal(board._table, plate.colour_table("sand", day=True))
        image = stage.grab().toImage()
        tones = [image.pixelColor(x, y).lightness() for x in range(0, 600, 3) for y in range(30, 230, 3)]
        assert sum(tone > 200 for tone in tones) > len(tones) * 0.5  # a pale plate
        assert sum(tone < 140 for tone in tones) > 40                 # with dark grains on it
        board.set_day(False)
        assert not board.day and np.array_equal(board._table, plate.colour_table("sand"))
    finally:
        stage.deleteLater()


def test_sand_draws_the_mark_once_and_then_makes_room(application, moving):
    board = plate.Plate(grains=3000, framed=False)
    told = []
    try:
        board.resize(900, 400)
        board.show()
        board.mark_done = lambda: told.append(1)
        places = brand.sand_points(1600)[0] / 64.0
        assert board.show_mark(places, side=0.8) is True
        assert board.field.formed == 1600
        run(moving, board.MARK_GATHERS)
        formed = board.field.position[board.field._formed]
        across = formed[:, 0] * board.field.aspect
        assert across.max() - across.min() < 0.9 and abs(float(across.mean()) - board.field.aspect / 2) < 0.12
        assert told == []  # it is still lying there
        run(moving, board.MARK_STAYS + 0.3)
        assert told == [1] and board.field.formed == 0  # let go, once
        run(moving, 1.0)
        assert told == [1]
    finally:
        board.deleteLater()


def test_the_mark_is_not_drawn_without_animation(application):
    board = plate.Plate(grains=1200, framed=False)
    try:
        board.resize(600, 300)
        board.show()
        assert board.show_mark(brand.sand_points(500)[0] / 64.0) is False and board.field.formed == 0
    finally:
        board.deleteLater()


def test_window_opens_with_the_mark_and_then_shows_the_key(application, moving):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.show()
        assert window.plate.field.formed > 1000 and window.hero.isHidden()  # the sand is drawing the mark
        run(moving, window.plate.MARK_GATHERS + window.plate.MARK_STAYS + 0.5)
        assert not window.hero.isHidden() and len(window.plate.field.clearings) == 2
        run(moving, 4.0)
        assert window.hero.graphicsEffect() is None  # fully there: nothing dims the key any more
        assert window.plate.field.opening == pytest.approx(1.0, abs=0.02)
        window.hide()
        window.show()  # only the first time
        assert not window.hero.isHidden()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_dictating_while_the_mark_is_drawn_brings_the_key_at_once(application, moving):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.show()
        assert window.hero.isHidden()
        window.show_activity("problem")  # the sand falls: it lets go of the mark at once
        assert window.plate.field.formed == 0 and not window.hero.isHidden()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.show()
        run(moving, 0.3)
        assert window.hero.isHidden()
        window.show_activity("listening")  # the key was pressed: the next frame shows the key on the plate
        run(moving, 0.05)
        assert not window.hero.isHidden() and not window.plate._marking
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_the_mark_is_drawn_while_the_speech_model_loads(application, moving):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.show_activity("loading")  # what the app shows when it starts
        window.show()
        assert window.plate._marking and window.hero.isHidden()
        run(moving, 0.8)
        window.show_activity("idle")  # the model is ready: the sand goes on drawing
        run(moving, 0.2)
        assert window.plate._marking and window.hero.isHidden()
        run(moving, window.plate.MARK_GATHERS + window.plate.MARK_STAYS)
        assert not window.plate._marking and not window.hero.isHidden()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_the_mark_is_kept_for_the_end_of_the_first_run_guide(application, moving):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.set_onboarding(True)
        window.show()
        run(moving, 1.0)
        assert not window.plate._marking and window.hero.isHidden()  # a ribbon of sand above the guide
        assert window.plate.height() == window.GUIDE_RIBBON
        window.set_onboarding(False)  # Done
        assert window.plate.height() > 3 * window.GUIDE_RIBBON  # at its full height at once, for the mark
        assert window.plate._marking and window.hero.isHidden()
        run(moving, window.plate.MARK_GATHERS + window.plate.MARK_STAYS + 0.5)
        assert not window.hero.isHidden()
        window.set_onboarding(True)
        window.set_onboarding(False)  # only once
        assert not window.plate._marking and not window.hero.isHidden()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


# ---- the mark --------------------------------------------------------------------------


def test_mark_is_a_wave_that_ends_in_a_full_stop():
    wave = brand.wave_points()
    left, right, top, bottom = brand.WAVE
    assert wave.shape == (129, 2) and wave[0, 0] == pytest.approx(left) and wave[-1, 0] == pytest.approx(right)
    assert wave[:, 1].min() == pytest.approx(top, abs=0.05) and wave[:, 1].max() == pytest.approx(bottom, abs=0.05)
    heights = wave[:, 1]
    turns = int(np.sum(np.diff(np.sign(np.diff(heights))) != 0))
    assert turns == 3 and heights[0] < heights[32] and heights[64] < heights[32]  # down, up, down, up: a W
    other = brand.wave_points(-1.0)  # the other end of the swing is an M
    assert np.allclose(other[:, 1], top + bottom - heights, atol=1e-6)
    assert brand.stop_centre(brand.STROKE)[0] > right  # the stop comes after the letter, on its baseline
    places, distance = brand.sand_points(1400)
    assert places.shape == (1400, 2) and distance.shape == (1400,)
    assert np.percentile(places, 1) > 6 and np.percentile(places, 99) < 58  # on the plate of the icon
    assert float(np.median(distance)) < 1.5  # most grains lie on the stroke, a few a little way off
    stop = places[-100:]
    assert float(np.hypot(stop[:, 0] - brand.STOP_X, stop[:, 1] - stop[:, 1].mean()).max()) < 6


def test_icon_has_a_cut_for_every_size(application):
    def gold(image) -> float:
        lit = 0
        for x in range(image.width()):
            for y in range(image.height()):
                colour = image.pixelColor(x, y)
                lit += colour.red() > 150 and colour.red() > colour.blue() + 50
        return lit / (image.width() * image.height())

    shares = {}
    for size in (16, 32, 64, 256):
        pixmap = brand.icon_pixmap(size)
        image = pixmap.toImage()
        assert (image.width(), image.height()) == (size, size)
        assert image.pixelColor(0, 0).alpha() == 0  # rounded corners
        assert image.pixelColor(size // 2, size // 8).blue() > image.pixelColor(size // 2, size // 8).red()
        shares[size] = gold(image)
    assert all(share > 0.05 for share in shares.values())  # the mark is there, and bold enough, at every size
    assert shares[16] > shares[256]  # the small cut is the heaviest
    red = brand.icon_pixmap(32, theme.DARK.danger).toImage()  # the tray's recording colour
    assert sum(red.pixelColor(x, y).red() > 200 and red.pixelColor(x, y).green() < 160
               for x in range(32) for y in range(32)) > 30
    icon = brand.app_icon()
    assert {size.width() for size in icon.availableSizes()} >= {16, 24, 32, 48, 256}
    assert ui.icon_pixmap(48).toImage() == brand.icon_pixmap(48).toImage()


def test_voice_check_sentences_follow_the_languages():
    english = ui.voice_prompts(Settings(language=None, spoken_languages=["en"]))
    german = ui.voice_prompts(Settings(language=None, spoken_languages=["de"]))
    both = ui.voice_prompts(Settings(language=None, spoken_languages=["en", "de"]))
    assert english == ui.VOICE_PROMPTS and german == ui.VOICE_PROMPTS_DE
    assert len(both) == 6
    assert both[0::2] == ui.VOICE_PROMPTS[:3] and both[1::2] == ui.VOICE_PROMPTS_DE[:3]
    assert ui.voice_prompts(Settings(language="de", spoken_languages=["en"])) == ui.VOICE_PROMPTS_DE
    assert ui.voice_prompts(Settings(language=None, spoken_languages=["fr"])) == ui.VOICE_PROMPTS
    assert len(ui.VOICE_PROMPTS_DE) == len(ui.VOICE_PROMPTS) == 5
