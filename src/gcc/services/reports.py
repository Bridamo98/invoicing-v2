"""Reportes. La caja sale del libro de pagos (fecha del pago), no de las facturas: un día cerrado no cambia."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from gcc.core import dates
from gcc.db.connection import connect


@dataclass
class PeriodReport:
    start: date
    end: date  # exclusivo
    branch: str = ""
    bills_count: int = 0
    bills_total: int = 0
    items_received: int = 0
    voided_count: int = 0
    deposits: int = 0
    balances: int = 0
    refunds: int = 0
    items_delivered: int = 0
    bills: list[tuple] = field(default_factory=list)

    @property
    def cash_total(self) -> int:
        return self.deposits + self.balances + self.refunds

    @property
    def label(self) -> str:
        last = self.end - timedelta(days=1)
        if last == self.start:
            return dates.show_date(self.start)
        return f"{dates.show_date(self.start)} a {dates.show_date(last)}"

    def add(self, other: PeriodReport) -> None:
        for name in (
            "bills_count", "bills_total", "items_received", "voided_count",
            "deposits", "balances", "refunds", "items_delivered",
        ):
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass
class CurrentState:
    pending_bills: int = 0
    pending_items: int = 0
    receivable: int = 0
    unclaimed_bills: int = 0
    unclaimed_days: int = 30


def period(con: sqlite3.Connection, rng: tuple[date, date], *, with_bills: bool = True) -> PeriodReport:
    start, end = dates.range_to_db(rng)
    rep = PeriodReport(start=rng[0], end=rng[1])
    row = con.execute(
        "SELECT count(*), coalesce(sum(total), 0) FROM bills "
        "WHERE created_at >= ? AND created_at < ? AND status <> 'VOID'",
        (start, end),
    ).fetchone()
    rep.bills_count, rep.bills_total = row[0], row[1]
    rep.items_received = con.execute(
        "SELECT coalesce(sum(i.qty), 0) FROM bill_items i JOIN bills b ON b.id = i.bill_id "
        "WHERE b.created_at >= ? AND b.created_at < ? AND b.status <> 'VOID'",
        (start, end),
    ).fetchone()[0]
    rep.voided_count = con.execute(
        "SELECT count(*) FROM bills WHERE voided_at >= ? AND voided_at < ?", (start, end)
    ).fetchone()[0]
    for kind, amount in con.execute(
        "SELECT kind, coalesce(sum(amount), 0) FROM payments WHERE created_at >= ? AND created_at < ? "
        "GROUP BY kind",
        (start, end),
    ):
        if kind == "DEPOSIT":
            rep.deposits = amount
        elif kind == "BALANCE":
            rep.balances = amount
        elif kind == "REFUND":
            rep.refunds = amount
    rep.items_delivered = con.execute(
        "SELECT coalesce(sum(qty), 0) FROM bill_items WHERE delivered_at >= ? AND delivered_at < ?",
        (start, end),
    ).fetchone()[0]
    if with_bills:
        rep.bills = [
            tuple(r)
            for r in con.execute(
                "SELECT b.id, b.created_at, c.name, b.total, b.status FROM bills b "
                "JOIN clients c ON c.id = b.client_id WHERE b.created_at >= ? AND b.created_at < ? "
                "ORDER BY b.id",
                (start, end),
            )
        ]
    return rep


def current_state(con: sqlite3.Connection, today: date, unclaimed_days: int = 30) -> CurrentState:
    st = CurrentState(unclaimed_days=unclaimed_days)
    row = con.execute(
        "SELECT count(*), coalesce(sum(b.total - coalesce((SELECT sum(amount) FROM payments p "
        "WHERE p.bill_id = b.id AND p.kind <> 'REFUND'), 0)), 0) "
        "FROM bills b WHERE b.status IN ('PENDING', 'PARTIAL')"
    ).fetchone()
    st.pending_bills, st.receivable = row[0], row[1]
    st.pending_items = con.execute(
        "SELECT coalesce(sum(i.qty), 0) FROM bill_items i JOIN bills b ON b.id = i.bill_id "
        "WHERE b.status IN ('PENDING', 'PARTIAL') AND i.delivered_at IS NULL"
    ).fetchone()[0]
    limit = f"{(today - timedelta(days=unclaimed_days)).isoformat()} 00:00:00"
    st.unclaimed_bills = con.execute(
        "SELECT count(*) FROM bills WHERE status IN ('PENDING', 'PARTIAL') AND created_at < ?", (limit,)
    ).fetchone()[0]
    return st


def unclaimed(con: sqlite3.Connection, today: date, days: int) -> list[sqlite3.Row]:
    limit = f"{(today - timedelta(days=days)).isoformat()} 00:00:00"
    return con.execute(
        "SELECT b.id, b.created_at, c.phone, c.name, b.total FROM bills b JOIN clients c ON c.id = b.client_id "
        "WHERE b.status IN ('PENDING', 'PARTIAL') AND b.created_at < ? ORDER BY b.created_at",
        (limit,),
    ).fetchall()


def consolidated(paths: list[Path], rng: tuple[date, date]) -> tuple[PeriodReport, list[PeriodReport]]:
    """Suma varias sedes (copias de gcc.db que llegan por Syncthing o USB). Solo lectura."""
    total = PeriodReport(start=rng[0], end=rng[1], branch="TODAS")
    parts = []
    for p in paths:
        con = connect(p, readonly=True)
        try:
            rep = period(con, rng, with_bills=False)
            name = con.execute(
                "SELECT value FROM settings WHERE key IN ('branch.name', 'branch.id') ORDER BY key DESC"
            ).fetchall()
            rep.branch = next((r[0] for r in name if r[0]), p.stem)
        finally:
            con.close()
        parts.append(rep)
        total.add(rep)
    return total, parts
