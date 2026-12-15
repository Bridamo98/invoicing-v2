"""HTML -> imagen de 576 px (72 mm a 203 ppp) con Qt. La misma imagen se ve en pantalla, se imprime y se
guarda como PNG/PDF: lo que se previsualiza es exactamente lo que sale."""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QTextDocument,
)

from gcc.core import code128

FONTS_DIR = Path(__file__).resolve().parent / "fonts"
FONT_FAMILY = "DejaVu Sans"
DPI = 203
_app_ref: list[QGuiApplication] = []
_fonts_loaded = False


def ensure_app() -> None:
    """Para la línea de comandos y las pruebas: crea un QGuiApplication si no existe."""
    if QGuiApplication.instance() is not None:
        return
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app_ref.append(QGuiApplication([sys.argv[0] if sys.argv else "gcc"]))


def ensure_fonts() -> None:
    global _fonts_loaded
    if _fonts_loaded:
        return
    ensure_app()
    for f in sorted(FONTS_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    _fonts_loaded = True


def barcode_image(text: str, max_width: int, height: int = 80) -> QImage:
    modules = code128.encode(text)
    quiet = 10
    total = len(modules) + 2 * quiet
    module_px = max(1, min(3, max_width // total))
    img = QImage(total * module_px, height, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    x = quiet * module_px
    for m in modules:
        if m == "1":
            p.fillRect(x, 0, module_px, height, QColor("black"))
        x += module_px
    p.end()
    return img


def logo_image(data: bytes, max_width: int) -> QImage | None:
    img = QImage.fromData(data)
    if img.isNull():
        return None
    target = int(max_width * 0.7)
    if img.width() > target:
        img = img.scaledToWidth(target, Qt.TransformationMode.SmoothTransformation)
    # Tramado de difusión aquí: el umbral posterior no lo daña y los logos se ven bien en térmica.
    mono = img.convertToFormat(QImage.Format.Format_Mono, Qt.ImageConversionFlag.DiffuseDither)
    return mono.convertToFormat(QImage.Format.Format_RGB32)


def html_to_image(html: str, width: int, resources: dict[str, QImage] | None = None) -> QImage:
    ensure_fonts()
    doc = QTextDocument()
    doc.setDocumentMargin(4)
    font = QFont(FONT_FAMILY)
    font.setPixelSize(22)
    doc.setDefaultFont(font)
    for name, img in (resources or {}).items():
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
    doc.setHtml(html)
    doc.setTextWidth(width)
    height = max(1, math.ceil(doc.size().height()))
    img = QImage(width, height, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    doc.drawContents(p)
    p.end()
    return img.convertToFormat(QImage.Format.Format_Grayscale8)


def gray_bytes(img: QImage) -> tuple[bytes, int, int, int]:
    g = img.convertToFormat(QImage.Format.Format_Grayscale8)
    data = bytes(g.constBits())[: g.sizeInBytes()]
    return data, g.width(), g.height(), g.bytesPerLine()


def save_png(img: QImage, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not img.save(str(path), "PNG"):
        raise OSError(f"No se pudo guardar {path}")
    return path


def save_pdf(img: QImage, path: Path, width_mm: float = 72.0) -> Path:
    """PDF del tamaño del recibo (para enviar por WhatsApp/correo o archivar)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    height_mm = img.height() * width_mm / img.width()
    writer = QPdfWriter(str(path))
    writer.setResolution(DPI)
    writer.setPageLayout(
        QPageLayout(
            QPageSize(QSizeF(width_mm, height_mm), QPageSize.Unit.Millimeter, "recibo"),
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
        )
    )
    p = QPainter(writer)
    page = p.viewport()
    p.drawImage(QRectF(0, 0, page.width(), page.width() * img.height() / img.width()), img)
    p.end()
    return path
