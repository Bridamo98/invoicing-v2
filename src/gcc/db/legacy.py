"""Importador de la base de la v1 (tablas Clients/Bills/Articles, fechas dd/mm/aaaa, estados en texto).

Lee la base vieja en solo lectura, convierte todo y valida conteos y sumas: si algo no cuadra no
se guarda nada (rollback). La numeración de facturas continúa donde quedó la v1.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from gcc.core import dates, money
from gcc.db.connection import table_names, transaction

V1_TABLES = {"Clients", "Bills", "Articles"}
V2_TABLES = {"clients", "bills", "bill_items", "payments", "settings"}
STATUS_MAP = {"Sin entregar": "PENDING", "Entrega parcial": "PARTIAL", "Entregado": "DELIVERED"}
NO_NAME = "SIN NOMBRE"
NO_PHONE = "0"


class ImportFailed(Exception):
    pass


@dataclass
class ImportReport:
    clients: int = 0
    clients_missing_created: int = 0
    bills: int = 0
    items: int = 0
    payments: int = 0
    total_billed: int = 0
    total_paid: int = 0
    pending_balance: int = 0
    next_number: int = 1
    by_status: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    backup: str = ""  # respaldo de la base recién migrada (respaldos/eventos/…-tras-migrar-v1.db)

    def summary(self) -> str:
        lines = [
            f"Clientes: {self.clients} (creados por faltar: {self.clients_missing_created})",
            f"Facturas: {self.bills} — " + ", ".join(f"{k}: {v}" for k, v in sorted(self.by_status.items())),
            f"Artículos: {self.items}",
            f"Total facturado: {money.fmt(self.total_billed)}",
            f"Total pagado: {money.fmt(self.total_paid)}",
            f"Saldo pendiente por cobrar: {money.fmt(self.pending_balance)}",
            f"Siguiente factura: {self.next_number}",
        ]
        if self.warnings:
            lines.append(f"Advertencias: {len(self.warnings)}")
        if self.backup:
            lines.append(f"Respaldo de este punto (para volver aquí con «Restaurar respaldo»): {self.backup}")
        return "\n".join(lines)


def _open_ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    return con


def detect(path: Path) -> str:
    """'v1', 'v2' o 'desconocida'."""
    try:
        con = _open_ro(path)
        try:
            names = table_names(con)
            version = con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return "desconocida"
    if V1_TABLES <= names:
        return "v1"
    if V2_TABLES <= names and version >= 1:
        return "v2"
    return "desconocida"


def _amount(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    return money.parse(str(value))


def _phone(value: object) -> str:
    if value is None:
        return NO_PHONE
    if isinstance(value, float):
        value = int(value)
    text = str(value).strip()
    return text or NO_PHONE


def _client_id(con: sqlite3.Connection, phone: str, name: str, created: str) -> tuple[int, bool]:
    row = con.execute("SELECT id FROM clients WHERE phone = ?", (phone,)).fetchone()
    if row:
        return row[0], False
    cur = con.execute(
        "INSERT INTO clients(phone, name, created_at) VALUES(?, ?, ?)", (phone, name or NO_NAME, created)
    )
    return int(cur.lastrowid), True


def import_v1(con: sqlite3.Connection, path: Path, now: datetime) -> ImportReport:
    if detect(path) != "v1":
        raise ImportFailed("El archivo no es una base de datos de la versión anterior (v1).")
    if con.execute("SELECT count(*) FROM bills").fetchone()[0] or con.execute(
        "SELECT count(*) FROM clients"
    ).fetchone()[0]:
        raise ImportFailed("La base actual ya tiene datos; la migración solo se hace sobre una base vacía.")

    src = _open_ro(path)
    try:
        old_clients = src.execute("SELECT phone, name FROM Clients").fetchall()
        old_bills = src.execute(
            "SELECT id, phone, total, deposit, balance, state, generation_date, cancelation_date "
            "FROM Bills ORDER BY id"
        ).fetchall()
        old_items = src.execute(
            "SELECT id, bill_code, number, service, description, total_value, state FROM Articles ORDER BY id"
        ).fetchall()
        seq_row = None
        if "sqlite_sequence" in table_names(src):
            seq_row = src.execute("SELECT seq FROM sqlite_sequence WHERE name = 'Bills'").fetchone()
    finally:
        src.close()

    rep = ImportReport()
    stamp = dates.to_db(now)
    items_by_bill: dict[int, list] = {}
    for it in old_items:
        items_by_bill.setdefault(it[1], []).append(it)
    bill_ids = {b[0] for b in old_bills}
    orphans = [it for it in old_items if it[1] not in bill_ids]
    for it in orphans:
        rep.warnings.append(f"Artículo {it[0]} sin factura {it[1]}: se omite")

    with transaction(con):
        for phone, name in old_clients:
            ph = _phone(phone)
            nm = (name or "").strip() or NO_NAME
            con.execute(
                "INSERT INTO clients(phone, name, created_at) VALUES(?, ?, NULL) ON CONFLICT(phone) DO NOTHING",
                (ph, nm),
            )
        for bid, phone, total, deposit, balance, state, gen, canc in old_bills:
            total, deposit, balance = _amount(total), _amount(deposit), _amount(balance)
            created_dt = dates.parse_legacy(gen)
            if created_dt is None:
                rep.warnings.append(f"Factura {bid}: fecha '{gen}' ilegible, se usa la fecha de migración")
                created_dt = now
            created = dates.to_db(created_dt)
            status = STATUS_MAP.get((state or "").strip())
            if status is None:
                status = "DELIVERED" if canc else "PENDING"
                rep.warnings.append(f"Factura {bid}: estado '{state}' desconocido, se toma como {status}")
            delivered_dt = dates.parse_legacy(canc)
            if status == "DELIVERED" and delivered_dt is None:
                delivered_dt = created_dt
                rep.warnings.append(f"Factura {bid}: entregada sin fecha de entrega, se usa la de creación")
            delivered = dates.to_db(delivered_dt) if delivered_dt else None

            cid, created_client = _client_id(con, _phone(phone), NO_NAME, created)
            if created_client:
                rep.clients_missing_created += 1
                rep.warnings.append(f"Factura {bid}: el teléfono {_phone(phone)} no existía, se crea '{NO_NAME}'")

            if deposit > total:
                rep.warnings.append(f"Factura {bid}: abono {deposit} mayor al total {total}")
            if status != "DELIVERED" and total - deposit != balance:
                rep.warnings.append(
                    f"Factura {bid}: saldo v1 {balance} no cuadra con total-abono {total - deposit}; "
                    "se usa total-abono"
                )
            con.execute(
                "INSERT INTO bills(id, client_id, total, status, created_at, delivered_at) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (bid, cid, total, status, created, delivered if status == "DELIVERED" else None),
            )
            paid = 0
            if deposit > 0:
                con.execute(
                    "INSERT INTO payments(bill_id, amount, kind, created_at) VALUES(?, ?, 'DEPOSIT', ?)",
                    (bid, deposit, created),
                )
                rep.payments += 1
                paid += deposit
            if status == "DELIVERED" and total - deposit > 0:
                con.execute(
                    "INSERT INTO payments(bill_id, amount, kind, created_at) VALUES(?, ?, 'BALANCE', ?)",
                    (bid, total - deposit, delivered),
                )
                rep.payments += 1
                paid += total - deposit

            for _iid, _b, number, service, description, value, istate in items_by_bill.get(bid, []):
                qty = _amount(number)
                if qty <= 0:
                    rep.warnings.append(f"Factura {bid}: artículo con cantidad {number}, se usa 1")
                    qty = 1
                item_delivered = None
                if status == "DELIVERED" or (istate or "").strip().upper() == "E":
                    item_delivered = delivered or (dates.to_db(delivered_dt) if delivered_dt else created)
                con.execute(
                    "INSERT INTO bill_items(bill_id, qty, service, description, value, delivered_at) "
                    "VALUES(?, ?, ?, ?, ?, ?)",
                    (bid, qty, (service or "").strip() or "Lavado", (description or "").strip(),
                     max(0, _amount(value)), item_delivered),
                )
                rep.items += 1

            rep.bills += 1
            rep.total_billed += total
            rep.total_paid += paid
            if status != "DELIVERED":
                rep.pending_balance += max(0, total - paid)
            rep.by_status[status] = rep.by_status.get(status, 0) + 1

        last = max([seq_row[0] if seq_row else 0, *(b[0] for b in old_bills)] or [0])
        if last:
            set_next_number(con, last + 1)
        rep.next_number = last + 1 if last else 1
        rep.clients = con.execute("SELECT count(*) FROM clients").fetchone()[0]

        # Validación: si no cuadra, se lanza la excepción y transaction() hace rollback.
        n_bills, s_total = con.execute("SELECT count(*), coalesce(sum(total), 0) FROM bills").fetchone()
        n_items = con.execute("SELECT count(*) FROM bill_items").fetchone()[0]
        expected_total = sum(_amount(b[2]) for b in old_bills)
        if n_bills != len(old_bills) or s_total != expected_total:
            raise ImportFailed(
                f"Validación fallida: facturas {n_bills}/{len(old_bills)}, total {s_total}/{expected_total}"
            )
        if n_items != len(old_items) - len(orphans):
            raise ImportFailed(f"Validación fallida: artículos {n_items}/{len(old_items) - len(orphans)}")
        if rep.clients < len({_phone(c[0]) for c in old_clients}):
            raise ImportFailed("Validación fallida: faltan clientes")
        con.execute(
            "INSERT INTO audit_log(at, action, detail) VALUES(?, 'IMPORT_V1', ?)",
            (stamp, f"{path.name}: {rep.bills} facturas, {rep.clients} clientes, {len(rep.warnings)} advertencias"),
        )
    return rep


def import_clients(con: sqlite3.Connection, path: Path) -> int:
    """Copia solo los clientes (de una base v1 o v2) a esta sede. Devuelve cuántos se agregaron."""
    kind = detect(path)
    if kind == "desconocida":
        raise ImportFailed("El archivo no es una base de datos de GC&C.")
    src = _open_ro(path)
    try:
        rows = src.execute(
            "SELECT phone, name FROM Clients" if kind == "v1" else "SELECT phone, name FROM clients"
        ).fetchall()
    finally:
        src.close()
    before = con.execute("SELECT count(*) FROM clients").fetchone()[0]
    with transaction(con):
        for phone, name in rows:
            con.execute(
                "INSERT INTO clients(phone, name, created_at) VALUES(?, ?, NULL) ON CONFLICT(phone) DO NOTHING",
                (_phone(phone), (name or "").strip() or NO_NAME),
            )
    return con.execute("SELECT count(*) FROM clients").fetchone()[0] - before


def set_next_number(con: sqlite3.Connection, next_number: int) -> None:
    """Fija el próximo consecutivo de factura (sqlite_sequence). Debe llamarse dentro de una transacción."""
    if next_number < 1:
        raise ValueError("El consecutivo debe ser mayor que cero")
    current_max = con.execute("SELECT coalesce(max(id), 0) FROM bills").fetchone()[0]
    if next_number <= current_max:
        raise ValueError(f"El consecutivo debe ser mayor que la última factura ({current_max})")
    updated = con.execute(
        "UPDATE sqlite_sequence SET seq = ? WHERE name = 'bills'", (next_number - 1,)
    ).rowcount
    if not updated:
        con.execute("INSERT INTO sqlite_sequence(name, seq) VALUES('bills', ?)", (next_number - 1,))
