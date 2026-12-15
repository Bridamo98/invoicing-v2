from datetime import date

import pytest

from gcc.core import dates
from gcc.core.rules import BillingError, ItemInput
from gcc.services import reports
from gcc.services.security import hash_pin, verify_pin

ITEMS = [ItemInput(1, "Lavado", "Chaqueta", 30000), ItemInput(2, "Tintura", "Botas", 20000)]


def test_create_and_get(ready):
    b = ready.billing
    bid = b.create_bill("300 111 2233", "ana pérez", ITEMS, deposit=10000)
    bill = b.get(bid)
    assert bill.number == f"S2-{bid}"
    assert (bill.total, bill.paid, bill.balance, bill.status) == (50000, 10000, 40000, "PENDING")
    assert bill.client_name == "ANA PÉREZ" and bill.phone == "3001112233"
    assert b.find(f"S2-{bid}").id == bid and b.find(str(bid)).id == bid
    # cliente existente: nombre vacío conserva el registrado
    bid2 = b.create_bill("3001112233", "", [ItemInput(1, "Arreglo", "", 5000)])
    assert b.get(bid2).client_name == "ANA PÉREZ"


def test_validations(ready):
    b = ready.billing
    with pytest.raises(BillingError, match="nombre"):
        b.create_bill("3009998877", "", ITEMS)
    with pytest.raises(BillingError, match="abono"):
        b.create_bill("3009998877", "X", ITEMS, deposit=60000)
    with pytest.raises(BillingError, match="teléfono"):
        b.create_bill("", "X", ITEMS)


def test_payment_partial_and_full_delivery(ready, clock):
    b = ready.billing
    bid = b.create_bill("3001112233", "ANA", ITEMS, deposit=10000)
    clock.advance(days=1)
    b.add_payment(bid, 5000)
    with pytest.raises(BillingError, match="supera"):
        b.add_payment(bid, 999999)
    bill = b.get(bid)
    assert b.deliver(bid, [bill.items[0].id], 15000) == "PARTIAL"
    with pytest.raises(BillingError, match="saldo completo"):
        b.deliver(bid, None, 1000)
    clock.advance(days=1)
    assert b.deliver(bid, None, 20000) == "DELIVERED"
    bill = b.get(bid)
    assert bill.balance == 0 and bill.delivered_at and all(i.delivered_at for i in bill.items)
    with pytest.raises(BillingError):
        b.add_payment(bid, 1)
    kinds = [p.kind for p in bill.payments]
    assert kinds == ["DEPOSIT", "DEPOSIT", "BALANCE", "BALANCE"]


def test_void_refunds_today_without_touching_past_days(ready, clock):
    b = ready.billing
    day1 = clock().date()
    bid = b.create_bill("3001112233", "ANA", ITEMS, deposit=10000)
    before = reports.period(ready.con, dates.date_range("hoy", day1))
    clock.advance(days=2)
    refund = b.void(bid, "Cliente desistió")
    assert refund == 10000 and b.get(bid).status == "VOID" and b.get(bid).balance == 0
    after = reports.period(ready.con, dates.date_range("hoy", day1))
    assert after.cash_total == before.cash_total == 10000  # el día 1 no cambia
    today = reports.period(ready.con, dates.date_range("hoy", clock().date()))
    assert today.refunds == -10000 and today.voided_count == 1
    with pytest.raises(BillingError):
        b.void(bid, "otra vez")
    actions = [r[0] for r in ready.con.execute("SELECT action FROM audit_log ORDER BY id")]
    assert actions[-2:] == ["CREATE", "VOID"]


def test_reports_and_current_state(ready, clock):
    b = ready.billing
    b1 = b.create_bill("1", "A", ITEMS, deposit=10000)
    b.create_bill("2", "B", [ItemInput(3, "Lavado", "", 9000)])
    clock.advance(days=40)
    b.deliver(b1, None, 40000)
    month = reports.period(ready.con, dates.date_range("mes", date(2026, 12, 14)))
    assert (month.bills_count, month.bills_total, month.items_received) == (2, 59000, 6)
    jan = reports.period(ready.con, dates.date_range("mes", clock().date()))
    assert (jan.balances, jan.items_delivered, jan.bills_count) == (40000, 3, 0)
    st = reports.current_state(ready.con, clock().date(), 30)
    assert (st.pending_bills, st.pending_items, st.receivable, st.unclaimed_bills) == (1, 3, 9000, 1)


def test_initial_consecutive_and_clients(ready):
    from gcc.db.connection import transaction
    from gcc.db.legacy import set_next_number

    with transaction(ready.con):
        set_next_number(ready.con, 5000)
    bid = ready.billing.create_bill("3001112233", "ANA", ITEMS)
    assert bid == 5000
    cid = ready.billing.get(bid).client_id
    ready.billing.update_client(cid, "3001112234", "Ana María")
    assert ready.billing.get(bid).client_name == "ANA MARÍA"
    assert len(ready.billing.search_clients("MARÍA")) == 1


def test_pin():
    h = hash_pin("1234")
    assert verify_pin("1234", h) and not verify_pin("0000", h)
    assert verify_pin("x", "")  # sin PIN configurado
    with pytest.raises(ValueError):
        hash_pin("12")
