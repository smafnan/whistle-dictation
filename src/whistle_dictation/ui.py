"""Qt widgets; microphone and inference coordination lives in app.py."""
from __future__ import annotations

import math
import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QHeaderView, QPushButton, QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from . import models
from .audio import input_devices
from .config import Settings

STYLE = """
QWidget { background: #111820; color: #edf3f8; font-family: 'Segoe UI'; font-size: 14px; }
QMainWindow, QDialog { background: #111820; }
QLabel#eyebrow { color: #74dbca; font-size: 12px; font-weight: 700; }
QLabel#title { font-size: 32px; font-weight: 700; }
QLabel#muted { color: #9aafc1; }
QFrame#card { background: #1b2531; border: 1px solid #2a3949; border-radius: 12px; }
QFrame#card QLabel { background: transparent; }
QPushButton { background: #263746; border: 1px solid #3d5368; border-radius: 7px; padding: 10px 16px; }
QPushButton:hover { background: #334b5e; }
QPushButton:disabled { color: #697b8c; background: #1d2933; border-color: #293b49; }
QPushButton#primary { background: #74dbca; color: #112522; border: none; font-weight: 600; }
QPushButton#primary:hover { background: #91e9db; }
QPlainTextEdit, QLineEdit, QComboBox, QSpinBox { background: #18232e; border: 1px solid #3d5368;
 border-radius: 6px; padding: 8px; selection-background-color: #3b786e; }
QPlainTextEdit { padding: 12px; }
QCheckBox { spacing: 8px; }
QMenu { background: #1b2531; border: 1px solid #3d5368; }
QMenu::item { padding: 8px 20px; }
QMenu::item:selected { background: #334b5e; }
QTabWidget::pane { border: 1px solid #2a3949; border-radius: 8px; top: -1px; }
QTabBar::tab { background: #18232e; color: #9aafc1; border: 1px solid #2a3949; padding: 7px 14px;
 margin-right: 2px; border-top-left-radius: 6px; border-top-right-radius: 6px; }
QTabBar::tab:selected { background: #1b2531; color: #edf3f8; border-bottom-color: #1b2531; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #6b8399; border-radius: 4px;
 background: #18232e; }
QCheckBox::indicator:checked { background: #74dbca; border-color: #74dbca; }
QCheckBox::indicator:disabled { border-color: #33475a; background: #141d26; }
QCheckBox:disabled { color: #697b8c; }
QListWidget { background: #18232e; border: 1px solid #3d5368; border-radius: 6px; padding: 4px; }
QListWidget::item { padding: 4px 6px; border-radius: 4px; }
QListWidget::item:selected { background: #2f5d57; color: #edf3f8; }
QTableWidget { background: #18232e; border: 1px solid #3d5368; border-radius: 6px; gridline-color: #2a3949;
 selection-background-color: #2f5d57; selection-color: #edf3f8; }
QHeaderView::section { background: #1b2531; color: #9aafc1; border: none; border-bottom: 1px solid #2a3949;
 padding: 6px 8px; }
QSlider::groove:horizontal { height: 6px; background: #2a3949; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #3b786e; border-radius: 3px; }
QSlider::handle:horizontal { background: #74dbca; width: 16px; margin: -5px 0; border-radius: 8px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
"""


