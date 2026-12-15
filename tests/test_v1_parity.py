"""Paridad con la v1: el mismo recorrido que se ejecutó sobre la v1 real (system_logic.pyw) debe dar los mismos
resultados visibles en la v2. Los valores esperados de la v1 están anotados en cada paso.

Recorrido: factura con cliente nuevo y 2 artículos (cantidad × valor unitario) → abono → entrega parcial
→ entrega total con cálculo de cambio → reimpresión → factura de cliente existente → teléfono existente con
otro nombre → abono mayor que el total → factura que se anula → editar cliente → filtros de facturas con
totales → reportes por periodo → estado de inventario actual.
"""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from gcc.core.rules import ItemInput, delivery_quote
from gcc.ui.main_window import MainWindow


@pytest.fixture
def dialogs(monkeypatch):
    shown = {"msgs": [], "answer": QMessageBox.StandardButton.Yes}
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown["msgs"].append(("info", a[2])))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown["msgs"].append(("warn", a[2])))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: shown["answer"])
    return shown


@pytest.fixture
def win(ready, qtbot):
    ready.settings.set("printer.mode", "file")
    w = MainWindow(ready)
    qtbot.addWidget(w)
    yield w
    w.clients.timer.stop()


def make_bill(win, phone, name, items, deposit):
    inv = win.invoice
    inv.phone.setText(phone)
    inv.lookup_client()
    if name is not None:
        inv.name.setText(name)
    for qty, service, desc, unit in items:
        inv.qty.setValue(qty)
        inv.service.setCurrentText(service)
        inv.description.setText(desc)
        inv.value.setValue(unit)
        inv.add_item()
    inv.deposit.setValue(deposit)
    form = (inv.qty_total.text(), inv.total.text(), inv.balance.text())
    before = win.ctx.con.execute("SELECT count(*) FROM bills").fetchone()[0]
    inv.create()
    after = win.ctx.con.execute("SELECT max(id), count(*) FROM bills").fetchone()
    return (after[0] if after[1] > before else None), form


def test_delivery_quote_matches_v1_partial_cancelation():
    # v1 con total 50.000, abono 15.000, saldo 35.000 y se retira la chaqueta de 30.000:
    # 'SALDO A CANCELAR PARCIALMENTE' 15.000, 'Abono disponible luego' 0, 'Saldo luego' 20.000
    q = delivery_quote(selected_value=30000, paid=15000, delivered_value=0, balance=35000)
    assert (q.credit, q.to_pay, q.credit_after, q.balance_after) == (15000, 15000, 0, 20000)
    # abono que cubre todo: no se cobra nada y queda abono para lo que falta
    q = delivery_quote(selected_value=10000, paid=40000, delivered_value=0, balance=10000)
    assert (q.to_pay, q.credit_after, q.balance_after) == (0, 30000, 10000)


