"""Respaldos con la API de respaldo de SQLite (consistentes aunque la base esté abierta)."""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

log = logging.getLogger(__name__)


def backup_to(con: sqlite3.Connection, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    out = sqlite3.connect(str(tmp))
    try:
        con.backup(out)
        out.execute("PRAGMA journal_mode = DELETE")
    finally:
        out.close()
    os.replace(tmp, dest)
    return dest


def labeled_backup(con: sqlite3.Connection, backups_dir: Path, label: str, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return backup_to(con, backups_dir / "eventos" / f"gcc-{stamp}-{label}.db")


def _prune(folder: Path, keep: int) -> None:
    files = sorted(folder.glob("gcc-*.db"))
    for old in files[: max(0, len(files) - keep)]:
        old.unlink()


def periodic_backup(
    con: sqlite3.Connection, backups_dir: Path, today: date, keep_daily: int = 14, keep_monthly: int = 12
) -> list[Path]:
    """Un respaldo por día y uno por mes; conserva los últimos N de cada uno."""
    made = []
    daily = backups_dir / "diarios" / f"gcc-{today.isoformat()}.db"
    if not daily.exists():
        made.append(backup_to(con, daily))
        _prune(daily.parent, keep_daily)
    monthly = backups_dir / "mensuales" / f"gcc-{today:%Y-%m}.db"
    if not monthly.exists():
        made.append(backup_to(con, monthly))
        _prune(monthly.parent, keep_monthly)
    return made


def check_db(path: Path) -> tuple[bool, str]:
    """Abre en solo lectura y corre integrity_check. Devuelve (ok, mensaje)."""
    if not path.exists():
        return False, "El archivo no existe"
    try:
        con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            result = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        return False, f"No es una base de datos válida: {e}"
    return result == "ok", result
