"""Configuración guardada dentro de gcc.db (tabla settings) y leída en cada impresión.

Exportable/importable como archivo .gccconfig (JSON) para replicar una sede o configurarla a distancia.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from gcc.db.connection import transaction

# Canal oficial: GitHub Releases del repo público. Sin internet la consulta falla en silencio (~3 s).
DEFAULT_UPDATE_URL = "https://github.com/Bridamo98/invoicing-v2/releases/latest/download/latest.json"

DEFAULTS: dict[str, str] = {
    "business.name": "",
    "business.subtitle": "",
    "business.nit": "",
    "business.address": "",
    "business.phone": "",
    "ticket.footer": "Gracias por su confianza",
    "ticket.conditions": "",
    "ticket.copies": "2",
    "printer.mode": "file",
    "printer.name": "",
    "printer.width_dots": "576",
    "printer.columns": "48",
    "printer.host": "",
    "printer.port": "9100",
    "branch.id": "1",
    "branch.name": "",
    "branch.prefix": "",
    "admin.pin_hash": "",
    "backup.keep_daily": "14",
    "backup.keep_monthly": "12",
    "backup.extra_dir": "",
    "reports.unclaimed_days": "30",
    "update.url": DEFAULT_UPDATE_URL,
    "setup.completed": "0",
}

PRINTER_MODES = {
    "image": "Imagen ESC/POS (recomendado)",
    "text": "Texto ESC/POS (impresoras lentas)",
    "driver": "Driver de Windows",
    "network": "Imagen ESC/POS por red (IP)",
    "file": "Archivo (sin impresora, pruebas)",
}

# Nunca viajan en un .gccconfig salvo que se pida expresamente.
PRIVATE_KEYS = {"admin.pin_hash", "setup.completed"}
BRANCH_KEYS = {"branch.id", "branch.name", "branch.prefix"}
CONFIG_FORMAT = "gcc-config"


class Settings:
    def __init__(self, con: sqlite3.Connection):
        self.con = con

    def all(self) -> dict[str, str]:
        values = dict(DEFAULTS)
        for row in self.con.execute("SELECT key, value FROM settings"):
            values[row[0]] = row[1]
        return values

    def get(self, key: str, default: str | None = None) -> str:
        row = self.con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is not None:
            return row[0]
        if default is not None:
            return default
        return DEFAULTS.get(key, "")

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(self.get(key))
        except (TypeError, ValueError):
            return default

    def set_many(self, values: dict[str, object], *, in_transaction: bool = False) -> None:
        def write() -> None:
            for k, v in values.items():
                self.con.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, "" if v is None else str(v)),
                )

        if in_transaction:
            write()
        else:
            with transaction(self.con):
                write()

    def set(self, key: str, value: object) -> None:
        self.set_many({key: value})

    @property
    def configured(self) -> bool:
        return self.get("setup.completed") == "1"

    # --- assets (logo) ---
    def get_asset(self, name: str) -> bytes | None:
        row = self.con.execute("SELECT data FROM assets WHERE name = ?", (name,)).fetchone()
        return bytes(row[0]) if row else None

    def set_asset(self, name: str, data: bytes | None) -> None:
        with transaction(self.con):
            if data is None:
                self.con.execute("DELETE FROM assets WHERE name = ?", (name,))
            else:
                self.con.execute(
                    "INSERT INTO assets(name, data) VALUES(?, ?) "
                    "ON CONFLICT(name) DO UPDATE SET data = excluded.data",
                    (name, data),
                )

    # --- .gccconfig ---
    def export_dict(self, *, include_branch: bool = True, include_logo: bool = True) -> dict:
        values = {k: v for k, v in self.all().items() if k not in PRIVATE_KEYS}
        if not include_branch:
            values = {k: v for k, v in values.items() if k not in BRANCH_KEYS}
        data: dict = {"format": CONFIG_FORMAT, "version": 1, "settings": values}
        logo = self.get_asset("logo") if include_logo else None
        if logo:
            data["logo_hex"] = logo.hex()
        services = [
            {"name": r[0], "default_price": r[1], "active": r[2]}
            for r in self.con.execute("SELECT name, default_price, active FROM services ORDER BY id")
        ]
        data["services"] = services
        return data

    def export_file(self, path: Path, **kw) -> None:
        path.write_text(json.dumps(self.export_dict(**kw), ensure_ascii=False, indent=2), encoding="utf-8")

    def apply_dict(self, data: dict, *, allow_branch: bool = True) -> list[str]:
        if data.get("format") != CONFIG_FORMAT:
            raise ValueError("El archivo no es una configuración de GC&C (.gccconfig)")
        incoming = {str(k): str(v) for k, v in (data.get("settings") or {}).items()}
        changed = []
        values = {}
        for k, v in incoming.items():
            if k in PRIVATE_KEYS or k not in DEFAULTS:
                continue
            if k in BRANCH_KEYS and not allow_branch:
                continue
            values[k] = v
            changed.append(k)
        with transaction(self.con):
            self.set_many(values, in_transaction=True)
            if "logo_hex" in data:
                self.con.execute(
                    "INSERT INTO assets(name, data) VALUES('logo', ?) "
                    "ON CONFLICT(name) DO UPDATE SET data = excluded.data",
                    (bytes.fromhex(data["logo_hex"]),),
                )
                changed.append("logo")
            for svc in data.get("services") or []:
                self.con.execute(
                    "INSERT INTO services(name, default_price, active) VALUES(?, ?, ?) "
                    "ON CONFLICT(name) DO UPDATE SET default_price = excluded.default_price, "
                    "active = excluded.active",
                    (svc["name"], svc.get("default_price"), int(svc.get("active", 1))),
                )
        return changed

    def import_file(self, path: Path, *, allow_branch: bool = True) -> list[str]:
        return self.apply_dict(json.loads(path.read_text(encoding="utf-8")), allow_branch=allow_branch)


def apply_incoming(settings: Settings, incoming_dir: Path, applied_dir: Path) -> list[Path]:
    """Configuración remota: los .gccconfig que lleguen a datos/config/entrante (p. ej. vía Syncthing)
    se aplican al abrir. Si traen "branch_id" solo se aplican a esa sede. Luego se mueven a aplicada/."""
    applied = []
    if not incoming_dir.exists():
        return applied
    my_branch = settings.get("branch.id")
    for f in sorted(incoming_dir.glob("*.gccconfig")):
        data = json.loads(f.read_text(encoding="utf-8"))
        target = data.get("branch_id")
        if target is not None and str(target) != my_branch:
            continue
        settings.apply_dict(data, allow_branch=False)
        applied_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(applied_dir / f.name))
        applied.append(f)
    return applied
