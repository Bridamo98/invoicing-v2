"""Codificador ESC/POS puro (sin Qt, sin dependencias): imagen raster por bandas y modo texto."""

from __future__ import annotations

INIT = b"\x1b\x40"
CUT = b"\x1d\x56\x42\x00"  # avanza y corta parcial
ALIGN = {"left": b"\x1b\x61\x00", "center": b"\x1b\x61\x01", "right": b"\x1b\x61\x02"}
BOLD_ON, BOLD_OFF = b"\x1b\x45\x01", b"\x1b\x45\x00"
SIZE_NORMAL, SIZE_DOUBLE = b"\x1d\x21\x00", b"\x1d\x21\x11"
CODEPAGE_850 = b"\x1b\x74\x02"
BAND_ROWS = 256


def feed(lines: int) -> bytes:
    return b"\x1b\x64" + bytes([max(0, min(255, lines))])


def pack_gray(gray: bytes, width: int, height: int, bytes_per_line: int, threshold: int = 160) -> bytes:
    """Escala de grises (1 byte por píxel) -> 1 bit por píxel, MSB primero, 1 = punto negro."""
    table = bytes(49 if i < threshold else 48 for i in range(256))  # '1' oscuro, '0' claro
    row_bytes = (width + 7) // 8
    pad = b"0" * (row_bytes * 8 - width)
    out = bytearray()
    for y in range(height):
        start = y * bytes_per_line
        bits = gray[start : start + width].translate(table) + pad
        out += int(bits, 2).to_bytes(row_bytes, "big")
    return bytes(out)


def raster(packed: bytes, width: int, height: int, band_rows: int = BAND_ROWS) -> bytes:
    """GS v 0 por bandas: las impresoras viejas se atoran con una sola imagen muy alta."""
    row_bytes = (width + 7) // 8
    out = bytearray()
    for y0 in range(0, height, band_rows):
        rows = min(band_rows, height - y0)
        out += b"\x1d\x76\x30\x00"
        out += bytes([row_bytes & 0xFF, row_bytes >> 8, rows & 0xFF, rows >> 8])
        out += packed[y0 * row_bytes : (y0 + rows) * row_bytes]
    return bytes(out)


def image_job(gray: bytes, width: int, height: int, bytes_per_line: int, *, cut: bool = True) -> bytes:
    packed = pack_gray(gray, width, height, bytes_per_line)
    return INIT + ALIGN["center"] + raster(packed, width, height) + feed(4) + (CUT if cut else b"")


def barcode128(text: str, height: int = 80) -> bytes:
    data = b"{B" + text.encode("ascii")
    return (
        b"\x1d\x68" + bytes([height]) + b"\x1d\x77\x02" + b"\x1d\x48\x02"
        + b"\x1d\x6b\x49" + bytes([len(data)]) + data
    )


def text_job(lines: list[tuple[str, str]], *, cut: bool = True) -> bytes:
    """lines: (estilo, texto). Estilos: normal, bold, title, center, right, barcode, feed."""
    out = bytearray(INIT + CODEPAGE_850)
    for style, text in lines:
        if style == "barcode":
            out += ALIGN["center"] + barcode128(text) + b"\n" + ALIGN["left"]
            continue
        if style == "feed":
            out += feed(1)
            continue
        encoded = text.encode("cp850", errors="replace") + b"\n"
        if style == "title":
            out += ALIGN["center"] + BOLD_ON + SIZE_DOUBLE + encoded + SIZE_NORMAL + BOLD_OFF + ALIGN["left"]
        elif style == "bold":
            out += BOLD_ON + encoded + BOLD_OFF
        elif style == "center":
            out += ALIGN["center"] + encoded + ALIGN["left"]
        elif style == "right":
            out += ALIGN["right"] + encoded + ALIGN["left"]
        else:
            out += encoded
    out += feed(4)
    if cut:
        out += CUT
    return bytes(out)
