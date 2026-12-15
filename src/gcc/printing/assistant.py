"""Revisar e instalar la impresora térmica con un clic (lo usan el asistente gráfico y `gcc-cli impresora`).

1. `check()`   mira el equipo y decide (ver gcc.core.printer_plan).
2. `install()` crea la cola de impresión; si el usuario no es administrador, relanza gcc-cli con UAC.
3. `apply()`   guarda impresora y modo en la configuración; luego se imprime un recibo de prueba.
"""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import asdict
from pathlib import Path

from gcc.core.printer_plan import Plan, Scan, plan
from gcc.db.settings import Settings
from gcc.platform import current as platform

log = logging.getLogger(__name__)
SELECTED_MODES = {"image", "text", "driver"}


class AssistantError(Exception):
    pass


def configured_name(settings: Settings) -> str:
    return settings.get("printer.name") if settings.get("printer.mode") in SELECTED_MODES else ""


def check(settings: Settings, scan: Scan | None = None) -> tuple[Plan, Scan]:
    scan = scan if scan is not None else platform.scan_printers()
    p = plan(scan, configured_name(settings))
    log.info("Revisión de impresora: %s (%s)", p.status, p.printer or p.port or "-")
    return p, scan


def install(p: Plan, *, elevate: bool = True) -> None:
    if p.status != "instalar":
        return
    if platform.is_admin():
        platform.install_printer(p.queue_name, p.driver, p.port, create_port=p.create_port)
        return
    if not elevate:
        raise AssistantError("Instalar una impresora requiere permiso de administrador")
    result = Path(tempfile.mkdtemp(prefix="gcc-impresora-")) / "resultado.json"
    args = ["impresora", "instalar", "--puerto", p.port, "--driver", p.driver, "--nombre", p.queue_name,
            "--resultado", str(result)]
    code = platform.run_elevated(args + (["--crear-puerto"] if p.create_port else []))
    detail = ""
    if result.exists():
        detail = json.loads(result.read_text(encoding="utf-8")).get("error", "")
    if code != 0:
        raise AssistantError(f"No se pudo instalar la impresora: {detail or f'código {code}'}")


def set_online(name: str, *, elevate: bool = True) -> None:
    try:
        platform.set_online(name)
    except Exception as e:  # sin permiso: se intenta con UAC
        if not elevate or platform.is_admin():
            raise AssistantError(f"No se pudo poner en línea «{name}»: {e}") from e
        if platform.run_elevated(["impresora", "en-linea", name]) != 0:
            raise AssistantError(f"No se pudo poner en línea «{name}»") from e


def apply(settings: Settings, printer: str, mode: str = "image", width_dots: str | None = None) -> None:
    values = {"printer.mode": mode, "printer.name": printer}
    if width_dots:
        values["printer.width_dots"] = width_dots
        values["printer.columns"] = "48" if width_dots == "576" else "32"
    settings.set_many(values)


def report(p: Plan, scan: Scan) -> dict:
    return {
        **{k: v for k, v in asdict(p).items() if v not in ("", (), False)},
        "requiere_admin": p.needs_admin,
        "admin": scan.admin,
        "impresoras": [asdict(x) for x in scan.printers],
        "usb": [asdict(x) for x in scan.usb],
        "com": [asdict(x) for x in scan.serial],
    }
