"""Design tokens and the small widgets built on them; nothing here opens a device."""
from __future__ import annotations

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from whistle import theme, ui  # noqa: E402
from whistle.config import Settings  # noqa: E402


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication(["whistle-theme-tests"])


def _luminance(color: str) -> float:
    value = QColor(color)
    parts = [channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4
             for channel in (value.redF(), value.greenF(), value.blueF())]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first: str, second: str) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT], ids=["dark", "light"])
def test_every_text_colour_is_readable_on_its_backgrounds(palette):
    pairs = [(palette.text, palette.window), (palette.text, palette.surface), (palette.text, palette.raised),
             (palette.text, palette.accent_soft), (palette.muted, palette.window), (palette.muted, palette.surface),
             (palette.muted, palette.sunken), (palette.faint, palette.window), (palette.faint, palette.surface),
             (palette.faint, palette.sunken), (palette.accent_text, palette.accent),
             (palette.accent, palette.accent_soft), (palette.accent, palette.window),
             (palette.danger, palette.window), (palette.warning, palette.window),
             (palette.success, palette.window), (palette.success, palette.sunken),
             (palette.warning, palette.sunken)]
    weak = [(a, b, round(contrast(a, b), 2)) for a, b in pairs if contrast(a, b) < 4.5]
    assert weak == []


@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT], ids=["dark", "light"])
def test_history_rows_and_the_offer_are_readable(palette):
    from whistle.widgets import blend

    def label(tone: str) -> str:  # the small label of a history row: its tone at 14 % on the surface
        return blend(palette.surface, tone, 0.14).name()

    pairs = [(palette.muted, palette.raised), (palette.muted, palette.accent_soft),
             (palette.accent, palette.surface), (palette.text, palette.accent_soft),
             (palette.warning, label(palette.warning)), (palette.accent, label(palette.accent))]
    weak = [(a, b, round(contrast(a, b), 2)) for a, b in pairs if contrast(a, b) < 4.5]
    assert weak == []


def test_a_tick_is_a_checkbox_that_draws_itself(application):
    from whistle.widgets import Tick

    box = Tick("German")
    try:
        assert not box.isChecked() and box.sizeHint().width() > 60
        box.click()
        assert box.isChecked() and box._motion.target("on") == 1.0
        box.setChecked(False)
        assert box._motion.target("on") == 0.0
        box.resize(box.sizeHint())
        assert not box.grab().isNull()  # paints checked, unchecked and disabled without a style sheet's image
        box.setEnabled(False)
        assert not box.grab().isNull()
        # The words tick the box as well as the box does.
        assert box.hitButton(box.rect().center()) and box.hitButton(box.rect().bottomRight())
    finally:
        box.deleteLater()


