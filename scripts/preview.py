"""Render the documentation screenshots without opening a device or registering a shortcut.

One picture of the home page for each design: docs/design-<name>.png. The design a new copy
starts in is also written as docs/app-preview.png. Name designs to render only those:
    $env:PYTHONPATH = "src"; .venv\\Scripts\\python.exe scripts\\preview.py [chrome departures terminal sand]
"""
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from whistle import designs, motion, theme
from whistle.config import Settings
from whistle.history import HistoryEntry
from whistle.ui import MainWindow

DOCS = Path(__file__).resolve().parents[1] / "docs"


def render(application, name: str) -> Path:
    design = designs.use(name)
    palette = design.palette("dark")
    theme.use(palette)
    application.setStyleSheet(design.stylesheet(palette))
    clock = motion.clock()
    window = MainWindow()
    window.apply_settings(replace(Settings(), language=None, spoken_languages=["en", "de"],
                                  recognizer="cohere", design=name))
    window.show_status("Ready. Click a text field and press your shortcut.")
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
    # The sand design draws its mark first and then makes room for the key: nine seconds. The others settle sooner.
    for _ in range((9 if name == "sand" else 3) * 60):
        clock.advance(1 / 60)
        application.processEvents()
    output = DOCS / f"design-{name}.png"
    window.grab().save(str(output))
    window.quitting = True
    window.close()
    window.deleteLater()
    application.processEvents()
    return output


def main():
    application = QApplication([])
    for file in ("SegUIVar.ttf", "segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "seguibl.ttf", "bahnschrift.ttf"):
        font = Path("C:/Windows/Fonts") / file
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
    application.setFont(QFont(["Segoe UI Variable Text", "Segoe UI"], 10))
    clock = motion.clock()
    clock.enabled = clock.manual = True  # animate by hand: the pictures show the window as it looks in use
    for name in sys.argv[1:] or designs.ORDER:
        output = render(application, name)
        print(output)
        if name == designs.DEFAULT:
            preview = DOCS / "app-preview.png"
            preview.write_bytes(output.read_bytes())
            print(preview)


if __name__ == "__main__":
    main()
