"""Sand: a night plate on which gold sand draws the sound. The first design, kept as it was.

The window draws this one itself (plate.py, widgets.py, brand.py); the design only names
its colours and its mark.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QIcon, QPainter, QPixmap

from .. import brand, theme
from .base import Design


class Sand(Design):
    id = "sand"
    label = "Sand"
    blurb = "Gold sand on a night plate draws the sound."
    appearances = True

    def palette(self, appearance: str = "dark") -> theme.Palette:
        return theme.palette_for(appearance)

    @staticmethod
    def _colour(recording: bool) -> str:
        return theme.DARK.danger if recording else brand.GOLD  # the mark stands on the night plate in both themes

    def mark(self, painter: QPainter, rect: QRectF, recording: bool = False) -> None:
        painter.drawPixmap(rect.toRect(), brand.icon_pixmap(max(16, round(rect.width())), self._colour(recording)))

    def pixmap(self, size: int = 64, recording: bool = False) -> QPixmap:
        return brand.icon_pixmap(size, self._colour(recording))

    def icon(self, recording: bool = False) -> QIcon:
        return brand.app_icon(self._colour(recording))


DESIGN = Sand()
