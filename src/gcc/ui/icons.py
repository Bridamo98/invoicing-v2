"""Iconos de línea dibujados con QPainter (sin archivos ni dependencias): nítidos a cualquier escala y del color del diseño.

Se dibujan en una cuadrícula de 24×24, al doble de resolución para pantallas con escala.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

NAMES = ("factura", "buscar", "clientes", "reportes", "ajustes")


def _draw(painter: QPainter, name: str) -> None:
    if name == "factura":  # recibo con borde inferior dentado y renglones
        p = QPainterPath(QPointF(6, 3))
        p.lineTo(18, 3)
        p.lineTo(18, 21)
        for i, x in enumerate((16, 14, 12, 10, 8, 6)):
            p.lineTo(x, 19.6 if i % 2 == 0 else 21)
        p.closeSubpath()
        painter.drawPath(p)
        for y, x2 in ((8, 15), (12, 15), (16, 12.5)):
            painter.drawLine(QPointF(9, y), QPointF(x2, y))
    elif name == "buscar":
        painter.drawEllipse(QPointF(10.5, 10.5), 6, 6)
        painter.drawLine(QPointF(15, 15), QPointF(20, 20))
    elif name == "clientes":
        painter.drawEllipse(QPointF(9, 8), 3.5, 3.5)
        p = QPainterPath(QPointF(3, 20))
        p.cubicTo(3, 14.5, 15, 14.5, 15, 20)
        painter.drawPath(p)
        painter.drawArc(QRectF(13.5, 4.5, 6, 6), -60 * 16, 220 * 16)
        p = QPainterPath(QPointF(17.5, 14.2))
        p.cubicTo(19.6, 14.7, 21, 16.8, 21, 20)
        painter.drawPath(p)
    elif name == "reportes":
        painter.drawLine(QPointF(4, 20), QPointF(20, 20))
        for x, top in ((7, 13), (12, 6.5), (17, 10)):
            painter.drawLine(QPointF(x, 16.8), QPointF(x, top))
    elif name == "ajustes":  # tres deslizadores
        knobs = ((4, 7, 10), (4, 12, 15), (4, 17, 8))
        for x, y, _ in knobs:
            painter.drawLine(QPointF(x, y), QPointF(20, y))
        for _, y, k in knobs:
            painter.save()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.setBrush(Qt.GlobalColor.black)
            painter.drawEllipse(QPointF(k, y), 2.4, 2.4)
            painter.restore()
            painter.drawEllipse(QPointF(k, y), 2.2, 2.2)


def pixmap(name: str, color: str, size: int = 24, width: float = 1.8) -> QPixmap:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size * scale / 24, size * scale / 24)
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _draw(painter, name)
    painter.end()
    pm.setDevicePixelRatio(scale)
    return pm


def icon(name: str, color: str, active: str | None = None) -> QIcon:
    """Normal en `color`; seleccionado (lista) o marcado (barra) en `active`."""
    ic = QIcon()
    ic.addPixmap(pixmap(name, color), QIcon.Mode.Normal, QIcon.State.Off)
    if active:
        on = pixmap(name, active)
        ic.addPixmap(on, QIcon.Mode.Selected, QIcon.State.Off)
        ic.addPixmap(on, QIcon.Mode.Normal, QIcon.State.On)
        ic.addPixmap(on, QIcon.Mode.Selected, QIcon.State.On)
    return ic