def test_history_rows_show_time_words_model_and_what_went_differently(application):
    import time

    from whistle.history import HistoryEntry
    from whistle.widgets import HistoryRows

    window = ui.MainWindow()
    try:
        window.apply_settings(Settings(hotkey="F9"))
        assert "Hold F9 and speak" in window.history_list.empty_text
        window.apply_settings(Settings(hotkey="F9", shortcut_mode="toggle"))
        assert "Press F9 and speak" in window.history_list.empty_text
        now = time.time()
        window.show_history([
            HistoryEntry("Send the  report\ntoday.", "", "parakeet", 0.6, 3.4, created=now),
            HistoryEntry("", "", "turbo", 0.0, 0.0, note="not inserted", created=now - 3 * 86400),
        ])
        first = window.history_list.item(0).data(HistoryRows.DETAILS)
        assert first["text"] == "Send the report today." and first["spoken"] and not first["alert"]
        assert first["when"] == time.strftime("%H:%M", time.localtime(now))
        assert first["meta"] == "Parakeet TDT 0.6B v3   3 s spoken, written in 0.6 s"
        second = window.history_list.item(1).data(HistoryRows.DETAILS)
        assert second["text"] == "No speech was heard" and not second["spoken"]
        assert second["note"] == "not inserted" and second["alert"]
        assert second["meta"] == "Whisper large-v3-turbo" and ":" not in second["when"]  # an earlier day: its date
        window.resize(900, 640)
        window.nav_history.click()
        assert not window.grab().isNull()  # the rows and, later, the empty list paint
        window.show_history([])
        assert window.history_list.count() == 0 and not window.history_list.grab().isNull()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_the_offer_takes_the_place_of_the_quick_check_button(application):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.set_onboarding(True)
        assert window.offer.isHidden() and not window.welcome_check.isHidden()
        window.show_offer("cohere")
        assert not window.offer.isHidden() and window.welcome_check.isHidden()
        assert window.offer_text.text() == "Cohere Transcribe 2 is the most accurate model this PC can run."
        assert "German errors" in window.offer.toolTip() and window.offer_button.text() == "Download 2.4 GB…"
        window.show_offer("cohere_nano")
        assert "fastest" in window.offer_text.text() and window.offer_button.text() == "Download 0.5 GB…"
        window.show_offer(None)
        assert window.offer.isHidden() and not window.welcome_check.isHidden()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_a_download_is_shown_in_the_guide_and_beside_the_model(application):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.set_onboarding(True)
        window.show_offer("cohere")
        assert window.privacy.text() == "Nothing leaves this computer." and window.facts().fetch == ""
        window.show_fetch("cohere", 37)
        assert not window.offer.isHidden() and window.welcome_check.isHidden()
        assert window.offer_text.text() == ("Downloading Cohere Transcribe 2: 37 % of 2.4 GB. "
                                            "Dictation works meanwhile.")
        assert window.offer_button.text() == "Stop"
        assert window.shortcut.text() == "English   ·   37 % of Cohere Transcribe 2 downloaded"
        facts = window.facts()  # what the other three designs draw
        assert facts.fetch == "37 % of Cohere Transcribe 2 downloaded" and "downloaded" not in facts.line
        # The files come from the internet: the sentence says exactly what stays here.
        assert window.privacy.text() == "Voice and text stay on this computer."
        window.show_fetch("cohere", 38)
        assert "38 %" in window.offer_text.text() and "38 %" in window.shortcut.text()
        window.show_offer(None)  # the guide no longer offers it: the download is still said
        assert not window.offer.isHidden() and window.offer_button.text() == "Stop"
        window.show_fetch(None)
        assert window.offer.isHidden() and not window.welcome_check.isHidden()
        assert window.shortcut.text() == window.facts().line and window.facts().fetch == ""
        assert window.privacy.text() == "Nothing leaves this computer."
        # With an online AI service the sentence is about that service, with or without a download.
        window.apply_settings(Settings(ai_cleanup="always", ai_base_url="https://api.example.com/v1"))
        online = window.privacy.text()
        window.show_fetch("cohere", 5)
        assert window.privacy.text() == online and "AI service" in online
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_overlay_text_is_readable_on_the_pill():
    for colour in (theme.DARK.text, theme.DARK.accent, theme.DARK.warning, theme.DARK.success, theme.DARK.danger,
                   theme.ICE):
        assert contrast(colour, theme.PILL) >= 4.5
        assert contrast(colour, "#101742") >= 4.5  # the lighter top of the pill
    assert contrast(theme.DARK.window, theme.DARK.text) >= 4.5  # the language badge


def test_theme_follows_the_setting_and_windows(monkeypatch):
    assert theme.palette_for("light") is theme.LIGHT and theme.palette_for("dark") is theme.DARK
    monkeypatch.setattr(theme, "system_theme", lambda: "light")
    assert theme.palette_for("system") is theme.LIGHT
    monkeypatch.setattr(theme, "system_theme", lambda: "dark")
    assert theme.palette_for("system") is theme.DARK
    assert theme.system_theme() in ("light", "dark")
    assert Settings().theme == "dark" and theme.palette_for(Settings().theme) is theme.DARK  # the look it is known by


def test_style_sheets_use_only_palette_colours():
    for palette in (theme.DARK, theme.LIGHT):
        sheet = theme.stylesheet(palette)
        import re
        colours = set(re.findall(r"#[0-9A-Fa-f]{6}", sheet))
        assert colours <= {getattr(palette, name) for name in palette.__dataclass_fields__ if name != "name"}


def test_compact_numbers_fit_a_tile():
    assert [ui.compact_number(value) for value in (0, 412, 9999, 12840, 20000, 999_499, 1_284_031)] == [
        "0", "412", "9,999", "12.8k", "20k", "999.5k", "1.28M"]


def test_key_names_and_advice():
    assert ui.pretty_key("RightCtrl") == "Right Ctrl" and ui.pretty_key("Ctrl+Alt+D") == "Ctrl+Alt+D"
    assert ui.pretty_key("F9") == "F9" and ui.pretty_key("CapsLock") == "Caps Lock"
    assert ui.key_advice("RightAlt")[0] == "warning" and "AltGr" in ui.key_advice("altgr")[1]
    assert ui.key_advice("RightCtrl") == ("muted", ui.key_advice("rctrl")[1])
    assert "capitals" in ui.key_advice("CapsLock")[1]
    assert ui.key_advice("Ctrl+Alt+D")[0] == "muted" and "combination" in ui.key_advice("Ctrl+Alt+D")[1]
    assert ui.key_advice("A")[0] == "danger" and ui.key_advice("")[0] == "danger"
    assert "reserved" in ui.key_advice("F9")[1]


