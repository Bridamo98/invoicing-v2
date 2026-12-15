from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from gcc.context import AppContext  # noqa: E402
from gcc.services.setup import BranchSetup, new_branch  # noqa: E402

V1_SCHEMA = """
CREATE TABLE Clients (phone INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE Bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT, phone INTEGER, total_articles INTEGER, total INTEGER,
    deposit INTEGER, deposit_for_cancelation INTEGER, balance INTEGER, state TEXT DEFAULT 'Sin entregar',
    generation_date TEXT, cancelation_date TEXT);
CREATE TABLE Articles (
    id INTEGER PRIMARY KEY, bill_code INTEGER REFERENCES Bills(id) ON DELETE CASCADE, number INTEGER,
    service TEXT, description TEXT, total_value INTEGER, state TEXT DEFAULT 'NE');
"""


class Clock:
    def __init__(self, start: datetime):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw) -> None:
        self.now += timedelta(**kw)


@pytest.fixture
def clock() -> Clock:
    return Clock(datetime(2026, 12, 14, 9, 30, 0))


@pytest.fixture
def ctx(tmp_path: Path, clock: Clock):
    c = AppContext.open(tmp_path / "datos", clock=clock)
    yield c
    c.close()


@pytest.fixture
def ready(ctx, clock):
    """Sede configurada con prefijo S2 y PIN 1234."""
    new_branch(ctx.con, ctx.settings, BranchSetup(business_name="GC&C", branch_id=2, prefix="S2", pin="1234"),
               now=clock())
    return ctx


def make_v1_db(path: Path) -> Path:
    con = sqlite3.connect(path)
    con.executescript(V1_SCHEMA)
    con.executemany("INSERT INTO Clients VALUES (?, ?)", [
        (3001111111, "ANA PÉREZ"), (3002222222, "LUIS GÓMEZ"), (3003333333, None),
    ])
    bills = [
        # id, phone, total_articles, total, deposit, deposit_for_cancelation, balance, state, gen, canc
        (2110, 3001111111, 2, 30000, 10000, 10000, 20000, "Sin entregar", "28/08/2024 21:35", None),
        (2111, 3002222222, 1, 15000, 5000, 5000, 10000, "Entregado", "01/09/2024 10:00", "05/09/2024 16:20"),
        (2112, 3001111111, 3, 45000, 25000, 10000, 20000, "Entrega parcial", "02/09/2024 11:00", None),
        (2113, 3009999999, 1, 8000, 0, 0, 8000, "Sin entregar", "03/09/2024 12:00", None),
    ]
    con.executemany("INSERT INTO Bills VALUES (?,?,?,?,?,?,?,?,?,?)", bills)
    arts = [
        (1, 2110, 1, "Lavado", "Chaqueta", 20000, "NE"),
        (2, 2110, 1, "Tintura", "Bota", 10000, "NE"),
        (3, 2111, 1, "Lavado", "Sofá", 15000, "E"),
        (4, 2112, 1, "Lavado", "Cojín", 15000, "E"),
        (5, 2112, 2, "Arreglo", "Ruedo", 30000, "NE"),
        (6, 2113, 1, "Lavado", "Tapete", 8000, "NE"),
    ]
    con.executemany("INSERT INTO Articles VALUES (?,?,?,?,?,?,?)", arts)
    con.commit()
    con.close()
    return path


@pytest.fixture
def v1_db(tmp_path: Path) -> Path:
    return make_v1_db(tmp_path / "migration_test.db")
