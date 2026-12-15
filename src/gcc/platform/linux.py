"""Linux (desarrollo): usa CUPS si existe (lp -o raw); si no, no hay impresoras y se trabaja en modo archivo."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from gcc.core.printer_plan import PrinterInfo, Scan


def list_printers() -> list[str]:
    if not shutil.which("lpstat"):
        return []
    out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=5, check=False)
    return sorted(line.strip() for line in out.stdout.splitlines() if line.strip())


def default_printer() -> str:
    return ""


def send_raw(printer: str, data: bytes, job: str = "GCC") -> None:
    if not shutil.which("lp"):
        raise RuntimeError("No hay CUPS en este equipo; use el modo 'Archivo'")
    subprocess.run(["lp", "-d", printer, "-t", job, "-o", "raw"], input=data, check=True, timeout=30)


def open_folder(path: Path) -> None:
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)])


def is_admin() -> bool:
    return False


def scan_printers() -> Scan:
    """En Linux solo se listan las colas de CUPS: no hay instalación automática."""
    return Scan(tuple(PrinterInfo(n) for n in list_printers()), supported=False)


def install_printer(queue: str, driver: str, port: str, create_port: bool = False) -> None:
    raise RuntimeError("La instalación automática de impresoras solo funciona en Windows")


def set_online(name: str) -> None:
    return None


def cli_command() -> list[str]:
    import sys

    return [sys.executable, "-m", "gcc.cli"]


def run_elevated(args: list[str], timeout_s: int = 300) -> int:
    raise RuntimeError("Solo en Windows")
