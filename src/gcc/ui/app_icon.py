"""Ícono del programa: percha clara sobre una placa verde azulado con costura (tintorería de cuero y gamuza).

Colores del diseño «Fresco» (acento #0E7C66).

Se dibuja con QPainter en una cuadrícula de 256×256 (sin archivos). De aquí salen:
- el ícono de las ventanas (`qicon()`), que Windows también usa en la barra de tareas;
- `gcc.ico` para gcc.exe, gcc-cli.exe, el instalador y los accesos directos (`write_ico()`, lo llama build.ps1).

En tamaños pequeños se quita la costura y el trazo se engruesa para que la percha se lea a 16 px.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)  # los que pide Windows (escalas 100 %–250 % y vistas del Explorador)
TILE_TOP = "#159A80"
TILE_BOTTOM = "#0A6654"
EDGE = "#085445"
CREAM = "#F7FFFC"
STITCH = "#DDF2EC"


def _hanger(top: float) -> QPainterPath:
    """Gancho + hombros de la percha; `top` es el borde superior del gancho."""
    p = QPainterPath()
    neck = top + 66
    p.moveTo(128, neck)
    p.lineTo(128, top + 50)
    # gancho: sube por la derecha, pasa por arriba y baja un poco por la izquierda
    p.arcTo(QRectF(106, top, 44, 44), 270, 280)
    p.moveTo(128, neck)
    p.lineTo(48, neck + 68)
    p.quadTo(40, neck + 76, 52, neck + 76)
    p.lineTo(204, neck + 76)
    p.quadTo(216, neck + 76, 208, neck + 68)
    p.closeSubpath()
    return p


def paint(painter: QPainter, size: int) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 256, size / 256)
    small = size <= 24
    margin = 4 if small else 10
    tile = QRectF(margin, margin, 256 - 2 * margin, 256 - 2 * margin)
    radius = 44 if small else 52

    grad = QLinearGradient(QPointF(0, margin), QPointF(0, 256 - margin))
    grad.setColorAt(0, QColor(TILE_TOP))
    grad.setColorAt(1, QColor(TILE_BOTTOM))
    painter.setBrush(grad)
    painter.setPen(Qt.PenStyle.NoPen if small else QPen(QColor(EDGE), 4))
    painter.drawRoundedRect(tile, radius, radius)

    if size >= 40:  # costura, como en una prenda de cuero
        stitch = QColor(STITCH)
        stitch.setAlphaF(0.7)
        pen = QPen(stitch, 6 if size >= 128 else 8)
        pen.setDashPattern([2.2, 1.6])
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = 28
        painter.drawRoundedRect(tile.adjusted(inset - margin, inset - margin, margin - inset, margin - inset),
                                radius - 18, radius - 18)

    # Trazo de ~1,7 px como mínimo en pantalla para que no se pierda en 16–24 px.
    width = max(16.0, 1.7 * 256 / size)
    pen = QPen(QColor(CREAM), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(_hanger(60 if small else 64))
    painter.restore()


def image(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    paint(painter, size)
    painter.end()
    return img


def qicon() -> QIcon:
    ic = QIcon()
    for s in SIZES:
        ic.addPixmap(QPixmap.fromImage(image(s)))
    return ic


def _png(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(data)


def ico_bytes(sizes: tuple[int, ...] = SIZES) -> bytes:
    """Archivo .ico con una imagen PNG por tamaño (formato que Windows Vista+ lee, también para 256 px)."""
    pngs = [_png(image(s)) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for s, png in zip(sizes, pngs, strict=True):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    return out + b"".join(pngs)


def write_ico(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ico_bytes())
    return path


if __name__ == "__main__":  # python -m gcc.ui.app_icon build\gcc.ico
    import os
    import sys

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication

    _app = QGuiApplication.instance() or QGuiApplication([])
    print(write_ico(Path(sys.argv[1] if len(sys.argv) > 1 else "gcc.ico")))