def test_same_walkthrough_as_v1(win, dialogs, clock):
    ctx = win.ctx
    # El cliente existente de la v1 (llega por importación)
    ctx.billing.create_bill("1001171919", "CLIENTE ANTIGUO", [ItemInput(1, "Lavado", "Previo", 5000)], 2500)

    # A. v1: Total artículos 3, Total 50,000, Saldo 40,000; imprime RECIBO y COPIA
    b1, form = make_bill(win, "3005550001", "ANA PRUEBA",
                         [(2, "Lavado", "Chaqueta cuero", 15000), (1, "Tintura", "Bota negra", 20000)], 10000)
    assert form == ("3", "$50.000", "$40.000")
    assert sorted(p.name.split("-", 2)[2] for p in ctx.paths.prints.glob("*.png"))[-2:] == [
        f"copia-S2-{b1}.png", f"recibo-S2-{b1}.png"]
    bill = ctx.billing.get(b1)
    assert [i.value for i in bill.items] == [30000, 20000]  # cantidad × valor unitario

    c = win.consult
    c.search.setText(str(b1))
    c.do_search()
    assert "Prendas: 3" in c.header.text() and "Saldo: <b>$40.000</b>" in c.header.text()

    # B. abono +5000 → v1 abono 15,000 saldo 35,000; abono excesivo rechazado
    c.pay_amount.setValue(5000)
    c.pay()
    assert (c.bill.paid, c.bill.balance) == (15000, 35000)
    c.pay_amount.setValue(999999)
    c.pay()
    assert dialogs["msgs"][-1][0] == "warn" and c.bill.balance == 35000

    # C. entrega parcial de la chaqueta → v1 cobra 15,000 y deja saldo 20,000, abono disponible 0
    row = next(r for r in range(c.items.rowCount()) if "Chaqueta" in c.items.item(r, 3).text())
    c.items.item(row, 0).setCheckState(Qt.CheckState.Checked)
    assert c.q_selected.text() == "$30.000" and c.q_credit.text() == "$15.000"
    assert "$15.000" in c.q_to_pay.text() and c.q_balance_after.text() == "$20.000"
    assert c.deliver_amount.value() == 15000
    c.deliver_selected()
    assert c.bill.status == "PARTIAL" and c.bill.balance == 20000 and c.bill.credit == 0

    # D. entrega total: con 50,000 recibidos el cambio es 30,000 (igual que la v1)
    assert c.deliver_amount.value() == 20000
    c.received.setValue(50000)
    assert c.change.text() == "$30.000"
    c.deliver_all()
    assert c.bill.status == "DELIVERED" and c.bill.balance == 0 and c.bill.delivered_at
    assert not c.pay_btn.isEnabled() and not c.deliver_all_btn.isEnabled()  # v1 deshabilita 'Cancelar factura'

    # Reimpresión: la v1 la titula 'CONSULTA - COPIA'; la v2 'COPIA'
    c.reprint()
    assert any(p.name.endswith(f"copia-S2-{b1}.png") for p in ctx.paths.prints.glob("*.png"))

    # E. cliente existente por búsqueda
    b2, form = make_bill(win, "1001171919", None, [(1, "Arreglo", "Basta pantalón", 8000)], 0)
    assert b2 and ctx.billing.get(b2).client_name == "CLIENTE ANTIGUO"

    # E2. teléfono existente con otro nombre: la v1 rechaza; la v2 pregunta. Si responde No, no factura.
    dialogs["answer"] = QMessageBox.StandardButton.No
    none, _ = make_bill(win, "3005550001", "OTRO NOMBRE", [(1, "Lavado", "Camisa", 5000)], 0)
    assert none is None and ctx.billing.find_client("3005550001")["name"] == "ANA PRUEBA"
    win.invoice.clear()
    dialogs["answer"] = QMessageBox.StandardButton.Yes

    # E3. abono mayor que el total: rechazado en ambas
    none, _ = make_bill(win, "3005550002", "PEDRO ABONO", [(1, "Lavado", "Saco", 5000)], 9000)
    assert none is None
    win.invoice.clear()

    # F. factura que se anula: la v1 la borra (y reutiliza el número); la v2 la marca anulada y devuelve el dinero
    b3, _ = make_bill(win, "3005550001", "ANA PRUEBA", [(1, "Lavado", "Vestido", 12000)], 12000)
    assert ctx.billing.void(b3, "prueba de paridad") == 12000

    # G. editar cliente
    cl = win.clients
    cl.search.setText("3005550001")
    cl.refresh()
    cl.table.selectRow(0)
    assert cl.bill_phone.text() == "3005550001"
    cid = ctx.billing.find_client("3005550001")["id"]
    ctx.billing.update_client(cid, "3005550001", "ANA MARIA PRUEBA")
    cl.refresh()
    assert cl.table.item(0, 1).text() == "ANA MARIA PRUEBA"

    # Filtro por cliente → v1 TOTALES: # 3, Total 50,000, Saldo 20,000 (la v1 no pone en 0 el saldo al
    # entregar; la v2 sí). La anulada aparece pero no suma dinero.
    cl.show_bills()
    t = ctx.billing.bills_summary(phone="3005550001")
    assert (t["count"], t["total"], t["paid"], t["balance"]) == (2, 50000, 50000, 0)
    assert "TOTALES" in cl.totals.text()
    # Filtro por estado
    assert ctx.billing.bills_summary(status="DELIVERED")["count"] == 1
    assert ctx.billing.bills_summary(status="PENDING")["count"] == 2
    cl.bill_phone.clear()
    cl.bill_status.setCurrentIndex(cl.bill_status.findData("PENDING"))
    assert cl.bills.rowCount() == 2
    cl.show_all()
    assert cl.bills.rowCount() == 4 and "4 facturas" in cl.totals.text()

    # H. reporte del día → v1: artículos ingresados 4, facturado 58,000, entregados 3, total ingresado 50,000
    # (+ la factura previa del cliente antiguo: 1 artículo, 5,000 y 2,500 de abono)
    r = win.reports
    r.generate("hoy")
    assert r.r["items_received"].text() == "5"  # 4 + 1 previo
    assert r.r["billed"].text() == "$63.000"  # 58.000 + 5.000
    assert r.r["items_delivered"].text() == "3"
    assert r.r["cash"].text() == "<b>$52.500</b>"  # 50.000 + 2.500
    assert r.table.rowCount() == 4  # incluye la anulada, marcada 'Anulada'
    assert r.delivered_table.rowCount() == 1
    for kind in ("ayer", "semana", "semana_pasada", "mes", "mes_pasado", "ano", "ano_pasado"):
        r.quick[kind].click()
        expected = "$52.500" if kind in ("semana", "mes", "ano") else "$0"
        assert r.r["cash"].text() == f"<b>{expected}</b>", kind

    # Estado actual: v1 'artículos en inventario' 5 = prendas sin entregar; aquí 1 (b2) + 1 (previa)
    assert r.s["pending_items"].text() == "2"
    assert r.s["items_delivered_all"].text() == "3"
    assert r.s["items_received_all"].text() == "5"
    assert r.s["billed_all"].text() == "$63.000"
    assert r.s["cash_all"].text() == "$52.500"  # la v1 mostraba de más (contaba abonos de entregadas dos veces)


def test_receipt_shows_state_and_delivery_date(ready):
    from gcc.printing import receipt

    bid = ready.billing.create_bill("300", "ANA", [ItemInput(1, "Lavado", "Saco", 5000)], 5000)
    ready.billing.deliver(bid, None, 0)
    ctx = receipt.bill_context(ready.billing.get(bid), ready.settings.all(), "COPIA")
    html = receipt.render_html("recibo.html", ctx)
    assert "Estado:" in html and "Entregado" in html and "Entregada:" in html
    lines = [t for _, t in receipt.bill_lines(ctx)]
    assert "Estado: Entregado" in lines and any(t.startswith("Entregada:") for t in lines)


def test_description_required_like_v1(win, dialogs):
    inv = win.invoice
    inv.value.setValue(1000)
    inv.add_item()
    assert not inv.items and dialogs["msgs"][-1][0] == "warn"
