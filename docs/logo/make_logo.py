"""Render the DCKit logo files from the SVG files in this directory

Requirements: PyQt6 (QtSvg) and Pillow

    python make_logo.py

The text in the SVG files was converted to paths (Ubuntu Sans, bold),
so no fonts are required for rendering.
"""
import pathlib
import sys

from PIL import Image
from PyQt6 import QtCore, QtGui, QtSvg

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parent.parent


def render(svg, png, width, height):
    renderer = QtSvg.QSvgRenderer(str(HERE / svg))
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_ARGB32)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    image.save(str(png))


def main():
    app = QtGui.QGuiApplication(sys.argv)  # noqa: F841
    # application icon and splash screen
    render("icon.svg", ROOT / "dckit" / "img" / "icon.png", 256, 256)
    render("splash.svg", ROOT / "dckit" / "img" / "splash.png", 410, 100)
    # logo for the README
    render("dckit.svg", HERE / "dckit_h50.png", 205, 50)
    # Windows and macOS icons for the installers
    big = HERE / "_icon_1024.png"
    render("icon.svg", big, 1024, 1024)
    with Image.open(big) as im:
        im.save(ROOT / "build-recipes" / "DCKit.ico",
                sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128),
                       (256, 256)])
        im.save(ROOT / "build-recipes" / "DCKit.icns")
    big.unlink()


if __name__ == "__main__":
    main()
