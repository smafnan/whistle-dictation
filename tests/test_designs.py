"""The four designs: what each must give, and that one window and one pill can wear any of them.

Nothing here opens a device. A paint handler that fails makes `grab()` raise, so grabbing
a widget in every state is a test that it can be drawn.
"""
from __future__ import annotations

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from dataclasses import replace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from whistle import config, designs, theme, ui, widgets  # noqa: E402
from whistle.config import ConfigError, Settings  # noqa: E402
from whistle.designs import base  # noqa: E402

NEW = ("chrome", "departures", "terminal")
LONG = ("Könnten Sie mir bitte bis morgen Nachmittag die unterschriebenen Unterlagen für die Straßenbauverwaltung "
        "schicken, damit wir den Antrag rechtzeitig einreichen können? Falls etwas fehlt, rufen Sie mich einfach an, "
        "dann klären wir das gleich am Telefon und verlieren keine weitere Zeit damit.")
HANDS_FREE = "Hands-free — speak freely. Press the key once to finish, Escape to discard."


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication(["whistle-design-tests"])


def wear(name: str) -> designs.Design:
    """What the controller does when a design is chosen."""
    design = designs.use(name)
    palette = design.palette("dark")
    theme.use(palette)
    return design


@pytest.fixture
def dressed(application):
    """Put a design on, and the sand design's colours back afterwards."""
    yield wear
    theme.use(theme.DARK)
    application.setStyleSheet("")


def _luminance(color: str) -> float:
    value = QColor(color)
    parts = [channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4
             for channel in (value.redF(), value.greenF(), value.blueF())]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first: str, second: str) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def close(window) -> None:
    window.quitting = True
    window.close()
    window.deleteLater()


# ---- the list ----------------------------------------------------------------------------------


def test_four_designs_and_the_sand_design_is_the_default():
    assert designs.ORDER == ("chrome", "departures", "terminal", "sand") and set(designs.ORDER) == config.DESIGNS
    assert designs.DEFAULT == "sand" == Settings().design
    every = designs.every()
    assert [design.id for design in every] == list(designs.ORDER)
    assert len({design.label for design in every}) == 4 and all(design.label and design.blurb for design in every)
    assert designs.get("no-such-design") is designs.get(designs.DEFAULT)
    # Dark and light belong to the sand design; the others have one look each.
    assert [design.id for design in every if design.appearances] == ["sand"]
    assert designs.get("sand").palette("light") is theme.LIGHT and designs.get("sand").palette("dark") is theme.DARK
    for name in NEW:
        design = designs.get(name)
        assert design.palette("light") == design.palette("dark")
        assert design.pill is not None and design.nav is not None


def test_until_one_is_chosen_the_sand_design_is_on():
    assert designs.active().id == "sand"  # tests/conftest.py puts it back before every test
    assert designs.use("departures").id == "departures" == designs.active().id
    assert designs.use("no-such-design").id == designs.DEFAULT


def test_the_design_is_a_setting_with_listed_values(tmp_path):
    from whistle.config import load_settings, save_settings

    for name in designs.ORDER:
        assert replace(Settings(), design=name).validate().design == name
    with pytest.raises(ConfigError, match="designs"):
        replace(Settings(), design="plaid").validate()
    path = tmp_path / "settings.json"
    save_settings(path, replace(Settings(), design="terminal"))
    assert load_settings(path).design == "terminal"


# ---- colours -----------------------------------------------------------------------------------

PALETTES = [("sand-dark", theme.DARK), ("sand-light", theme.LIGHT)] + [(name, None) for name in NEW]


