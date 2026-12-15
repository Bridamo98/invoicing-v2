"""Impresión cruda (RAW) por la cola de Windows: sirve para USB, COM virtual o red con el driver del fabricante
o con el driver integrado "Generic / Text Only"."""

from __future__ import annotations

import os
from pathlib import Path

import win32print


def list_printers() -> list[str]:
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return sorted({p[2] for p in win32print.EnumPrinters(flags)})


def default_printer() -> str:
    try:
        return win32print.GetDefaultPrinter()
    except Exception:
        return ""


def send_raw(printer: str, data: bytes, job: str = "GCC") -> None:
    if not printer:
        raise RuntimeError("No hay impresora configurada")
    handle = win32print.OpenPrinter(printer)
    try:
        win32print.StartDocPrinter(handle, 1, (job, None, "RAW"))
        try:
            win32print.StartPagePrinter(handle)
            win32print.WritePrinter(handle, data)
            win32print.EndPagePrinter(handle)
        finally:
            win32print.EndDocPrinter(handle)
    finally:
        win32print.ClosePrinter(handle)


def open_folder(path: Path) -> None:
    os.startfile(str(path))  # type: ignore[attr-defined]
