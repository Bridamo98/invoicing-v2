"""Arranque compartido por la ventana y la línea de comandos: abre la base, migra, aplica config remota."""

from __future__ import annotations

import logging
import logging.handlers
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from gcc import __version__
from gcc.db import backup
from gcc.db.connection import connect
from gcc.db.migrations import migrate
from gcc.db.settings import Settings, apply_incoming
from gcc.paths import DataPaths, default_data_dir
from gcc.services.billing import Billing

log = logging.getLogger(__name__)


def setup_logging(logs_dir: Path, level: int = logging.INFO) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    target = str((logs_dir / "gcc.log").resolve())
    for h in [h for h in root.handlers if getattr(h, "_gcc", False)]:
        if getattr(h, "baseFilename", "") == target:
            return
        root.removeHandler(h)  # otra carpeta de datos en el mismo proceso: el log la sigue
        h.close()
    handler = logging.handlers.RotatingFileHandler(
        logs_dir / "gcc.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler._gcc = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)


@dataclass
class AppContext:
    paths: DataPaths
    con: sqlite3.Connection
    settings: Settings
    billing: Billing
    clock: Callable[[], datetime] = datetime.now
    notes: list[str] = field(default_factory=list)

    @classmethod
    def open(cls, root: Path | None = None, clock: Callable[[], datetime] = datetime.now) -> AppContext:
        paths = DataPaths(root or default_data_dir()).ensure()
        con = connect(paths.db)
        try:
            applied = migrate(con, backup=lambda label: backup.labeled_backup(con, paths.backups, label))
            settings = Settings(con)
            notes = [f"Base actualizada al esquema {v}" for v in applied]
            for f in apply_incoming(settings, paths.incoming_config, paths.applied_config):
                notes.append(f"Configuración remota aplicada: {f.name}")
        except Exception:
            con.close()
            raise
        log.info("GC&C %s abierto con datos en %s", __version__, paths.root)
        return cls(paths, con, settings, Billing(con, settings, clock), clock, notes)

    def reopen(self) -> None:
        self.con.close()
        fresh = AppContext.open(self.paths.root, self.clock)
        self.con, self.settings, self.billing = fresh.con, fresh.settings, fresh.billing
        self.notes += fresh.notes

    def restore(self, candidate: Path) -> Path | None:
        """Reemplaza la base por un respaldo v2 y la vuelve a abrir. Devuelve dónde quedó la anterior."""
        from gcc.services.setup import restore_v2

        self.con.close()
        try:
            saved = restore_v2(self.paths, candidate, self.clock())
        finally:
            self.reopen()
        return saved

    def close(self) -> None:
        try:
            self.con.execute("PRAGMA optimize")
        finally:
            self.con.close()

    def periodic_backup(self) -> list[Path]:
        made = backup.periodic_backup(
            self.con,
            self.paths.backups,
            self.clock().date(),
            self.settings.get_int("backup.keep_daily", 14),
            self.settings.get_int("backup.keep_monthly", 12),
        )
        extra = self.settings.get("backup.extra_dir").strip()
        if made and extra:
            # Copia "más reciente" para Syncthing/USB: el dueño la recibe y puede consolidar sedes.
            try:
                target = Path(extra) / f"gcc-sede{self.settings.get('branch.id')}.db"
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(made[0], target)
            except OSError:
                log.exception("No se pudo copiar el respaldo a %s", extra)
        return made

    @property
    def printer(self):
        from gcc.printing.printer import ReceiptPrinter

        return ReceiptPrinter(self.settings, self.paths, self.clock)