def tray_icon(color: str = "#74dbca") -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#16232e"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, 60, 60, 16, 16)
    painter.setBrush(QColor(color))
    for i, height in enumerate((14, 26, 38, 26, 14)):
        painter.drawRoundedRect(13 + i * 8, (64 - height) // 2, 5, height, 2, 2)
    painter.end()
    return QIcon(pixmap)


class LevelMeter(QWidget):
    """Five bars showing the live microphone level; red while the input is clipping."""

    BARS = 5

    def __init__(self):
        super().__init__()
        self.setFixedSize(54, 26)
        self._level = 0.0
        self._clipping = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    @staticmethod
    def scale(rms: float) -> float:
        """Map block RMS to 0..1 on a -60..0 dBFS scale."""
        if rms <= 0:
            return 0.0
        return min(1.0, max(0.0, (20 * math.log10(rms) + 60) / 60))

    def set_level(self, rms: float, clipping: bool = False) -> None:
        target = self.scale(rms)
        # Rise instantly, fall gently, so the bars read as a meter rather than flicker.
        self._level = target if target > self._level else self._level * 0.6 + target * 0.4
        self._clipping = clipping
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        lit = "#ff7979" if self._clipping else "#74dbca"
        for index in range(self.BARS):
            threshold = (index + 0.5) / self.BARS
            height = 6 + index * 5
            painter.setBrush(QColor(lit if self._level >= threshold else "#33475a"))
            painter.drawRoundedRect(index * 11, self.height() - height, 7, height, 2, 2)
        painter.end()


class Indicator(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(430, 58)
        self.setStyleSheet("background: #1b2531; border: 1px solid #74dbca; border-radius: 12px;")
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet("border: none; color: #edf3f8; background: transparent;")
        self.meter = LevelMeter()
        self.meter.setStyleSheet("border: none; background: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 6, 16, 6)
        layout.addWidget(self.meter)
        layout.addWidget(self.label, 1)
        self.position = "bottom"

    def display(self, text: str, screen, *, meter: bool = False) -> None:
        """Show the overlay without taking focus; position "off" keeps it hidden."""
        self.label.setText(text)
        self.meter.setVisible(meter)
        if not meter:
            self.meter.set_level(0.0)
        if self.position == "off":
            self.hide()
            return
        area = screen.availableGeometry()
        top = area.top() + 28 if self.position == "top" else area.bottom() - self.height() - 28
        self.move(area.center().x() - self.width() // 2, top)
        self.show()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Whistle Dictation")
        self.setWindowIcon(tray_icon())
        self.resize(860, 760)
        self.setMinimumSize(680, 600)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(18)
        eyebrow = QLabel("LOCAL VOICE · WINDOWS")
        eyebrow.setObjectName("eyebrow")
        layout.addWidget(eyebrow)
        title = QLabel("Speak into any textbox.")
        title.setObjectName("title")
        layout.addWidget(title)
        subtitle = QLabel("Click your textbox, hold the shortcut while you speak, then let go. "
                          "A quick tap keeps recording until you press it again.")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 15, 18, 15)
        self.status = QLabel("Preparing speech engine…")
        self.status.setWordWrap(True)
        self.shortcut = QLabel()
        self.shortcut.setObjectName("muted")
        self.shortcut.setWordWrap(True)
        card_layout.addWidget(self.status)
        card_layout.addWidget(self.shortcut)
        layout.addWidget(card)
        actions = QHBoxLayout()
        self.preview_button = QPushButton("Test microphone")
        self.preview_button.setObjectName("primary")
        self.cancel_button = QPushButton("Cancel")
        self.settings_button = QPushButton("Settings")
        self.retry_button = QPushButton("Retry engine")
        self.voice_button = QPushButton("Check my voice…")
        for button in (self.preview_button, self.cancel_button, self.settings_button, self.retry_button,
                       self.voice_button):
            actions.addWidget(button)
        layout.addLayout(actions)
        label = QLabel("RECENT DICTATIONS")
        label.setObjectName("eyebrow")
        layout.addWidget(label)
        self.history_list = QListWidget()
        self.history_list.setMaximumHeight(150)
        layout.addWidget(self.history_list)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText("Your latest dictation appears here. History stays in memory "
                                           "unless you choose to save it in Settings.")
        layout.addWidget(self.transcript, 1)
        self.details = QLabel("")
        self.details.setObjectName("muted")
        self.details.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.details)
        footer = QHBoxLayout()
        self.copy_button = QPushButton("Copy transcript")
        self.delete_button = QPushButton("Delete")
        self.clear_button = QPushButton("Clear all")
        self.rerun_model = QComboBox()
        self.rerun_model.setMinimumWidth(260)
        self.rerun_button = QPushButton("Re-transcribe")
        for widget in (self.copy_button, self.delete_button, self.clear_button):
            footer.addWidget(widget)
        footer.addStretch()
        footer.addWidget(self.rerun_model)
        footer.addWidget(self.rerun_button)
        layout.addLayout(footer)
        note = QLabel("Closing this window keeps dictation in the tray. Use the tray menu to quit.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.setCentralWidget(container)
        self.quitting = False

    def closeEvent(self, event) -> None:
        if self.quitting:
            event.accept()
        else:
            self.hide()
            event.ignore()

    def apply_settings(self, settings: Settings) -> None:
        language = settings.language.upper() if settings.language else "Auto"
        limit = (f"{settings.max_record_seconds // 60} min" if settings.max_record_seconds % 60 == 0
                 else f"{settings.max_record_seconds}s")
        model = models.get(settings.recognizer).label
        self.shortcut.setText(f"{settings.hotkey}   ·   {language}   ·   {model}   ·   {limit} limit")

    def show_history(self, entries, selected_id: str | None = None) -> None:
        """Fill the list newest first; selection drives the transcript pane."""
        self.history_list.blockSignals(True)
        self.history_list.clear()
        for entry in entries:
            stamp = time.strftime("%H:%M", time.localtime(entry.created))
            label = models.CATALOG[entry.model].label if entry.model in models.CATALOG else entry.model
            preview = entry.text if len(entry.text) <= 70 else entry.text[:67] + "…"
            note = f" · {entry.note}" if entry.note else ""
            item = QListWidgetItem(f"{stamp} · {label}{note} · {preview or '(no speech)'}")
            item.setData(Qt.ItemDataRole.UserRole, entry.id)
            self.history_list.addItem(item)
            if entry.id == selected_id:
                self.history_list.setCurrentItem(item)
        self.history_list.blockSignals(False)

    def selected_history_id(self) -> str | None:
        item = self.history_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None


def _section(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("eyebrow")
    return label


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


def _lines(edit: QPlainTextEdit) -> list[str]:
    return list(dict.fromkeys(line.strip() for line in edit.toPlainText().splitlines() if line.strip()))


def _combo(options, current) -> QComboBox:
    combo = QComboBox()
    for label, value in options:
        combo.addItem(label, value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


# Spoken prompts for the voice check. No digits: the scorer counts "30" against
# "thirty" as an error, which would measure formatting instead of recognition.
VOICE_PROMPTS = (
    "Please send the updated proposal to the whole team before the meeting.",
    "I checked the server logs and the error appears only after the latest update.",
    "Could you move our call to Thursday afternoon and invite the design team?",
    "The customer asked for a short summary of the changes and the next steps.",
    "Let me know if the shared folder is missing any of the signed documents.",
)


class VoiceCheckDialog(QDialog):
    """Record a few sentences, run every installed model on them, compare the errors.

    Recordings stay in memory and are discarded when the dialog closes. Each model
    runs in its own short-lived worker (SideRunner), never the dictation worker.
    Scores use the raw recognizer text, before any clean-up.
    """

    def __init__(self, root: Path, settings: Settings, parent=None, *, recorder_factory=None,
                 runner=None, prompts=VOICE_PROMPTS):
        super().__init__(parent)
        from .audio import MicrophoneRecorder
        from .sidecar import SideRunner

        self.root, self.settings, self.prompts = root, settings, prompts
        self.recorder_factory = recorder_factory or MicrophoneRecorder
        self.runner = runner or SideRunner(root)
        self.runner.on_job_done = self._model_done
        self.recorder = None
        self.recordings: list = []
        self.rows: list[dict] = []
        self.chosen_model: str | None = None
        self.setWindowTitle("Check which model understands you best")
        self.resize(720, 560)
        layout = QVBoxLayout(self)
        layout.addWidget(_note("Read each sentence aloud in your normal voice, with the microphone you "
                               "dictate with. The recordings stay in memory and are deleted when this "
                               "window closes. Every downloaded model then transcribes them."))
        self.progress = QLabel()
        self.progress.setObjectName("eyebrow")
        layout.addWidget(self.progress)
        self.prompt = QLabel()
        self.prompt.setWordWrap(True)
        self.prompt.setStyleSheet("font-size: 20px; font-weight: 600; padding: 8px 0;")
        layout.addWidget(self.prompt)
        controls = QHBoxLayout()
        self.meter = LevelMeter()
        self.record_button = QPushButton("Record")
        self.record_button.setObjectName("primary")
        self.redo_button = QPushButton("Record previous again")
        self.compare_button = QPushButton("Compare models")
        controls.addWidget(self.meter)
        for button in (self.record_button, self.redo_button, self.compare_button):
            controls.addWidget(button)
        controls.addStretch()
        layout.addLayout(controls)
        self.status = _note("")
        layout.addWidget(self.status)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Model", "Words wrong", "Error rate", "Sec / sentence",
                                              "Load (s)"])
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.use_button = buttons.addButton("Use selected model", QDialogButtonBox.ButtonRole.AcceptRole)
        self.use_button.setEnabled(False)
        buttons.rejected.connect(self.reject)
        self.use_button.clicked.connect(self._use_selected)
        layout.addWidget(buttons)
        self.record_button.clicked.connect(self.toggle_recording)
        self.redo_button.clicked.connect(self.redo_previous)
        self.compare_button.clicked.connect(self.compare)
        self.table.itemSelectionChanged.connect(
            lambda: self.use_button.setEnabled(bool(self.table.selectedItems()) and not self.runner.busy))
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._show_prompt()

    def _show_prompt(self) -> None:
        done = len(self.recordings)
        total = len(self.prompts)
        recording = self.recorder is not None
        if done < total:
            self.progress.setText(f"SENTENCE {done + 1} OF {total}")
            self.prompt.setText(self.prompts[done])
        else:
            self.progress.setText("ALL SENTENCES RECORDED")
            self.prompt.setText("Compare the models, then pick the one that made the fewest mistakes.")
        self.record_button.setText("Stop" if recording else "Record")
        self.record_button.setEnabled(recording or (done < total and not self.runner.busy))
        self.redo_button.setEnabled(bool(self.recordings) and not recording and not self.runner.busy)
        self.compare_button.setEnabled(done >= 2 and not recording and not self.runner.busy)

    def toggle_recording(self) -> None:
        if self.recorder is None:
            try:
                self.recorder = self.recorder_factory(device=self.settings.microphone, max_seconds=30)
                self.recorder.start()
                self.status.setText("Listening… click Stop when you finish the sentence.")
            except Exception as exc:
                self._close_recorder()
                self.status.setText(f"Could not start the microphone: {exc}")
        else:
            recorder, self.recorder = self.recorder, None
            try:
                captured = recorder.stop()
            except Exception as exc:
                self.status.setText(f"Recording failed: {exc}")
                captured = None
            if captured is not None and captured.duration >= 0.5:
                self.recordings.append(captured)
                self.status.setText("")
            elif captured is not None:
                self.status.setText("That was too short. Record the sentence again.")
        self._show_prompt()

    def redo_previous(self) -> None:
        if self.recordings and self.recorder is None:
            self.recordings.pop()
            self._show_prompt()

    def compare(self) -> None:
        installed = [spec.id for spec in models.CATALOG.values() if models.installed(self.root, spec.id)]
        if not installed:
            self.status.setText("Download at least one model in Settings → Models first.")
            return
        self.rows = []
        self.table.setRowCount(0)
        settings = replace(self.settings, translate_to_english=False)
        recordings = [(str(index), audio) for index, audio in enumerate(self.recordings)]
        for model_id in installed:
            self.runner.run(model_id, recordings, settings)
        self.status.setText(f"Comparing {len(installed)} model(s)… loading each takes a few seconds.")
        self._show_prompt()

    def _model_done(self, job, error: str | None) -> None:
        from .evaluation import score_words

        spec = models.get(job.model)
        if error:
            self.rows.append({"model": job.model, "label": spec.label, "error": error})
        else:
            totals = [0, 0]
            seconds = []
            for tag, message in job.results.items():
                errors = score_words(self.prompts[int(tag)], message.get("raw_text", message["text"]))
                totals[0] += errors.errors
                totals[1] += errors.reference_words
                seconds.append(message["seconds"])
            self.rows.append({"model": job.model, "label": spec.label, "errors": totals[0],
                              "words": totals[1], "rate": totals[0] / max(1, totals[1]),
                              "seconds": sum(seconds) / max(1, len(seconds)),
                              "load": job.load_seconds or 0.0})
        self._fill_table()
        if not self.runner.busy:
            self.status.setText("Done. Fewer words wrong is better; synthetic or single-speaker "
                                "results can differ from day to day, so recheck after changes.")
        self._show_prompt()

    def _fill_table(self) -> None:
        ordered = sorted(self.rows, key=lambda row: (row.get("rate", 2.0), row.get("seconds", 1e9)))
        self.table.setRowCount(len(ordered))
        for index, row in enumerate(ordered):
            if "error" in row:
                values = [row["label"], "failed", "", row["error"], ""]
            else:
                values = [row["label"], f"{row['errors']} of {row['words']}", f"{row['rate']:.1%}",
                          f"{row['seconds']:.2f}", f"{row['load']:.1f}"]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, row["model"])
                self.table.setItem(index, column, item)

    def _use_selected(self) -> None:
        items = self.table.selectedItems()
        if items and not self.runner.busy:
            self.chosen_model = items[0].data(Qt.ItemDataRole.UserRole)
            self.accept()

    def _tick(self) -> None:
        self.runner.poll()
        if self.recorder is not None:
            self.meter.set_level(self.recorder.level)

    def _close_recorder(self) -> None:
        recorder, self.recorder = self.recorder, None
        if recorder is not None:
            try:
                recorder.close()
            except Exception:
                pass

    def done(self, result: int) -> None:
        self.timer.stop()
        self.runner.cancel()
        self._close_recorder()
        self.recordings = []
        super().done(result)


def download_command(root: Path, model_id: str) -> tuple[str, list[str]]:
    """Run this app's own downloader in a child process (cancellable, network-enabled)."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--root", str(root), "--download", model_id]
    return sys.executable, ["-m", "whistle_dictation", "--root", str(root), "--download", model_id]


class ModelsPanel(QWidget):
    """Catalog with install status, download progress and removal of unused models."""

    def __init__(self, root: Path, selected: str, parent=None):
        super().__init__(parent)
        self.root = root
        self.selected = selected
        self.process: QProcess | None = None
        self.downloading: str | None = None
        self.rows: dict[str, dict] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for spec in models.CATALOG.values():
            card = QFrame()
            card.setObjectName("card")
            grid = QGridLayout(card)
            title = QLabel(f"<b>{spec.label}</b>")
            details = _note(f"{spec.summary} {spec.languages} · {spec.size_mb:,} MB · {spec.license}")
            status = QLabel()
            download = QPushButton("Download")
            remove = QPushButton("Remove")
            download.clicked.connect(lambda _=False, model_id=spec.id: self.start_download(model_id))
            remove.clicked.connect(lambda _=False, model_id=spec.id: self.remove(model_id))
            grid.addWidget(title, 0, 0)
            grid.addWidget(status, 0, 1, Qt.AlignmentFlag.AlignRight)
            grid.addWidget(details, 1, 0, 1, 2)
            buttons = QHBoxLayout()
            buttons.addStretch()
            buttons.addWidget(download)
            buttons.addWidget(remove)
            grid.addLayout(buttons, 2, 0, 1, 2)
            layout.addWidget(card)
            self.rows[spec.id] = {"status": status, "download": download, "remove": remove}
        self.error = _note("")
        layout.addWidget(self.error)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def installed(self, model_id: str) -> bool:
        return models.installed(self.root, model_id)

    def refresh(self) -> None:
        for model_id, row in self.rows.items():
            spec = models.get(model_id)
            busy = self.downloading is not None
            if model_id == self.downloading:
                total = max(1, spec.size_bytes)
                percent = min(99, int(100 * models.downloaded_bytes(self.root, model_id) / total))
                row["status"].setText(f"Downloading… {percent}%")
                row["download"].setText("Cancel")
                row["download"].setVisible(True)
                row["download"].setEnabled(True)
                row["remove"].setVisible(False)
                continue
            present = self.installed(model_id)
            row["status"].setText("Installed" + (" · in use" if model_id == self.selected else "")
                                  if present else "Not downloaded")
            row["download"].setText("Download")
            # Show only the action that applies; Whistle shares models/ and is never removable here.
            row["download"].setVisible(not present)
            row["download"].setEnabled(not busy)
            row["remove"].setVisible(present and bool(spec.folder))
            row["remove"].setEnabled(model_id != self.selected and not busy)

    def start_download(self, model_id: str) -> None:
        if self.downloading == model_id:
            self.cancel_download()
            return
        if self.downloading is not None:
            return
        self.error.setText("")
        program, arguments = download_command(self.root, model_id)
        process = QProcess(self)
        process.finished.connect(lambda code, _status, model=model_id: self._finished(model, code))
        self.process, self.downloading = process, model_id
        process.start(program, arguments)
        self.timer.start()
        self.refresh()

    def cancel_download(self) -> None:
        process, self.process = self.process, None
        model_id, self.downloading = self.downloading, None
        self.timer.stop()
        if process is not None:
            process.finished.disconnect()
            process.kill()
            process.waitForFinished(3000)
        if model_id:
            self.error.setText(f"{models.get(model_id).label} download cancelled; partial files stay "
                               "until the next download or removal.")
        self.refresh()

    def _finished(self, model_id: str, code: int) -> None:
        output = bytes(self.process.readAllStandardError()).decode(errors="replace") if self.process else ""
        self.process, self.downloading = None, None
        self.timer.stop()
        if code != 0 or not self.installed(model_id):
            last = output.strip().splitlines()[-1:] or ["the download did not complete"]
            self.error.setText(f"{models.get(model_id).label}: {last[0]}")
        self.refresh()

    def remove(self, model_id: str) -> None:
        spec = models.get(model_id)
        answer = QMessageBox.question(self, "Remove model",
                                      f"Delete the downloaded {spec.label} files ({spec.size_mb:,} MB)?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            models.remove(self.root, model_id)
        except Exception as exc:
            self.error.setText(str(exc))
        self.refresh()


class SettingsDialog(QDialog):
    """Tabbed settings; every tab writes into one validated Settings value on Save."""

    def __init__(self, settings: Settings, parent=None, root: Path | None = None):
        super().__init__(parent)
        if root is None:
            from .runtime import app_directory
            root = app_directory()
        self.root = root
        self.settings = settings
        self.result_settings = None
        self.setWindowTitle("Dictation settings")
        self.resize(680, 640)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._general_tab(settings), "General")
        self.tabs.addTab(self._text_tab(settings), "Text")
        self.tabs.addTab(self._sound_tab(settings), "Output")
        self.tabs.addTab(self._ai_tab(settings), "AI")
        self.models_panel = ModelsPanel(root, settings.recognizer)
        models_area, models_page = self._page()
        models_page.addWidget(_note("Every model runs offline. Downloads are pinned to a fixed "
                                    "version and checked before use; keep Settings open until a "
                                    "download finishes."))
        models_page.addWidget(self.models_panel)
        models_page.addStretch()
        self.tabs.addTab(models_area, "Models")
        self.tabs.addTab(self._advanced_tab(settings), "Advanced")
        layout.addWidget(self.tabs, 1)
        layout.addWidget(_note("Settings stay on this computer. Changes apply to the next recording."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _page() -> tuple[QScrollArea, QVBoxLayout]:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(14, 14, 14, 14)
        page.setSpacing(10)
        area.setWidget(content)
        return area, page

    def _general_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        form = QFormLayout()
        self.hotkey = QLineEdit(settings.hotkey)
        form.addRow("Global shortcut", self.hotkey)
        self.shortcut_mode = _combo((("Hold to talk, or tap to keep recording", "hold_or_toggle"),
                                     ("Press to start, press again to stop", "toggle"),
                                     ("Hold to talk only", "push_to_talk")), settings.shortcut_mode)
        form.addRow("Shortcut behaviour", self.shortcut_mode)
        self.language = _combo((("English", "en"), ("German", "de"), ("French", "fr"),
                                ("Spanish", "es"), ("Italian", "it"), ("Dutch", "nl"),
                                ("Polish", "pl"), ("Detect automatically", None)), settings.language)
        form.addRow("Spoken language", self.language)
        self.recognizer = _combo(
            [(spec.label + ("" if models.installed(self.root, spec.id) else "  (not downloaded)"), spec.id)
             for spec in models.CATALOG.values()], settings.recognizer)
        form.addRow("Speech model", self.recognizer)
        self.translate = QCheckBox("Translate speech into English text")
        self.translate.setChecked(settings.translate_to_english)
        form.addRow("", self.translate)
        self.recognizer.currentIndexChanged.connect(self._model_changed)
        self.microphone = QComboBox()
        self.microphone.addItem("Windows default microphone", None)
        try:
            for device in input_devices():
                self.microphone.addItem(f"{device['index']}: {device['name']}", device["index"])
        except Exception:
            self.microphone.addItem("Device enumeration unavailable", -1)
        selected = self.microphone.findData(settings.microphone)
        if selected < 0 and settings.microphone is not None:
            self.microphone.addItem(f"Unavailable device {settings.microphone}", settings.microphone)
            selected = self.microphone.count() - 1
        self.microphone.setCurrentIndex(max(0, selected))
        form.addRow("Microphone", self.microphone)
        self.maximum = QSpinBox()
        self.maximum.setRange(10, 900)
        self.maximum.setSuffix(" seconds")
        self.maximum.setValue(settings.max_record_seconds)
        form.addRow("Recording limit", self.maximum)
        page.addLayout(form)
        self.model_note = _note(
            "Whisper Turbo (1.6 GB) uses the language and dictionary as hints but needs about "
            "5 seconds per dictation on a CPU. Parakeet (0.7 GB) is several times faster, detects "
            "the language itself and uses the dictionary only through near-miss correction. "
            "All models run offline.")
        page.addWidget(self.model_note)
        self._model_changed()
        self.escape = QCheckBox("Press Escape to cancel while recording or transcribing")
        self.escape.setChecked(settings.cancel_with_escape)
        page.addWidget(self.escape)
        page.addStretch()
        return area

    def _model_changed(self, *_args) -> None:
        spec = models.get(self.recognizer.currentData())
        self.translate.setEnabled(spec.translate)
        self.translate.setToolTip("" if spec.translate else "Only Whisper small can translate.")
        missing = "" if models.installed(self.root, spec.id) else (
            " Not downloaded yet: use the Models tab before dictating.")
        self.model_note.setText(f"{spec.summary} {spec.languages}." + (
            " Uses the language and dictionary as hints." if spec.hints else
            " Detects the language itself; the dictionary is applied by near-miss correction.") + missing)

    def done(self, result: int) -> None:
        if self.models_panel.downloading is not None:
            answer = QMessageBox.question(self, "Download in progress",
                                          "Closing Settings cancels the model download. Close anyway?")
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.models_panel.cancel_download()
        super().done(result)

    def _text_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        self.cleanup = QCheckBox("Capitalize the first character and tidy punctuation spacing")
        self.cleanup.setChecked(settings.cleanup)
        self.punctuation = QCheckBox("Add a final period when punctuation is missing")
        self.punctuation.setChecked(settings.terminal_punctuation)
        self.space = QCheckBox("Add a space after inserted text")
        self.space.setChecked(settings.trailing_space)
        self.fuzzy = QCheckBox("Correct near-misses to personal dictionary words")
        self.fuzzy.setChecked(settings.fuzzy_vocabulary)
        self.fillers = QCheckBox("Remove filler sounds (uh, um) and repeated stutters")
        self.fillers.setChecked(settings.remove_fillers)
        for box in (self.cleanup, self.punctuation, self.space, self.fuzzy, self.fillers):
            page.addWidget(box)
        page.addWidget(_section("PERSONAL DICTIONARY"))
        page.addWidget(_note("One word or phrase per line. Used as a recognition hint and for near-miss correction."))
        self.keywords = QPlainTextEdit("\n".join(settings.keywords))
        self.keywords.setPlaceholderText("Cactus\nWhistle\nYour product name")
        self.keywords.setMinimumHeight(100)
        page.addWidget(self.keywords)
        page.addWidget(_section("EXACT REPLACEMENTS"))
        page.addWidget(_note("One rule per line: source => replacement."))
        self.replacements = QPlainTextEdit("\n".join(f"{a} => {b}" for a, b in settings.replacements.items()))
        self.replacements.setPlaceholderText("meet ily => Meetily")
        self.replacements.setMinimumHeight(90)
        page.addWidget(self.replacements)
        page.addWidget(_section("EXTRA FILLER WORDS"))
        page.addWidget(_note("Removed in addition to uh, hmm and similar sounds; one word or phrase per line."))
        self.custom_fillers = QPlainTextEdit("\n".join(settings.custom_filler_words))
        self.custom_fillers.setPlaceholderText("you know\nbasically")
        self.custom_fillers.setMinimumHeight(70)
        page.addWidget(self.custom_fillers)
        page.addStretch()
        return area

    def _sound_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        page.addWidget(_section("INSERTING TEXT"))
        insert_form = QFormLayout()
        self.insert_method = _combo((("Type it (never touches the clipboard)", "type"),
                                     ("Paste it (restores your clipboard afterwards)", "paste")),
                                    settings.insert_method)
        insert_form.addRow("Insert by", self.insert_method)
        self.auto_submit = _combo((("Off", "off"), ("Press Enter", "enter"), ("Press Ctrl+Enter", "ctrl_enter")),
                                  settings.auto_submit)
        insert_form.addRow("After inserting", self.auto_submit)
        page.addLayout(insert_form)
        page.addWidget(_note("Pasting is faster for long text and works in some apps that ignore typing; "
                             "the text is kept out of Windows clipboard history. Pressing Enter sends "
                             "chat messages and forms, so use it only where that is what you want."))
        page.addWidget(_section("SOUND AND OVERLAY"))
        self.sounds = QCheckBox("Play a short sound when recording starts and stops")
        self.sounds.setChecked(settings.audio_feedback)
        page.addWidget(self.sounds)
        form = QFormLayout()
        self.sound_theme = _combo((("Chime", "chime"), ("Pop", "pop"), ("Soft", "soft"),
                                   ("Custom (data/sounds/custom-start.wav, custom-stop.wav)", "custom")),
                                  settings.sound_theme)
        form.addRow("Sound", self.sound_theme)
        self.sound_volume = QSlider(Qt.Orientation.Horizontal)
        self.sound_volume.setRange(0, 100)
        self.sound_volume.setValue(settings.sound_volume)
        form.addRow("Volume", self.sound_volume)
        self.overlay = _combo((("Bottom of the screen", "bottom"), ("Top of the screen", "top"),
                               ("Hidden", "off")), settings.overlay)
        form.addRow("Recording overlay", self.overlay)
        page.addLayout(form)
        page.addWidget(_note("The overlay shows the live microphone level and warns when the input "
                             "is very quiet or clipping. It never takes keyboard focus."))
        page.addStretch()
        return area

    def _ai_tab(self, settings: Settings) -> QWidget:
        from .postprocess import AI_PRESETS, DEFAULT_AI_PROMPT

        area, page = self._page()
        page.addWidget(_note("AI clean-up sends the transcript text (never audio) to a language model. "
                             "The default address is Ollama on this computer, so nothing leaves it. "
                             "If the AI cannot be reached in time, the plain transcript is inserted."))
        form = QFormLayout()
        self.ai_mode = _combo((("Off", "off"), ("Only when I use the AI shortcut", "shortcut"),
                               ("For every dictation", "always")), settings.ai_cleanup)
        form.addRow("AI clean-up", self.ai_mode)
        self.ai_hotkey = QLineEdit(settings.ai_hotkey)
        form.addRow("AI shortcut", self.ai_hotkey)
        self.ai_url = QLineEdit(settings.ai_base_url)
        form.addRow("Server address", self.ai_url)
        model_row = QHBoxLayout()
        self.ai_model = QComboBox()
        self.ai_model.setEditable(True)
        self.ai_model.setCurrentText(settings.ai_model)
        self.ai_refresh = QPushButton("Find models")
        model_row.addWidget(self.ai_model, 1)
        model_row.addWidget(self.ai_refresh)
        form.addRow("Model", model_row)
        self.ai_key_env = QLineEdit(settings.ai_api_key_env)
        self.ai_key_env.setPlaceholderText("Only for online services, e.g. OPENAI_API_KEY")
        form.addRow("API key variable", self.ai_key_env)
        self.ai_timeout = QSpinBox()
        self.ai_timeout.setRange(5, 120)
        self.ai_timeout.setSuffix(" seconds")
        self.ai_timeout.setValue(settings.ai_timeout_seconds)
        form.addRow("Give up after", self.ai_timeout)
        page.addLayout(form)
        self.ai_where = _note("")
        page.addWidget(self.ai_where)
        page.addWidget(_section("INSTRUCTIONS FOR THE AI"))
        self.ai_preset = _combo([(name, name) for name in AI_PRESETS] + [("Custom", None)], None)
        page.addWidget(self.ai_preset)
        self.ai_prompt = QPlainTextEdit(settings.ai_prompt or DEFAULT_AI_PROMPT)
        self.ai_prompt.setMinimumHeight(110)
        page.addWidget(self.ai_prompt)
        matching = next((name for name, text in AI_PRESETS.items() if text == self.ai_prompt.toPlainText()), None)
        self.ai_preset.setCurrentIndex(self.ai_preset.findData(matching))
        self.ai_preset.currentIndexChanged.connect(
            lambda: self.ai_preset.currentData() and self.ai_prompt.setPlainText(AI_PRESETS[self.ai_preset.currentData()]))
        page.addWidget(_section("REWRITE COMMAND"))
        page.addWidget(_note("Optional. A command line that receives the text on standard input and prints "
                             "the replacement, for example: powershell -NoProfile -File C:\\path\\rewrite.ps1. "
                             "It runs after AI clean-up; failures or 30-second timeouts keep the text."))
        self.rewrite_command = QLineEdit(settings.rewrite_command)
        page.addWidget(self.rewrite_command)
        self.ai_url.textChanged.connect(self._ai_where_changed)
        self.ai_refresh.clicked.connect(self._find_ai_models)
        self._ai_where_changed()
        page.addStretch()
        return area

    def _ai_where_changed(self, *_args) -> None:
        from .postprocess import endpoint_host, is_local_url

        url = self.ai_url.text().strip()
        if is_local_url(url):
            self.ai_where.setText("This address is on this computer: transcripts stay local.")
            self.ai_where.setStyleSheet("")
        else:
            self.ai_where.setText(f"Transcripts will be sent to {endpoint_host(url)} when AI clean-up runs.")
            self.ai_where.setStyleSheet("color: #ff9b9b;")

    def _find_ai_models(self) -> None:
        from .postprocess import PostprocessError, list_models

        try:
            names = list_models(self.ai_url.text().strip(), self.ai_key_env.text().strip())
        except PostprocessError as exc:
            self.ai_where.setText(f"Could not list models: {exc}")
            return
        current = self.ai_model.currentText()
        self.ai_model.clear()
        self.ai_model.addItems(names)
        self.ai_model.setCurrentText(current if current in names or not names else names[0])
        self.ai_where.setText(f"Found {len(names)} model(s).")

    def _advanced_tab(self, settings: Settings) -> QWidget:
        area, page = self._page()
        page.addWidget(_section("HISTORY"))
        form = QFormLayout()
        self.history_size = QSpinBox()
        self.history_size.setRange(0, 50)
        self.history_size.setSpecialValueText("Off")
        self.history_size.setValue(settings.history_size)
        form.addRow("Recent dictations to keep", self.history_size)
        page.addLayout(form)
        self.keep_history = QCheckBox("Save the history text to data/history.json between sessions")
        self.keep_history.setChecked(settings.keep_history)
        page.addWidget(self.keep_history)
        page.addWidget(_note("Recordings are kept in memory only, so a dictation can be re-transcribed "
                             "with another model until the app quits; they are never written to disk. "
                             "Turning saving off deletes the saved file."))
        self._advanced_extra(page, settings)
        page.addStretch()
        return area

    def _advanced_extra(self, page: QVBoxLayout, settings: Settings) -> None:
        page.addWidget(_section("MEMORY"))
        form = QFormLayout()
        self.unload = _combo((("Never", 0), ("After 2 minutes", 2), ("After 5 minutes", 5),
                              ("After 10 minutes", 10), ("After 15 minutes", 15), ("After 1 hour", 60)),
                             settings.unload_after_minutes)
        form.addRow("Unload the speech model when idle", self.unload)
        page.addLayout(form)
        page.addWidget(_note("Unloading frees the model's memory (up to about 2 GB). The next dictation "
                             "reloads it while you speak, so short dictations may wait a few seconds."))
        page.addWidget(_section("MICROPHONE"))
        self.keep_mic = QCheckBox("Keep the microphone open between dictations (instant start)")
        self.keep_mic.setChecked(settings.keep_microphone_open)
        page.addWidget(self.keep_mic)
        page.addWidget(_note("The microphone then stays on while the app runs, and Windows shows its "
                             "microphone-in-use icon. Each dictation also includes the 0.3 seconds "
                             "before you pressed the shortcut, so the first word is not clipped. "
                             "That audio is held in memory only and discarded unless you dictate."))
        page.addWidget(_section("WINDOWS"))
        self.mute = QCheckBox("Mute the speakers while recording (restored afterwards)")
        self.mute.setChecked(settings.mute_while_recording)
        page.addWidget(self.mute)
        from . import system
        try:
            enabled = system.autostart_enabled()
        except Exception:
            enabled = False
        self.autostart = QCheckBox("Start with Windows, in the tray")
        self.autostart.setChecked(enabled)
        self.start_with_windows = None
        page.addWidget(self.autostart)
        page.addWidget(_note("Command line: run the app with --toggle, --toggle-ai or --cancel to control "
                             "the running copy, for example from a launcher or another hotkey tool."))

    def collect(self) -> Settings:
        """Read every control into a validated Settings value (raises on invalid input)."""
        replacements = {}
        for line in self.replacements.toPlainText().splitlines():
            if not line.strip():
                continue
            if "=>" not in line:
                raise ValueError("Each replacement needs source => replacement.")
            source, target = (piece.strip() for piece in line.split("=>", 1))
            if source.casefold() in {key.casefold() for key in replacements}:
                raise ValueError(f"Duplicate replacement: {source}")
            replacements[source] = target
        from .win32 import parse_hotkey
        return replace(
            self.settings, hotkey=parse_hotkey(self.hotkey.text()).canonical,
            shortcut_mode=self.shortcut_mode.currentData(),
            language=self.language.currentData(), recognizer=self.recognizer.currentData(),
            translate_to_english=self.translate.isChecked(),
            microphone=self.microphone.currentData(),
            max_record_seconds=self.maximum.value(), cleanup=self.cleanup.isChecked(),
            terminal_punctuation=self.punctuation.isChecked(), trailing_space=self.space.isChecked(),
            fuzzy_vocabulary=self.fuzzy.isChecked(), remove_fillers=self.fillers.isChecked(),
            audio_feedback=self.sounds.isChecked(), sound_theme=self.sound_theme.currentData(),
            sound_volume=self.sound_volume.value(), overlay=self.overlay.currentData(),
            cancel_with_escape=self.escape.isChecked(),
            history_size=self.history_size.value(), keep_history=self.keep_history.isChecked(),
            insert_method=self.insert_method.currentData(), auto_submit=self.auto_submit.currentData(),
            ai_cleanup=self.ai_mode.currentData(), ai_hotkey=parse_hotkey(self.ai_hotkey.text()).canonical,
            ai_base_url=self.ai_url.text().strip(), ai_model=self.ai_model.currentText().strip(),
            ai_api_key_env=self.ai_key_env.text().strip(), ai_timeout_seconds=self.ai_timeout.value(),
            ai_prompt="" if self.ai_prompt.toPlainText().strip() == self._default_prompt() else
            self.ai_prompt.toPlainText().strip(),
            rewrite_command=self.rewrite_command.text().strip(),
            unload_after_minutes=self.unload.currentData(),
            mute_while_recording=self.mute.isChecked(),
            keep_microphone_open=self.keep_mic.isChecked(),
            keywords=_lines(self.keywords), custom_filler_words=_lines(self.custom_fillers),
            replacements=replacements).validate()

    @staticmethod
    def _default_prompt() -> str:
        from .postprocess import DEFAULT_AI_PROMPT
        return DEFAULT_AI_PROMPT

    def save(self) -> None:
        try:
            self.result_settings = self.collect()
            self.start_with_windows = self.autostart.isChecked()
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Check settings", str(exc))
