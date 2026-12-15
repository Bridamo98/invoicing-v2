"""Facturar, abonar, entregar (total o parcial), anular y consultar. Todo queda en el libro de pagos
y en la bitácora (audit_log); nada se borra."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from gcc.core import dates
from gcc.core.rules import (
    STATUS_LABELS,
    BillingError,
    DeliveryQuote,
    ItemInput,
    check_payment,
    delivery_quote,
    status_after_delivery,
    validate_items,
    validate_phone,
)
from gcc.db.connection import transaction
from gcc.db.settings import Settings


@dataclass
class Item:
    id: int
    qty: int
    service: str
    description: str
    value: int
    delivered_at: str | None


@dataclass
class Payment:
    id: int
    amount: int
    kind: str
    created_at: str


@dataclass
class Bill:
    id: int
    number: str
    client_id: int
    phone: str
    client_name: str
    total: int
    status: str
    created_at: str
    delivered_at: str | None
    voided_at: str | None
    void_reason: str | None
    items: list[Item] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)

    @property
    def paid(self) -> int:
        return sum(p.amount for p in self.payments if p.kind != "REFUND")

    @property
    def balance(self) -> int:
        return 0 if self.status == "VOID" else self.total - self.paid

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    @property
    def pending_items(self) -> list[Item]:
        return [i for i in self.items if i.delivered_at is None]

    @property
    def qty_total(self) -> int:
        return sum(i.qty for i in self.items)

    @property
    def delivered_value(self) -> int:
        return sum(i.value for i in self.items if i.delivered_at is not None)

    @property
    def credit(self) -> int:
        """Abono disponible: lo pagado que todavía no cubre prendas entregadas ('abono can.' en la v1)."""
        return 0 if self.status == "VOID" else max(self.paid - self.delivered_value, 0)

    def quote(self, item_ids: list[int]) -> DeliveryQuote:
        chosen = set(item_ids)
        value = sum(i.value for i in self.pending_items if i.id in chosen)
        return delivery_quote(value, self.paid, self.delivered_value, self.balance)


# Columnas de cada factura en listados: lo mismo que mostraba la tabla 'Filtrar facturas' de la v1
# (prendas, total, abonado, abono disponible, saldo, estado, fechas) pero calculado del libro de pagos.
BILL_ROWS = (
    "SELECT b.id, b.status, b.total, b.created_at, b.delivered_at, c.phone, c.name, "
    "coalesce((SELECT sum(amount) FROM payments p WHERE p.bill_id = b.id AND p.kind <> 'REFUND'), 0) AS paid, "
    "coalesce((SELECT sum(qty) FROM bill_items i WHERE i.bill_id = b.id), 0) AS qty, "
    "coalesce((SELECT sum(value) FROM bill_items i WHERE i.bill_id = b.id AND i.delivered_at IS NOT NULL), 0) "
    "AS delivered_value FROM bills b JOIN clients c ON c.id = b.client_id"
)



class Billing:
    def __init__(self, con: sqlite3.Connection, settings: Settings, clock: Callable[[], datetime] = datetime.now):
        self.con = con
        self.settings = settings
        self.clock = clock

    def _now(self) -> str:
        return dates.to_db(self.clock())

    def _audit(self, action: str, bill_id: int | None, detail: str = "") -> None:
        self.con.execute(
            "INSERT INTO audit_log(at, action, bill_id, detail) VALUES(?, ?, ?, ?)",
            (self._now(), action, bill_id, detail),
        )

    # --- numeración ---
    def number(self, bill_id: int) -> str:
        prefix = self.settings.get("branch.prefix").strip()
        return f"{prefix}-{bill_id}" if prefix else str(bill_id)

    @staticmethod
    def parse_number(text: str) -> int | None:
        """Acepta '2113', 'S2-2113', 's2 2113' o lo que entregue el lector de código de barras."""
        t = text.strip()
        if "-" in t:
            t = t.rsplit("-", 1)[1]
        digits = "".join(ch for ch in t if ch.isdigit())
        return int(digits) if digits else None

    # --- clientes ---
    def find_client(self, phone: str) -> sqlite3.Row | None:
        p = "".join(ch for ch in phone if ch.isdigit())
        if not p:
            return None
        return self.con.execute("SELECT id, phone, name FROM clients WHERE phone = ?", (p,)).fetchone()

    def name_conflict(self, phone: str, name: str) -> str | None:
        """Si el teléfono ya es de un cliente con otro nombre, devuelve ese nombre (la v1 lo rechazaba;
        aquí la interfaz pregunta si se actualiza el nombre)."""
        row = self.find_client(phone)
        new = name.strip().upper()
        if row and new and row["name"] != new:
            return row["name"]
        return None

    def search_clients(self, text: str = "", limit: int = 5000) -> list[sqlite3.Row]:
        like = f"%{text.strip()}%"
        return self.con.execute(
            "SELECT c.id, c.phone, c.name, count(b.id) AS bills, "
            "coalesce(sum(CASE WHEN b.status IN ('PENDING','PARTIAL') THEN 1 ELSE 0 END), 0) AS open_bills "
            "FROM clients c LEFT JOIN bills b ON b.client_id = c.id "
            "WHERE c.phone LIKE ? OR c.name LIKE ? GROUP BY c.id ORDER BY c.name LIMIT ?",
            (like, like, limit),
        ).fetchall()

    def update_client(self, client_id: int, phone: str, name: str) -> None:
        phone = validate_phone(phone)
        name = name.strip().upper()
        if not name:
            raise BillingError("Ingrese el nombre del cliente")
        other = self.con.execute(
            "SELECT id FROM clients WHERE phone = ? AND id <> ?", (phone, client_id)
        ).fetchone()
        if other:
            raise BillingError("Ya existe otro cliente con ese teléfono")
        with transaction(self.con):
            old = self.con.execute("SELECT phone, name FROM clients WHERE id = ?", (client_id,)).fetchone()
            if old is None:
                raise BillingError("El cliente no existe")
            self.con.execute("UPDATE clients SET phone = ?, name = ? WHERE id = ?", (phone, name, client_id))
            self._audit("CLIENT_EDIT", None, f"{old[0]} {old[1]} -> {phone} {name}")

    def _upsert_client(self, phone: str, name: str) -> int:
        row = self.con.execute("SELECT id, name FROM clients WHERE phone = ?", (phone,)).fetchone()
        if row:
            if name and name != row[1]:
                self.con.execute("UPDATE clients SET name = ? WHERE id = ?", (name, row[0]))
            return int(row[0])
        if not name:
            raise BillingError("Cliente nuevo: ingrese el nombre")
        cur = self.con.execute(
            "INSERT INTO clients(phone, name, created_at) VALUES(?, ?, ?)", (phone, name, self._now())
        )
        return int(cur.lastrowid)

    # --- servicios ---
    def services(self, include_inactive: bool = False) -> list[sqlite3.Row]:
        sql = "SELECT id, name, default_price, active FROM services"
        if not include_inactive:
            sql += " WHERE active = 1"
        return self.con.execute(sql + " ORDER BY id").fetchall()

    def save_service(self, name: str, default_price: int | None, active: bool = True) -> None:
        if not name.strip():
            raise BillingError("Ingrese el nombre del servicio")
        with transaction(self.con):
            self.con.execute(
                "INSERT INTO services(name, default_price, active) VALUES(?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET default_price = excluded.default_price, active = excluded.active",
                (name.strip(), default_price, int(active)),
            )

    # --- facturas ---
    def create_bill(self, phone: str, name: str, items: list[ItemInput], deposit: int = 0) -> int:
        phone = validate_phone(phone)
        name = name.strip().upper()
        total = validate_items(items)
        if deposit < 0:
            raise BillingError("El abono no puede ser negativo")
        if deposit > total:
            raise BillingError("El abono no puede ser mayor que el total")
        now = self._now()
        with transaction(self.con):
            client_id = self._upsert_client(phone, name)
            cur = self.con.execute(
                "INSERT INTO bills(client_id, total, status, created_at) VALUES(?, ?, 'PENDING', ?)",
                (client_id, total, now),
            )
            bill_id = int(cur.lastrowid)
            self.con.executemany(
                "INSERT INTO bill_items(bill_id, qty, service, description, value) VALUES(?, ?, ?, ?, ?)",
                [(bill_id, it.qty, it.service.strip(), it.description.strip(), it.value) for it in items],
            )
            if deposit:
                self.con.execute(
                    "INSERT INTO payments(bill_id, amount, kind, created_at) VALUES(?, ?, 'DEPOSIT', ?)",
                    (bill_id, deposit, now),
                )
            self._audit("CREATE", bill_id, f"total={total} abono={deposit}")
        return bill_id

    def get(self, bill_id: int) -> Bill | None:
        row = self.con.execute(
            "SELECT b.*, c.phone, c.name AS client_name FROM bills b JOIN clients c ON c.id = b.client_id "
            "WHERE b.id = ?",
            (bill_id,),
        ).fetchone()
        if row is None:
            return None
        bill = Bill(
            id=row["id"],
            number=self.number(row["id"]),
            client_id=row["client_id"],
            phone=row["phone"],
            client_name=row["client_name"],
            total=row["total"],
            status=row["status"],
            created_at=row["created_at"],
            delivered_at=row["delivered_at"],
            voided_at=row["voided_at"],
            void_reason=row["void_reason"],
        )
        bill.items = [
            Item(r["id"], r["qty"], r["service"], r["description"], r["value"], r["delivered_at"])
            for r in self.con.execute("SELECT * FROM bill_items WHERE bill_id = ? ORDER BY id", (bill_id,))
        ]
        bill.payments = [
            Payment(r["id"], r["amount"], r["kind"], r["created_at"])
            for r in self.con.execute("SELECT * FROM payments WHERE bill_id = ? ORDER BY id", (bill_id,))
        ]
        return bill

    def find(self, text: str) -> Bill | None:
        n = self.parse_number(text)
        return self.get(n) if n is not None else None

    def _require(self, bill_id: int) -> Bill:
        bill = self.get(bill_id)
        if bill is None:
            raise BillingError("La factura no existe")
        return bill

    def add_payment(self, bill_id: int, amount: int) -> None:
        bill = self._require(bill_id)
        if bill.status in ("VOID", "DELIVERED"):
            raise BillingError(f"No se puede abonar a una factura {bill.status_label.lower()}")
        check_payment(amount, bill.balance)
        with transaction(self.con):
            self.con.execute(
                "INSERT INTO payments(bill_id, amount, kind, created_at) VALUES(?, ?, 'DEPOSIT', ?)",
                (bill_id, amount, self._now()),
            )
            self._audit("PAYMENT", bill_id, f"abono={amount}")

    def deliver(self, bill_id: int, item_ids: list[int] | None, payment: int) -> str:
        """Entrega los artículos indicados (None = todos los pendientes) y registra el pago recibido.
        Para entregar lo último debe quedar saldada la factura. Devuelve el nuevo estado."""
        bill = self._require(bill_id)
        if bill.status in ("VOID", "DELIVERED"):
            raise BillingError(f"La factura ya está {bill.status_label.lower()}")
        pending = {i.id for i in bill.pending_items}
        chosen = pending if item_ids is None else set(item_ids)
        if not chosen:
            raise BillingError("Seleccione los artículos a entregar")
        if not chosen <= pending:
            raise BillingError("Hay artículos seleccionados que ya fueron entregados")
        check_payment(payment, bill.balance, allow_zero=True)
        delivered_after = len(bill.items) - len(pending) + len(chosen)
        status = status_after_delivery(len(bill.items), delivered_after)
        if status == "DELIVERED" and payment != bill.balance:
            raise BillingError(
                f"Para entregar todo debe pagarse el saldo completo ({bill.balance})"
            )
        now = self._now()
        with transaction(self.con):
            if payment:
                self.con.execute(
                    "INSERT INTO payments(bill_id, amount, kind, created_at) VALUES(?, ?, 'BALANCE', ?)",
                    (bill_id, payment, now),
                )
            self.con.executemany(
                "UPDATE bill_items SET delivered_at = ? WHERE id = ? AND bill_id = ?",
                [(now, iid, bill_id) for iid in sorted(chosen)],
            )
            self.con.execute(
                "UPDATE bills SET status = ?, delivered_at = ? WHERE id = ?",
                (status, now if status == "DELIVERED" else None, bill_id),
            )
            self._audit("DELIVER", bill_id, f"articulos={sorted(chosen)} pago={payment} estado={status}")
        return status

    def void(self, bill_id: int, reason: str) -> int:
        """Anula sin borrar. Si había pagos, registra la devolución con fecha de hoy. Devuelve lo devuelto."""
        bill = self._require(bill_id)
        if bill.status == "VOID":
            raise BillingError("La factura ya está anulada")
        if not reason.strip():
            raise BillingError("Indique el motivo de la anulación")
        refund = bill.paid
        now = self._now()
        with transaction(self.con):
            if refund:
                self.con.execute(
                    "INSERT INTO payments(bill_id, amount, kind, created_at) VALUES(?, ?, 'REFUND', ?)",
                    (bill_id, -refund, now),
                )
            self.con.execute(
                "UPDATE bills SET status = 'VOID', voided_at = ?, void_reason = ? WHERE id = ?",
                (now, reason.strip(), bill_id),
            )
            self._audit("VOID", bill_id, f"motivo={reason.strip()} devolucion={refund}")
        return refund

    @staticmethod
    def _bill_filters(client_id=None, phone=None, status=None, start=None, end=None) -> tuple[str, list]:
        where, args = [], []
        if client_id is not None:
            where.append("b.client_id = ?")
            args.append(client_id)
        if phone:
            where.append("c.phone = ?")
            args.append("".join(ch for ch in phone if ch.isdigit()))
        if status:
            where.append("b.status = ?")
            args.append(status)
        if start:
            where.append("b.created_at >= ?")
            args.append(start)
        if end:
            where.append("b.created_at < ?")
            args.append(end)
        return (" WHERE " + " AND ".join(where)) if where else "", args

    def list_bills(
        self,
        *,
        client_id: int | None = None,
        phone: str | None = None,
        status: str | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int | None = 500,
    ) -> list[sqlite3.Row]:
        where, args = self._bill_filters(client_id, phone, status, start, end)
        sql = f"{BILL_ROWS}{where} ORDER BY b.id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(limit)
        return self.con.execute(sql, args).fetchall()

    def bills_summary(self, **filters) -> dict[str, int]:
        """Totales de un filtro de facturas (fila TOTALES de la v1). Las anuladas no suman dinero."""
        where, args = self._bill_filters(**filters)
        row = self.con.execute(
            "SELECT count(*), coalesce(sum(qty), 0), "
            "coalesce(sum(CASE WHEN status <> 'VOID' THEN total END), 0), "
            "coalesce(sum(CASE WHEN status <> 'VOID' THEN paid END), 0), "
            "coalesce(sum(CASE WHEN status <> 'VOID' THEN max(paid - delivered_value, 0) END), 0), "
            "coalesce(sum(CASE WHEN status <> 'VOID' THEN total - paid END), 0) "
            f"FROM ({BILL_ROWS}{where})",
            args,
        ).fetchone()
        return dict(zip(("count", "qty", "total", "paid", "credit", "balance"), row, strict=True))

    @staticmethod
    def row_balance(row: sqlite3.Row) -> int:
        return 0 if row["status"] == "VOID" else row["total"] - row["paid"]

    @staticmethod
    def row_credit(row: sqlite3.Row) -> int:
        return 0 if row["status"] == "VOID" else max(row["paid"] - row["delivered_value"], 0)
