"""Write assets/whistle.ico, the icon of the program file, from the drawing the app uses itself.

The program file wears the mark of the design a new copy starts in (designs.DEFAULT). Run
after changing that mark, from the project folder in PowerShell:
    $env:PYTHONPATH = "src"; .venv\\Scripts\\python.exe scripts\\make_icon.py
"""
import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QFontDatabase, QGuiApplication

from whistle import designs
from whistle.designs.base import ICON_SIZES


def png_bytes(size: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    designs.get(designs.DEFAULT).pixmap(size).save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    application = QGuiApplication([])  # painting needs one; kept until the images are written
    # The offscreen platform knows no fonts by itself, and a mark may be set in type.
    for file in ("SegUIVar.ttf", "segoeui.ttf", "segoeuib.ttf", "seguibl.ttf", "bahnschrift.ttf"):
        font = Path("C:/Windows/Fonts") / file
        if font.exists():
            QFontDatabase.addApplicationFont(str(font))
    images = [png_bytes(size) for size in ICON_SIZES]
    # An .ico file: a header, one 16-byte entry per image, then the images (PNG, as Windows accepts).
    offset = 6 + 16 * len(images)
    parts = [struct.pack("<HHH", 0, 1, len(images))]
    for size, image in zip(ICON_SIZES, images, strict=True):
        parts.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offset))
        offset += len(image)
    output = Path(__file__).resolve().parents[1] / "assets" / "whistle.ico"
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(b"".join(parts + images))
    del application
    print(output)


if __name__ == "__main__":
    main()