@pytest.mark.parametrize("name, palette", PALETTES, ids=[name for name, _ in PALETTES])
def test_every_text_colour_of_every_design_is_readable(name, palette):
    p = palette or designs.get(name).palette("dark")

    def label(tone: str) -> str:  # the small label of a history row: its tone at 14 % on the surface
        return widgets.blend(p.surface, tone, 0.14).name()

    pairs = [(p.text, p.window), (p.text, p.surface), (p.text, p.raised), (p.text, p.accent_soft),
             (p.muted, p.window), (p.muted, p.surface), (p.muted, p.sunken), (p.muted, p.raised),
             (p.muted, p.accent_soft), (p.faint, p.window), (p.faint, p.surface), (p.faint, p.sunken),
             (p.accent_text, p.accent), (p.accent, p.accent_soft), (p.accent, p.window), (p.accent, p.surface),
             (p.danger, p.window), (p.warning, p.window), (p.success, p.window), (p.success, p.sunken),
             (p.warning, p.sunken), (p.warning, label(p.warning)), (p.accent, label(p.accent))]
    weak = [(a, b, round(contrast(a, b), 2)) for a, b in pairs if contrast(a, b) < 4.5]
    assert weak == []


@pytest.mark.parametrize("name", designs.ORDER)
def test_a_style_sheet_comes_with_every_design(application, name):
    design = designs.get(name)
    sheet = design.stylesheet(design.palette("dark"))
    assert "QPushButton" in sheet and "QLineEdit" in sheet and len(sheet) > 2000
    application.setStyleSheet(sheet)  # Qt takes it without complaint
    application.setStyleSheet("")


