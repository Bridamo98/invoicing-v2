"""Migraciones numeradas (sql/NNNN_nombre.sql) controladas con PRAGMA user_version.

Cada migración corre en una transacción y, si la base ya tenía datos, se respalda antes.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from gcc.db.connection import user_version

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent / "sql"


def available() -> list[tuple[int, Path]]:
    found = []
    for f in MIGRATIONS_DIR.glob("*.sql"):
        found.append((int(f.stem.split("_")[0]), f))
    return sorted(found)


def latest_version() -> int:
    items = available()
    return items[-1][0] if items else 0


def pending(con: sqlite3.Connection) -> list[int]:
    current = user_version(con)
    return [v for v, _ in available() if v > current]


def migrate(con: sqlite3.Connection, backup: Callable[[str], object] | None = None) -> list[int]:
    """Aplica lo pendiente. `backup(etiqueta)` se llama antes de tocar una base que ya tenía esquema."""
    current = user_version(con)
    if current > latest_version():
        raise RuntimeError(
            f"La base de datos es de una versión más nueva del programa (esquema {current}); "
            "actualice el programa antes de abrirla."
        )
    applied = []
    for version, path in available():
        if version <= current:
            continue
        if current > 0 and backup is not None:
            backup(f"antes-v{version}")
        sql = path.read_text(encoding="utf-8")
        try:
            con.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;")
        except Exception:
            if con.in_transaction:
                con.execute("ROLLBACK")
            log.exception("Falló la migración %s", path.name)
            raise
        log.info("Migración aplicada: %s", path.name)
        current = version
        applied.append(version)
    return applied
