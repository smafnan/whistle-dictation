"""Write the two pictures of the Setup program (installer/Whistle.iss) from the drawing the app uses itself.

The tall picture stands on the last page of Setup: the sand mark on the night plate of the
Sand design, with the name under it. The small one stands at the top right of every other
page: the icon of the design a new copy starts in. Each is written at three sizes, for
screens set to 100 %, 150 % and 200 %.

scripts/BuildInstaller.ps1 runs this with the folder to write to. By hand, from the project
folder in PowerShell:
    $env:PYTHONPATH = "src"; .venv\\Scripts\\python.exe scripts\\make_installer_art.py .cache\\installer\\art
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QLinearGradient, QPainter

from whistle import brand, designs
from whistle.theme import DISPLAY_FAMILIES

TALL = (164, 314)  # what Inno Setup shows at 100 %
SMALL = 55
SCALES = (1.0, 1.5, 2.0)


def tall(scale: float) -> QImage:
    width, height = round(TALL[0] * scale), round(TALL[1] * scale)
    image = QImage(width, height, QImage.Format.Format_RGB888)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    ground = QLinearGradient(0, 0, 0, height)
    ground.setColorAt(0.0, QColor(brand.NIGHT_TOP))
    ground.setColorAt(1.0, QColor(brand.NIGHT_BOTTOM))
    painter.fillRect(0, 0, width, height, ground)
    # The letter and its stop reach from 10.5 to about 53 of the mark's 64 units: a little
    # left of the middle of its square, so the square is moved right by that much.
    side = 132 * scale
    brand.paint_sand_mark(painter, QRectF((width - side) / 2 + 0.3 * scale, 58 * scale, side, side))
    font = QFont()
    font.setFamilies(DISPLAY_FAMILIES)
    font.setPixelSize(round(26 * scale))
    font.setWeight(QFont.Weight.Light)
    painter.setFont(font)
    painter.setPen(QColor(brand.GOLD_HOT))
    painter.drawText(QRectF(0, 178 * scale, width, 40 * scale),
                     Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, "Whistle")
    painter.end()
    return image


def small(scale: float) -> QImage:
    size = round(SMALL * scale)
    image = QImage(size, size, QImage.Format.Format_RGB888)
    image.fill(QColor("#FFFFFF"))  # the ground of Setup's page heads
    painter = QPainter(image)
    painter.drawPixmap(0, 0, designs.get(designs.DEFAULT).pixmap(size))
    painter.end()
    return image


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Give the folder to write the pictures to.")
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    application = QGuiApplication([])  # painting needs one; kept until the pictures are written
    # The offscreen platform knows no fonts by itself.
    for file in ("bahnschrift.ttf", "SegUIVar.ttf", "segoeui.ttf"):
        font = Path("C:/Windows/Fonts") / file
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
    for scale in SCALES:
        percent = round(scale * 100)
        for name, image in ((f"wizard-{percent}.bmp", tall(scale)), (f"wizard-small-{percent}.bmp", small(scale))):
            if not image.save(str(folder / name), "BMP"):
                raise SystemExit(f"Could not write {folder / name}")
            print(folder / name)
    del application


if __name__ == "__main__":
    main()