def test_overlay_refits_when_its_words_change_and_reports_temporary_messages(application):
    pill = ui.Indicator()
    try:
        screen = application.primaryScreen()
        pill.display("Listening", screen, meter=True, state="listening")
        narrow = pill.width()
        pill.set_text("Listening  6s  ·  very quiet, check the microphone")
        assert pill.width() > narrow and pill.label.text().endswith("microphone")
        pill.set_language("de")
        assert pill.chip.text() == "DE" and pill.chip.isVisibleTo(pill)
        called = []
        pill.display("Inserted", screen, state="done", hide_after_ms=60_000, after=lambda: called.append(1))
        assert pill.temporary and pill.meter.mode == "check"
        pill._expire()
        assert called == [1] and pill.isVisible()  # the callback decides what happens next
        pill.display("Inserted", screen, state="done", hide_after_ms=60_000)
        pill._expire()
        assert not pill.isVisible() and not pill.temporary
        pill.display("Inserted", screen, state="done", hide_after_ms=60_000, after=lambda: called.append(2))
        pill.hide()  # hidden early: the pending callback must not fire later
        pill._expire()
        assert called == [1]
        pill.display("Something", screen, state="not-a-state")
        assert pill.state == "info"
    finally:
        pill.deleteLater()


def test_overlay_positions(application):
    pill = ui.Indicator()
    try:
        screen = application.primaryScreen()
        area = screen.availableGeometry()
        pill.position = "top"
        pill.display("Listening", screen, meter=True)
        assert pill.y() < area.center().y()
        pill.position = "bottom"
        pill.display("Listening", screen, meter=True)
        assert pill.y() > area.center().y()
        from PySide6.QtCore import QPoint
        pill.position = "caret"
        anchor = QPoint(area.left() + 200, area.top() + 120)
        pill.display("Listening", screen, meter=True, anchor=anchor)
        assert pill.x() >= anchor.x() and anchor.y() < pill.y() < anchor.y() + 60
        low = QPoint(area.left() + 200, area.bottom() - 10)
        pill.display("Listening", screen, meter=True, anchor=low)
        assert pill.y() + pill.height() < low.y()  # no room below: it moves above the line
        pill.display("Listening", screen, meter=True)  # caret unknown: bottom of the screen
        assert pill.y() > area.center().y()
        pill.position = "off"
        pill.display("Listening", screen, meter=True)
        assert not pill.isVisible()
    finally:
        pill.deleteLater()


def test_main_window_explains_the_key_and_where_text_goes(application):
    from dataclasses import replace

    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        assert (window.hint_before.text(), window.keycap.text()) == ("Hold", "Right Ctrl")
        assert "Double-tap" in window.subtitle.text() and "English" in window.shortcut.text()
        assert window.privacy_title.objectName() == "success" and "Nothing leaves" in window.privacy.text()
        window.apply_settings(replace(Settings(), hotkey="Ctrl+Alt+D", shortcut_mode="toggle", language=None,
                                      spoken_languages=["en", "de"], ai_cleanup="always", ai_model="m",
                                      ai_base_url="https://api.example.com/v1"))
        assert (window.hint_before.text(), window.keycap.text()) == ("Press", "Ctrl+Alt+D")
        assert "English + German" in window.shortcut.text()
        assert window.privacy_title.objectName() == "warning" and "never audio" in window.privacy.text()
        for label in (window.privacy_title, window.privacy):
            assert "\\" not in label.text() and "\n" not in label.text()
        window.show_last("<b>not markup</b>   " + "word " * 200)
        shown = window.last_text.text()
        assert shown.startswith("<b>not markup</b> word") and shown.endswith("…")
        assert len(shown) <= window.LAST_LIMIT + 1
        window.show_stats({"words_today": 12840, "words_total": 1_284_031, "wpm": 148.4, "minutes_saved": 20931})
        assert [window.stat_values[key].text() for key in ("today", "total", "wpm", "saved")] == [
            "12.8k", "1.28M", "148", "20.9k"]
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_hidden_guide_does_not_make_the_home_page_taller(application):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        page = window.home_page
        window.set_onboarding(True)
        assert window.onboarding and not window.welcome.isHidden() and window.usual.isHidden()
        with_guide = page.layout().totalHeightForWidth(700)
        window.set_onboarding(False)
        assert not window.onboarding and window.welcome.isHidden() and not window.usual.isHidden()
        everyday = page.layout().totalHeightForWidth(700)
        assert everyday < with_guide  # the hidden guide takes no room
        # The practice box asks for its minimum, so the guide fits the default window.
        assert window.practice.sizeHint().height() == window.practice.minimumHeight() == 84
    finally:
        window.quitting = True
        window.close()