# ---- the mark ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", designs.ORDER)
def test_every_design_draws_its_mark_at_every_size(application, name):
    design = designs.get(name)
    for size in base.ICON_SIZES:
        idle, live = design.pixmap(size).toImage(), design.pixmap(size, True).toImage()
        assert (idle.width(), idle.height()) == (size, size) == (live.width(), live.height())
        assert idle.pixelColor(size // 2, size // 2).alpha() > 200  # something stands in the middle
        assert idle != live  # recording shows
    assert not design.icon().isNull() and not design.icon(True).isNull()
    assert design.icon().availableSizes() and design.icon(True).availableSizes()


# ---- the window --------------------------------------------------------------------------------


def home_window(application, size=(980, 720)):
    window = ui.MainWindow()
    window.apply_settings(replace(Settings(), language=None, spoken_languages=["en", "de"]))
    window.set_onboarding(False)
    window.show_status("Ready. Click a text field and press your shortcut.")
    window.cancel_button.setEnabled(False)
    window.retry_button.setEnabled(False)
    window.resize(*size)
    window.show()
    application.processEvents()
    return window


def test_the_sand_design_keeps_its_plate(application, dressed):
    dressed("sand")
    window = home_window(application)
    try:
        assert window.scene is None and not window.plate.isHidden()
        assert window.preview_button.parent() is not window.plate and window.preview_button.isVisibleTo(window)
    finally:
        close(window)


@pytest.mark.parametrize("name", NEW)
def test_a_scene_is_the_home_page_and_a_ribbon_elsewhere(application, dressed, name):
    dressed(name)
    window = home_window(application)
    try:
        scene = window.scene
        buttons = (window.preview_button, window.cancel_button, window.retry_button)
        assert isinstance(scene, designs.Scene) and window.plate.isHidden() and not window.hero.isVisible()
        # At home the scene is everything under the bar, and the three buttons stand in it.
        assert scene.geometry() == QRect(0, window.nav.height(), window.stage.width(),
                                         window.stage.height() - window.nav.height())
        assert window.pages.height() == 0 and scene.full and scene.facts.page == "home"
        assert scene.buttons == buttons and all(button.parent() is scene for button in buttons)
        assert scene.shown_buttons() == [window.preview_button]  # Cancel and Retry only while they can be used
        assert scene.accessibleName() == "Ready. Click a text field and press your shortcut."
        # Above the history it is a ribbon, and the buttons are back beside the status line.
        window.nav_history.click()
        application.processEvents()
        assert scene.height() == scene.RIBBON and not scene.full and scene.facts.page == "history"
        assert scene.buttons == () and all(button.parent() is not scene for button in buttons)
        assert window.pages.geometry().top() == scene.geometry().bottom() + 1
        assert not window.grab().toImage().isNull()
        # So it is above the first-run guide, where the microphone button is needed in the page.
        window.nav_home.click()
        window.set_onboarding(True)
        application.processEvents()
        assert scene.height() == scene.RIBBON and scene.facts.page == "guide"
        assert window.preview_button.parent() is not scene and window.preview_button.isVisibleTo(window)
        assert window.cancel_button.isHidden() and window.retry_button.isHidden()  # moving them showed none of them
        assert not window.grab().toImage().isNull()
        window.set_onboarding(False)
        application.processEvents()
        assert scene.full and scene.buttons == buttons and scene.height() == window.stage.height() - window.nav.height()
    finally:
        close(window)


@pytest.mark.parametrize("name", NEW)
def test_a_scene_says_what_the_window_knows(application, dressed, name):
    dressed(name)
    window = home_window(application)
    try:
        scene = window.scene
        assert (scene.facts.verb, scene.facts.key, scene.facts.mode) == ("Hold", "Right Ctrl", "hold_or_double_tap")
        assert "English + German" in scene.facts.line and scene.facts.local and scene.facts.last == ""
        assert [caption for _number, caption in scene.facts.figures] == [
            "words today", "words so far", "words a minute", "minutes saved"]
        window.apply_settings(replace(Settings(), hotkey="Ctrl+Alt+Shift+Enter", shortcut_mode="toggle",
                                      ai_cleanup="always", ai_model="m", ai_base_url="https://api.example.com/v1"))
        window.show_last("<b>not markup</b> " + LONG)
        window.show_stats({"words_today": 12840, "words_total": 1_284_031, "wpm": 212, "minutes_saved": 98250})
        window.show_status(HANDS_FREE)
        window.keycap.set_pressed(True)
        facts = scene.facts
        assert (facts.verb, facts.key, facts.mode, facts.pressed) == ("Press", "Ctrl+Alt+Shift+Enter", "toggle", True)
        assert facts.status == HANDS_FREE and not facts.local and facts.privacy_title == "AI clean-up is online"
        assert facts.last.startswith("<b>not markup</b> Könnten") and facts.last.endswith("…")
        assert facts.last_words == len(("<b>not markup</b> " + LONG).split())  # counted before it was shortened
        assert [number for number, _caption in facts.figures] == ["12.8k", "1.28M", "212", "98.2k"]
        assert scene.accessibleDescription() == facts.last
        assert not window.grab().toImage().isNull()  # markup, long words and large figures can all be drawn
        window.keycap.set_pressed(False)
        window.show_last("")
        assert scene.facts.last == "" and scene.facts.last_words == 0 and not scene.facts.pressed
        assert not window.grab().toImage().isNull()
    finally:
        close(window)


@pytest.mark.parametrize("size", [(820, 600), (980, 720), (1700, 1000)], ids=["smallest", "usual", "wide"])
@pytest.mark.parametrize("name", NEW)
def test_a_scene_draws_every_state_and_keeps_its_buttons_apart(application, dressed, name, size):
    dressed(name)
    window = home_window(application, size)
    try:
        scene = window.scene
        window.apply_settings(replace(Settings(), hotkey="Ctrl+Alt+Shift+Enter", shortcut_mode="toggle"))
        window.show_last(LONG)
        window.show_stats({"words_today": 12840, "words_total": 1_284_031, "wpm": 212, "minutes_saved": 98250})
        window.show_status(HANDS_FREE)
        for state in base.STATES:
            live = state in base.LIVE
            window.show_activity(state)
            window.show_level(0.7 if live else 0.0)
            window.preview_button.setText("Stop recording" if live else "Test microphone")
            window.preview_button.setProperty("stop", live)
            window.cancel_button.setEnabled(live or state == "working")
            window.retry_button.setEnabled(state == "problem")
            window.refresh()
            application.processEvents()
            assert scene.state == state
            shown = scene.shown_buttons()
            assert window.preview_button in shown and (window.retry_button in shown) == (state == "problem")
            for button in shown:  # each one whole, inside the scene, at the size it asks for
                box = button.geometry()
                assert scene.rect().contains(box), (state, button.text(), box)
                assert box.width() >= button.sizeHint().width() and box.height() >= button.sizeHint().height()
            for first in shown:
                for second in shown:
                    assert first is second or not first.geometry().intersects(second.geometry()), (state, size)
            assert not window.grab().toImage().isNull()
        window.show_activity("not-a-state")
        assert scene.state == "idle"
    finally:
        close(window)


def test_the_window_changes_its_design_while_it_is_open(application, dressed):
    dressed("sand")
    window = home_window(application)
    try:
        window.show_activity("listening")
        row = [window._now.itemAt(index).widget() for index in range(window._now.count())]
        for name in NEW:
            dressed(name)
            window.wear_design()
            application.processEvents()
            assert window.scene is not None and window.scene.state == "listening" and window.plate.isHidden()
            assert window.preview_button.parent() is window.scene
            assert not window.grab().toImage().isNull()
        scenes = window.stage.findChildren(designs.Scene)
        assert [scene for scene in scenes if not scene.isHidden()] == [window.scene]  # the earlier ones are gone
        dressed("sand")
        window.wear_design()
        application.processEvents()
        assert window.scene is None and not window.plate.isHidden() and window.plate.state == "listening"
        # The buttons are back where they stood, in the order they stood in.
        assert [window._now.itemAt(index).widget() for index in range(window._now.count())] == row
        assert window.preview_button.isVisibleTo(window) and window.cancel_button.isHidden()
        assert not window.grab().toImage().isNull()
    finally:
        close(window)


# ---- the pill ----------------------------------------------------------------------------------

PILLS = [("Listening", dict(meter=True, state="listening"), 0.6),
         ("Listening  12s", dict(meter=True, state="listening", language="en"), 1.0),
         ("Hands-free  ·  Right Ctrl to finish", dict(meter=True, state="handsfree"), 0.3),
         ("Writing…", dict(state="working"), 0.0),
         ("Inserted", dict(state="done", language="de"), 0.0),
         ("Copied  ·  Ctrl+V to paste", dict(state="done"), 0.0),
         ("Tap twice for hands-free, or hold the key while you speak", dict(state="info"), 0.0),
         ("The text field could not be written to. Press Alt+Shift+Z where you want it. " * 3, dict(state="problem"),
          0.0)]


@pytest.mark.parametrize("name", designs.ORDER)
def test_the_pill_wears_every_design(application, dressed, name):
    design = dressed(name)
    pill = ui.Indicator()
    try:
        screen = application.primaryScreen()
        for words, options, level in PILLS:
            pill.display(words, screen, **options)
            pill.meter.set_level(level)
            for _ in range(3):
                pill._frame()
            assert 150 <= pill.width() <= 620 and pill.isVisible()
            facts = pill.facts()
            # A design's pill is HEIGHT high, and may be higher where a sentence needs a second line.
            high = design.pill.height(facts, pill.width()) if design.pill is not None else 48
            assert pill.height() == high and (design.pill is None or design.pill.HEIGHT <= high <= 2 * design.pill.HEIGHT)
            assert facts.text == words and facts.state == options["state"]
            assert facts.chip == options.get("language", "").upper()
            assert facts.meter == (options.get("meter", False) or options["state"] in ("working", "done"))
            assert facts.mode == {"working": "dots", "done": "check"}.get(options["state"], "level")
            # A design that paints the pill hides the pill's own parts; the sand design shows them.
            assert pill.label.isHidden() == (design.pill is not None)
            assert not pill.grab().toImage().isNull()
        short, long_ = PILLS[0][0], PILLS[-1][0]
        pill.display(short, screen, meter=True, state="listening")
        narrow = pill.width()
        pill.set_text("Listening  6s  ·  very quiet, check the microphone")
        assert pill.width() > narrow  # it grows with its words
        pill.set_text(long_)
        assert pill.width() == 620  # and stops where a line would cross the screen
        if design.pill is not None:
            assert 0 < design.pill.width(base.PillFacts(text="Hi")) < design.pill.width(base.PillFacts(text=long_))
    finally:
        pill.deleteLater()


def test_the_pill_changes_its_design_while_it_is_on_screen(application, dressed):
    dressed("sand")
    pill = ui.Indicator()
    try:
        pill.display("Listening", application.primaryScreen(), meter=True, state="listening", language="en")
        assert not pill.label.isHidden() and not pill.meter.isHidden() and not pill.chip.isHidden()
        for name in NEW:
            design = dressed(name)
            pill.restyle()
            assert pill.label.isHidden() and pill.meter.isHidden() and pill.chip.isHidden()
            assert pill.height() == design.pill.HEIGHT and 150 <= pill.width() <= 620
            assert not pill.grab().toImage().isNull()
        dressed("sand")
        pill.restyle()
        assert pill.height() == 48 and not pill.label.isHidden() and not pill.meter.isHidden()
        assert not pill.chip.isHidden() and pill.chip.text() == "EN"
    finally:
        pill.deleteLater()


# ---- the small parts ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", designs.ORDER)
def test_buttons_keys_and_the_bar_can_be_drawn_in_every_design(application, dressed, name):
    from PySide6.QtGui import QFontMetricsF

    dressed(name)
    holder = QWidget()
    try:
        for look in ("primary", "ghost", ""):
            for words in ("Save", "Run a quick check…", "Stop recording"):
                button = widgets.GlowButton(words, holder)
                button.setObjectName(look)
                hint = button.sizeHint()
                assert hint.width() >= QFontMetricsF(button.font()).horizontalAdvance(words) * 0.9 and hint.height() >= 30
                button.resize(hint)
                assert not button.grab().toImage().isNull()
                button.setProperty("stop", True)
                assert not button.grab().toImage().isNull()
                button.setEnabled(False)
                assert not button.grab().toImage().isNull()
        toggle = widgets.GlowButton("Keep", holder)
        toggle.setCheckable(True)
        toggle.setChecked(True)
        toggle.resize(toggle.sizeHint())
        assert not toggle.grab().toImage().isNull()
        for scale, words in ((1.0, "Right Ctrl"), (1.9, "Ctrl+Alt+Shift+Enter")):
            key = widgets.KeyCap(words, scale=scale)
            key.setParent(holder)
            key.resize(key.sizeHint())
            assert not key.grab().toImage().isNull()
            key.set_pressed(True)
            assert not key.grab().toImage().isNull()
        nav = widgets.StringNav()
        nav.setParent(holder)
        home, history = nav.add_place("Home"), nav.add_place("History")
        nav.add_gap()
        tool = nav.add_tool("Settings")
        home.setChecked(True)
        nav.resize(700, nav.HEIGHT)
        assert not nav.grab().toImage().isNull()
        history.setChecked(True)
        tool.setEnabled(False)
        assert not nav.grab().toImage().isNull()
    finally:
        holder.deleteLater()


@pytest.mark.parametrize("name", designs.ORDER)
def test_settings_offer_the_designs_and_appearance_only_where_there_is_one(application, dressed, tmp_path, name):
    dressed(name)
    dialog = ui.SettingsDialog(replace(Settings(), design=name), None, tmp_path)
    try:
        box = dialog.design
        assert [box.itemData(index) for index in range(box.count())] == list(designs.ORDER)
        assert [box.itemText(index) for index in range(box.count())] == [d.label for d in designs.every()]
        assert box.currentData() == name == dialog.collect().design
        assert dialog._look_form.isRowVisible(dialog.theme) == (name == "sand")  # dark and light belong to Sand
        other = "sand" if name != "sand" else "chrome"
        box.setCurrentIndex(box.findData(other))
        assert dialog.collect().design == other
        assert dialog._look_form.isRowVisible(dialog.theme) == (other == "sand")
        for index in range(dialog.tabs.count()):
            dialog.tabs.setCurrentIndex(index)
            assert not dialog.grab().toImage().isNull()
    finally:
        dialog.models_panel.timer.stop()
        dialog.reject()


def test_the_sentence_beside_the_heading_does_not_repeat_the_heading_or_the_picture():
    ready = base.Facts(status="Ready. Click a text field and press your shortcut.")
    assert base.aside("idle", ready) == "Click a text field and press your shortcut."
    # While the microphone is on the picture says how it ends; the way out is what is left to say.
    live = base.Facts(status="Listening — let go to finish.")
    assert base.aside("listening", live) == "Escape cancels."
    assert base.aside("listening", replace(live, escape=False)) == ""
    tap = base.Facts(status="Listening — release to stop, or tap the shortcut to keep recording.", mode="hold_or_toggle")
    assert base.aside("listening", tap) == "Tap the key to keep recording. Escape cancels."
    assert base.aside("listening", replace(tap, ends="press")) == "Escape cancels."
    free = base.Facts(status="Hands-free — speak freely. Press the key once to finish, Escape to discard.", ends="press")
    assert base.aside("handsfree", free) == "Escape cancels."
    # Anything else the app says is said in full.
    assert base.aside("problem", base.Facts(status="Could not start recording: no device")) == \
        "Could not start recording: no device"
    assert base.aside("working", base.Facts(status="Transcribing locally…")) == "Transcribing locally…"
    assert base.aside("listening", base.Facts(status="Recording failed")) == "Recording failed"
    # The speech model is named once: not beside a sentence that names it.
    named = base.Facts(line="English + German   ·   Cohere Transcribe 2 · GPU")
    assert base.line(named) == ("English + German", "Cohere Transcribe 2 · GPU")
    # A model that is on its way takes the model's place, also while the sentence names the model.
    fetching = replace(named, fetch="37 % of Cohere Transcribe 2 downloaded")
    assert base.line(fetching) == ("English + German", "37 % of Cohere Transcribe 2 downloaded")
    assert base.line(replace(fetching, status="Loading Cohere Transcribe 2 · GPU…"))[1] == fetching.fetch
    assert base.line(replace(named, status="Loading Cohere Transcribe 2 · GPU…")) == ("English + German", "")
    assert base.line(base.Facts(line="English")) == ("English", "")


@pytest.mark.parametrize("name", designs.ORDER)
def test_under_the_first_run_guide_a_design_draws_its_own_last_line(application, dressed, name):
    design = dressed(name)
    window = ui.MainWindow()
    try:
        window.apply_settings(replace(Settings(), design=name))
        window.resize(980, 720)
        window.show()
        application.processEvents()
        assert not window.foot.isVisible()  # on the home page a scene is the whole page, and sand has its words
        window.set_onboarding(True)
        application.processEvents()
        if design.appearances:  # sand: the window's own words, as before
            assert design.FOOT == 0 and not window.foot.isVisible() and window.foot_words.isVisible()
        else:
            assert design.FOOT >= 36 and window.foot.isVisible() and not window.foot_words.isVisible()
            assert window.foot.geometry() == QRect(0, window.stage.height() - design.FOOT, window.stage.width(), design.FOOT)
            assert window.pages.geometry().bottom() < window.foot.geometry().top()
            online = replace(Settings(), design=name, ai_cleanup="always", ai_base_url="https://api.example.com/v1",
                             ai_model="example-model")
            window.apply_settings(online)  # the warning that text goes to a service is drawn there too
            assert not window.facts().local
            assert not window.grab().toImage().isNull()
        window.nav_history.click()
        application.processEvents()
        assert not window.foot.isVisible()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_buttons_name_the_pictogram_of_their_action(application, dressed, tmp_path):
    from whistle.designs import marks

    dressed("terminal")
    window = ui.MainWindow()
    dialog = ui.SettingsDialog(Settings(), None, tmp_path)
    try:
        signs = {window.preview_button: "mic", window.welcome_done: "check", dialog.save_button: "check"}
        for button, sign in signs.items():
            assert button.property("sign") == sign and callable(getattr(marks, sign))
        assert window.cancel_button.property("sign") is None
    finally:
        dialog.models_panel.timer.stop()
        dialog.reject()
        window.quitting = True
        window.close()
        window.deleteLater()


@pytest.mark.parametrize("name", designs.ORDER)
def test_the_names_of_the_bar_keep_to_the_column_of_the_design(application, dressed, name):
    design = dressed(name)
    bar = widgets.StringNav()
    try:
        first = bar.add_place("Home")
        bar.add_gap()
        last = bar.add_tool("Design")
        bar.resize(1700, bar.height())
        bar.show()
        application.processEvents()
        bar.restyle()
        look = design.nav
        column, margin = (bar.WIDTH, 22) if look is None else (look.column, look.margin)
        side = max(margin, (1700 - column) // 2) if column else margin
        assert first.geometry().left() == side and last.geometry().right() == 1700 - side - 1
    finally:
        bar.close()
        bar.deleteLater()


# ---- Chrome: the metal is cast beside the window -----------------------------------------------


def spin(application, condition, seconds: float = 15.0) -> None:
    import time

    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        application.processEvents()
        time.sleep(0.005)
    assert condition()


@pytest.mark.parametrize("name", designs.ORDER)
def test_the_level_row_of_a_dialog_wears_the_design(application, dressed, name):
    design = dressed(name)
    meter = ui._dialog_meter()
    try:
        ground = theme.DARK if design.appearances else theme.active()  # sand keeps its night row in both themes
        assert meter.rest == QColor(ground.border_strong) and meter.color == QColor(ground.accent)
        assert contrast(ground.accent, theme.active().window) >= 3.0 or design.appearances
        meter.set_level(0.5, clipping=True)
        meter.grab()
    finally:
        meter.deleteLater()


def test_on_a_real_screen_chrome_casts_its_words_in_the_background(application, dressed, monkeypatch):
    """Under the offscreen platform metal is cast at once. A real screen takes the other way:
    the word is cast on a worker thread and stands up when it is ready."""
    from whistle.designs import chrome

    dressed("chrome")
    monkeypatch.setattr(chrome, "_direct", lambda: False)
    window = home_window(application)
    try:
        scene = window.scene

        def standing(word: str):
            def check() -> bool:
                window.grab()  # a paint asks for the word and takes it up once it is cast
                return scene._word == word and word in scene._metals
            return check

        window.grab()
        assert scene._word is None  # nothing is cast on the window's own thread: the floor is empty at first
        spin(application, standing("speak."))
        assert scene._metals["speak."].image is not None  # and it has been lit
        window.show_activity("listening")
        window.show_level(0.6)
        spin(application, standing("listening"))
        window.show_activity("working")
        spin(application, standing("writing"))
        window.resize(900, 640)  # while the window changes size nothing new is cast; afterwards it is
        application.processEvents()
        assert scene._resizing
        spin(application, lambda: not scene._resizing)
        spin(application, standing("writing"))
        window.hide()
        application.processEvents()
        assert scene._jobs == {} and not scene._poll.isActive()  # nothing is left running for a hidden window
        assert set(scene._metals) <= {"writing"}
    finally:
        close(window)
