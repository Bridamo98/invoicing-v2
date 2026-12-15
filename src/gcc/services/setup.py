"""Inicialización de una sede: nueva, migrada desde la v1 o restaurada desde un respaldo de la v2."""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from gcc.core import dates
from gcc.db import backup, legacy
from gcc.db.connection import connect, transaction
from gcc.db.migrations import latest_version
from gcc.db.settings import Settings
from gcc.paths import DataPaths
from gcc.services.security import hash_pin

log = logging.getLogger(__name__)


class SetupError(Exception):
    pass


@dataclass
class BranchSetup:
    business_name: str
    branch_id: int = 1
    branch_name: str = ""
    prefix: str = ""
    pin: str = ""
    business: dict[str, str] = field(default_factory=dict)  # subtitle, nit, address, phone
    ticket: dict[str, str] = field(default_factory=dict)  # footer, conditions, copies
    printer: dict[str, str] = field(default_factory=dict)  # mode, name, width_dots, columns, host, port

    def to_settings(self) -> dict[str, str]:
        if not self.business_name.strip():
            raise SetupError("Ingrese el nombre del negocio")
        if self.branch_id < 1:
            raise SetupError("El número de sede debe ser mayor que cero")
        values = {
            "business.name": self.business_name.strip(),
            "branch.id": str(self.branch_id),
            "branch.name": self.branch_name.strip() or f"Sede {self.branch_id}",
            "branch.prefix": self.prefix.strip().upper(),
        }
        values.update({f"business.{k}": v for k, v in self.business.items()})
        values.update({f"ticket.{k}": v for k, v in self.ticket.items()})
        values.update({f"printer.{k}": v for k, v in self.printer.items()})
        if self.pin:
            values["admin.pin_hash"] = hash_pin(self.pin)
        return values


def _finish(con: sqlite3.Connection, settings: Settings, values: dict[str, str], action: str, now: datetime,
            next_number: int | None = None) -> None:
    with transaction(con):
        if next_number is not None and next_number > 1:
            legacy.set_next_number(con, next_number)
        settings.set_many({**values, "setup.completed": "1"}, in_transaction=True)
        con.execute(
            "INSERT INTO audit_log(at, action, detail) VALUES(?, ?, ?)",
            (dates.to_db(now), action, f"sede={values.get('branch.id')} {values.get('branch.name')}"),
        )


def new_branch(
    con: sqlite3.Connection,
    settings: Settings,
    cfg: BranchSetup,
    *,
    next_number: int | None = None,
    clients_from: Path | None = None,
    now: datetime | None = None,
) -> int:
    """Sede nueva con base vacía. Opcional: consecutivo inicial y copiar solo los clientes de otra base.
    Devuelve cuántos clientes se copiaron."""
    now = now or datetime.now()
    if con.execute("SELECT count(*) FROM bills").fetchone()[0]:
        raise SetupError("Esta base ya tiene facturas; no es una sede nueva")
    values = cfg.to_settings()
    copied = legacy.import_clients(con, clients_from) if clients_from else 0
    _finish(con, settings, values, "SETUP_NEW", now, next_number)
    return copied


def migrate_v1(
    con: sqlite3.Connection,
    settings: Settings,
    cfg: BranchSetup,
    legacy_path: Path,
    paths: DataPaths,
    now: datetime | None = None,
) -> legacy.ImportReport:
    """Copia la base vieja a respaldos (queda intacta como archivo histórico) e importa desde la copia.
    Al terminar guarda un respaldo de la base recién migrada (respaldos/eventos/…-tras-migrar-v1.db): restaurarlo
    deja la sede como recién importada, con su configuración, sin repetir la migración."""
    now = now or datetime.now()
    values = cfg.to_settings()
    if legacy.detect(legacy_path) != "v1":
        raise SetupError("El archivo elegido no es una base de datos de la versión anterior")
    archive = paths.backups / "v1-original" / f"{now:%Y%m%d-%H%M%S}-{legacy_path.name}"
    archive.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(legacy_path, archive)
    report = legacy.import_v1(con, archive, now)
    _finish(con, settings, values, "SETUP_MIGRATE_V1", now)
    try:
        report.backup = str(backup.labeled_backup(con, paths.backups, "tras-migrar-v1", now))
    except OSError as e:  # la migración ya quedó guardada: sin respaldo se avisa, pero no se deshace
        log.exception("No se pudo guardar el respaldo tras la migración")
        report.warnings.append(f"No se pudo guardar el respaldo de la base recién migrada: {e}")
    log.info("Migración v1 completa: %s", report.summary().replace("\n", " | "))
    return report


def restore_v2(paths: DataPaths, candidate: Path, now: datetime | None = None) -> Path | None:
    """Reemplaza gcc.db por un respaldo de la v2. La conexión principal DEBE estar cerrada.
    La base actual se guarda antes en respaldos/eventos. Devuelve la ruta de ese respaldo."""
    now = now or datetime.now()
    ok, msg = backup.check_db(candidate)
    if not ok:
        raise SetupError(f"El respaldo está dañado: {msg}")
    if legacy.detect(candidate) != "v2":
        raise SetupError("El archivo no es una base de datos de esta versión (use 'Migrar desde la v1')")
    probe = connect(candidate, readonly=True)
    try:
        version = probe.execute("PRAGMA user_version").fetchone()[0]
    finally:
        probe.close()
    if version > latest_version():
        raise SetupError("El respaldo es de una versión más nueva del programa; actualice primero")

    saved = None
    if paths.db.exists():
        current = connect(paths.db)
        try:
            saved = backup.labeled_backup(current, paths.backups, "antes-de-restaurar", now)
        finally:
            current.close()
    for suffix in ("-wal", "-shm"):
        extra = Path(str(paths.db) + suffix)
        if extra.exists():
            extra.unlink()
    tmp = paths.db.with_name("gcc.db.restaurando")
    shutil.copy2(candidate, tmp)
    os.replace(tmp, paths.db)
    log.info("Base restaurada desde %s (anterior guardada en %s)", candidate, saved)
    return saved
