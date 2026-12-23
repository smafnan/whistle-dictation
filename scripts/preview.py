"""Render the documentation screenshot without opening a device or registering a shortcut."""
import os
import time
from dataclasses import replace
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from whistle_dictation.config import Settings
from whistle_dictation.history import HistoryEntry
from whistle_dictation import motion, theme
from whistle_dictation.theme import DARK, stylesheet
from whistle_dictation.ui import MainWindow


def main():
    application = QApplication([])
    for name in ("SegUIVar.ttf", "segoeui.ttf", "segoeuib.ttf", "bahnschrift.ttf"):
        font = Path("C:/Windows/Fonts") / name
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
    theme.use(DARK)
    clock = motion.clock()
    clock.enabled = clock.manual = True  # animate by hand: the picture shows the sand as it looks in use
    application.setStyleSheet(stylesheet(DARK))
    window = MainWindow()
    window.apply_settings(replace(Settings(), language=None, spoken_languages=["en", "de"],
                                  recognizer="cohere"))
    window.status.setText("Ready. Click a text field and press your shortcut.")
    window.cancel_button.setEnabled(False)
    window.retry_button.setEnabled(False)
    now = time.time()
    entries = [  # synthetic examples only
        HistoryEntry("Please send the updated proposal to the whole team before the meeting on Thursday.",
                     "", "cohere", 0.3, 5.2, created=now),
        HistoryEntry("Können Sie mir bitte die Unterlagen bis morgen Nachmittag schicken?", "",
                     "cohere", 0.3, 4.1, note="hands-free", created=now - 120),
    ]
    window.show_history(entries, entries[0].id)
    window.transcript.setPlainText(entries[0].text)
    window.show_last(entries[0].text)
    window.show_stats({"words_today": 412, "words_total": 18240, "wpm": 142, "minutes_saved": 310})
    window.set_onboarding(False)
    window.show()
    application.processEvents()
    for _ in range(9 * 60):  # nine seconds: the sand has drawn the mark and made room for the key
        clock.advance(1 / 60)
        application.processEvents()
    output = Path(__file__).resolve().parents[1] / "docs" / "app-preview.png"
    window.grab().save(str(output))
    window.quitting = True
    window.close()
    print(output)


if __name__ == "__main__":
    main()
