"""Pruebas de humo de la interfaz (offscreen): los flujos principales sin dialogos bloqueantes."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from gcc.core.rules import ItemInput
from gcc.ui import common
from gcc.ui.main_window import MainWindow
from gcc.ui.wizard import MIGRATE, NEW, SetupWizard


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(("info", a[2])))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(("warn", a[2])))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    return shown


def test_wizard_new_branch(ctx, qtbot):
    wiz = SetupWizard(ctx)
    qtbot.addWidget(wiz)
    wiz.mode_page.group.button(NEW).setChecked(True)
    wiz.source_page.next_number.setValue(3000)
    wiz.business_page.fields["name"].setText("GAMUZAS, CUERO & COLOR")
    wiz.branch_page.branch_id.setValue(4)
    wiz.branch_page.prefix.setText("s4")
    wiz.branch_page.pin1.setText("4321")
    wiz.branch_page.pin2.setText("4321")
    wiz.printer_page.mode.setCurrentIndex(wiz.printer_page.mode.findData("file"))
    assert wiz.run()
    assert ctx.settings.configured and ctx.settings.get("branch.prefix") == "S4"
    assert ctx.billing.create_bill("1", "A", [ItemInput(1, "Lavado", "", 1)]) == 3000


def test_wizard_migrate(ctx, qtbot, v1_db):
    wiz = SetupWizard(ctx)
    qtbot.addWidget(wiz)
    wiz.mode_page.group.button(MIGRATE).setChecked(True)
    wiz.source_page.file.setText(str(v1_db))
    assert wiz.source_page.validatePage()
    wiz.business_page.fields["name"].setText("GC&C")
    wiz.branch_page.pin1.setText("1234")
    assert wiz.run()
    assert "Facturas: 4" in wiz.result_text
    assert ctx.con.execute("SELECT count(*) FROM bills").fetchone()[0] == 4


def test_main_window_flow(ready, qtbot, no_dialogs):
    ready.settings.set("printer.mode", "file")
    win = MainWindow(ready)
    qtbot.addWidget(win)
    inv = win.invoice
    inv.phone.setText("3001112233")
    inv.lookup_client()
    assert "nuevo" in inv.client_state.text()
    inv.name.setText("Ana")
    inv.description.setText("Chaqueta")
    inv.value.setText("30000")
    inv.add_item()
    inv.description.setText("Botas")
    inv.value.setText("$ 20.000")
    inv.add_item()
    inv.deposit.setText("10000")
    assert inv.total.text() == "$50.000" and inv.balance.text() == "$40.000"
    inv.create()
    assert not inv.items
    bid = ready.con.execute("SELECT max(id) FROM bills").fetchone()[0]
    assert len(list(ready.paths.prints.glob("*.png"))) == 2  # recibo + copia

    c = win.consult
    c.search.setText(f"S2-{bid}")
    c.do_search()
    assert c.bill.id == bid and c.deliver_amount.value() == 40000
    c.items.item(0, 0).setCheckState(Qt.CheckState.Checked)
    c.deliver_amount.setValue(20000)
    c.deliver_selected()
    assert c.bill.status == "PARTIAL"
    c.deliver_all()
    assert c.bill.status == "DELIVERED" and c.bill.balance == 0

    win.reports.generate("hoy")
    assert win.reports.r["cash"].text() == "<b>$50.000</b>"
    win.clients.search.setText("ANA")
    win.clients.timer.stop()  # el debounce no debe disparar después de cerrar la base del fixture
    win.clients.refresh()
    assert win.clients.table.rowCount() == 1


def test_errors_are_shown_not_raised(ready, qtbot, no_dialogs):
    win = MainWindow(ready)
    qtbot.addWidget(win)
    win.invoice.create()  # sin teléfono ni artículos
    assert no_dialogs and no_dialogs[-1][0] == "warn"


def test_pin_gate(ready, qtbot, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("0000", True))
    assert not common.ask_pin(None, ready.settings)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("1234", True))
    assert common.ask_pin(None, ready.settings)


def test_app_starts_and_exits(tmp_path, qapp):
    from gcc.app import main

    assert main(["--datos", str(tmp_path / "d"), "--salir-tras", "0.5"]) == 0
    assert not qapp.windowIcon().isNull()
    assert (tmp_path / "d" / "logs" / "gcc.log").exists()
    assert "Diseño: fresco" in (tmp_path / "d" / "logs" / "gcc.log").read_text(encoding="utf-8")
    assert list((tmp_path / "d" / "respaldos" / "diarios").glob("*.db"))