def test_home_page_stays_readable_in_a_very_wide_window(application):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.set_onboarding(False)
        window.resize(2400, 1300)
        window.show()
        application.processEvents()
        assert window.home_page.width() == window.PAGE_WIDTH  # the words do not stretch across the screen
        area = window.pages.widget(0)
        left = window.home_page.mapTo(area, window.home_page.rect().topLeft()).x()
        right = area.viewport().width() - left - window.home_page.width()
        assert abs(left - right) <= 2  # and sit in the middle
        # The plate is the window: all its width, and all the height the words below leave free.
        stage, plate, pages = window.stage, window.plate.geometry(), window.pages.geometry()
        assert (plate.left(), plate.width()) == (0, stage.width()) and plate.top() == window.nav.height()
        assert pages.top() == plate.top() + plate.height() and pages.bottom() == stage.height() - 1
        assert plate.height() > pages.height()
        hero = window.hero.geometry()  # the key stands in the middle of the plate
        assert not window.hero.isHidden() and abs(hero.center().x() - plate.width() / 2) <= 2
        assert abs(hero.center().y() - plate.height() / 2) <= 6
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_window_fits_its_smallest_size_and_the_plate_follows_the_page(application):
    window = ui.MainWindow()
    try:
        window.apply_settings(Settings())
        window.set_onboarding(False)
        window.resize(window.minimumSize())
        window.show()
        application.processEvents()
        home = window.plate.height()
        hero = window.hero.geometry()
        assert hero.top() >= 20 and hero.bottom() <= home - 20  # the key and its words are whole, with sand around
        asked = window.home_page.layout().totalHeightForWidth(min(window.stage.width(), window.PAGE_WIDTH))
        assert window.pages.height() >= asked  # and the words below get all the height they ask for
        # The sand keeps out of two places: the line it rests on above the words below, and the key's clearing.
        assert len(window.plate.field.clearings) == 2
        window.nav_history.click()
        application.processEvents()
        assert window.pages.currentIndex() == 1 and window.plate.height() == window.RIBBON < home
        assert window.hero.isHidden() and len(window.plate.field.clearings) == 1
        window.nav_home.click()
        application.processEvents()
        assert window.plate.height() == home and not window.hero.isHidden()
        window.set_onboarding(True)  # the guide needs the room: the plate becomes a ribbon above it
        assert window.plate.height() == window.GUIDE_RIBBON and window.hero.isHidden()
    finally:
        window.quitting = True
        window.close()
        window.deleteLater()


def test_window_sand_follows_the_theme_and_the_pill_does_not(application):
    from dataclasses import replace

    window = ui.MainWindow()
    try:
        theme.use(theme.LIGHT)
        window.apply_settings(replace(Settings(), theme="light"))
        assert window.plate.day and window.plate.ground == theme.LIGHT.window
        theme.use(theme.DARK)
        window.apply_settings(replace(Settings(), theme="dark"))
        assert not window.plate.day and window.plate.ground == theme.DARK.window
    finally:
        theme.use(theme.DARK)
        window.quitting = True
        window.close()
        window.deleteLater()


def test_settings_pages_hang_on_the_string(application, tmp_path):
    dialog = ui.SettingsDialog(Settings(), None, tmp_path)
    try:
        tabs = dialog.tabs
        assert [tabs.tabText(index) for index in range(tabs.count())] == [
            "General", "Text", "Output", "AI", "Models", "Advanced"]
        assert tabs.currentIndex() == 0 and tabs.nav.chosen().text() == "General"
        seen = []
        tabs.currentChanged.connect(seen.append)
        tabs.setCurrentIndex(4)
        assert tabs.currentWidget() is tabs.widget(4) and tabs.nav.chosen().text() == "Models" and seen == [4]
        tabs.nav.chosen().setChecked(True)  # choosing where you are changes nothing
        tabs.setCurrentIndex(99)  # nor does a page that does not exist
        assert tabs.currentIndex() == 4 and seen == [4]
        tabs.setCurrentWidget(tabs.widget(1))
        assert tabs.tabText(tabs.currentIndex()) == "Text"
        dialog.resize(700, 660)
        assert not dialog.grab().toImage().isNull()
    finally:
        dialog.models_panel.timer.stop()
        dialog.reject()
        dialog.deleteLater()
