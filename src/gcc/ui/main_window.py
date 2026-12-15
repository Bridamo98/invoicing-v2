"""Ventana principal: Facturar, Consultar, Clientes y facturas, Reportes y Configuración (funcional, sin estilo).

Cada pantalla cubre lo que hacía la pantalla equivalente de la v1 (ver README, 'Equivalencias con la v1').
"""

from __future__ import annotations

import logging
import threading
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from gcc import __version__
from gcc.context import AppContext
from gcc.core import dates, money
from gcc.core.rules import KIND_LABELS, STATUS_LABELS, BillingError, ItemInput
from gcc.db import backup
from gcc.db.migrations import latest_version
from gcc.db.settings import PRINTER_MODES
from gcc.platform import current as platform
from gcc.services import reports, updater
from gcc.services.billing import Bill, Billing
from gcc.services.security import hash_pin
from gcc.ui import designs, icons
from gcc.ui.common import (
    MoneyEdit,
    ask_pin,
    confirm,
    error,
    fill_table,
    guarded,
    info,
    make_table,
    row_data,
    show_image,
)

log = logging.getLogger(__name__)

# Columnas de los listados de facturas (Clientes y facturas, Reportes): las mismas de la v1.
BILL_HEADERS = ["Factura", "Teléfono", "Cliente", "Prendas", "Total", "Abonado", "Abono disp.", "Saldo", "Estado",
                "Creada", "Entregada"]


def bill_row(billing: Billing, r) -> tuple:
    return (billing.number(r["id"]), r["phone"], r["name"], r["qty"], money.fmt(r["total"]), money.fmt(r["paid"]),
            money.fmt(Billing.row_credit(r)), money.fmt(Billing.row_balance(r)), STATUS_LABELS[r["status"]],
            dates.show(r["created_at"]), dates.show(r["delivered_at"]))


def fill_bills(table: QTableWidget, billing: Billing, rows) -> None:
    fill_table(table, [bill_row(billing, r) for r in rows], [r["id"] for r in rows])


def value_label(text: str = "") -> QLabel:
    lbl = QLabel(text)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return lbl


# ----------------------------------------------------------------------------- Facturar
class InvoiceTab(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)

        client = QGroupBox("Cliente")
        cf = QGridLayout(client)
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("Teléfono (Enter para buscar)")
        find = QPushButton("Buscar")
        self.name = QLineEdit()
        self.client_state = QLabel("")
        self.client_state.setObjectName("estadoCliente")
        cf.addWidget(QLabel("Teléfono:"), 0, 0)
        cf.addWidget(self.phone, 0, 1)
        cf.addWidget(find, 0, 2)
        cf.addWidget(QLabel("Nombre:"), 1, 0)
        cf.addWidget(self.name, 1, 1, 1, 2)
        cf.addWidget(self.client_state, 2, 1, 1, 2)
        left = QVBoxLayout()
        left.addWidget(client)

        items = QGroupBox("Artículos")
        il = QVBoxLayout(items)
        row = QHBoxLayout()
        self.qty = QSpinBox()
        self.qty.setRange(1, 999)
        self.service = QComboBox()
        self.description = QLineEdit()
        self.description.setPlaceholderText("Descripción (obligatoria)")
        self.value = MoneyEdit()
        self.value.setToolTip("Valor de UNA prenda: el valor del artículo es cantidad × valor unitario")
        add = QPushButton("Agregar (Enter)")
        for w, label in ((self.qty, "Cant"), (self.service, "Servicio"), (self.description, None),
                         (self.value, "Valor unitario")):
            if label:
                row.addWidget(QLabel(label))
            row.addWidget(w, 3 if w is self.description else 1)
        row.addWidget(add)
        il.addLayout(row)
        self.table = make_table(["Cant", "Servicio", "Descripción", "Valor unitario", "Valor"])
        il.addWidget(self.table)
        remove = QPushButton("Quitar artículo seleccionado")
        il.addWidget(remove, alignment=Qt.AlignmentFlag.AlignLeft)
        left.addWidget(items, 1)

        self.summary = QWidget()
        self.summary.setObjectName("panelCobro")
        self.summary.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        totals = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.summary)
        totals.setContentsMargins(0, 0, 0, 0)
        self.summary_lay = totals
        self.qty_total = QLabel("0")
        self.total = QLabel("$0")
        self.deposit = MoneyEdit()
        self.balance = QLabel("$0")
        self.create_btn = QPushButton("Generar e imprimir (F9)")
        self.create_btn.setProperty("rol", "primario")
        self.total.setObjectName("granTotal")
        self.balance.setObjectName("granSaldo")
        for w, label in ((self.qty_total, "Total prendas:"), (self.total, "Total:"), (self.deposit, "Abono:"),
                         (self.balance, "Saldo:")):
            pair = QHBoxLayout()
            pair.addWidget(QLabel(label))
            pair.addWidget(w, 1 if w is self.deposit else 0)
            totals.addLayout(pair)
        totals.addStretch()
        totals.addWidget(self.create_btn)
        self.body = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.body.addLayout(left, 1)
        self.body.addWidget(self.summary)
        lay.addLayout(self.body, 1)

        self.items: list[ItemInput] = []
        self.units: list[int] = []
        self.phone.returnPressed.connect(self.lookup_client)
        self.phone.editingFinished.connect(self.lookup_client)
        find.clicked.connect(self.lookup_client)
        self.service.currentIndexChanged.connect(self.suggest_price)
        for w in (self.description, self.value):
            w.returnPressed.connect(self.add_item)
        add.clicked.connect(self.add_item)
        remove.clicked.connect(self.remove_item)
        self.deposit.textChanged.connect(self.update_totals)
        self.create_btn.clicked.connect(self.create)
        self.reload_services()

    def set_columns(self, on: bool, width: int = 300):
        """Diseño en dos columnas: el cobro (totales, abono, saldo, botón) en un panel a la derecha."""
        self.body.setDirection(QBoxLayout.Direction.LeftToRight if on else QBoxLayout.Direction.TopToBottom)
        self.summary_lay.setDirection(QBoxLayout.Direction.TopToBottom if on else QBoxLayout.Direction.LeftToRight)
        self.summary.setFixedWidth(width) if on else self.summary.setMaximumWidth(16777215)
        self.summary.setMinimumWidth(width if on else 0)
        self.summary_lay.setContentsMargins(*((16, 16, 16, 16) if on else (0, 0, 0, 0)))
        self.summary.setProperty("columnas", on)
        self.summary.style().unpolish(self.summary)
        self.summary.style().polish(self.summary)

    def reload_services(self):
        self.service.clear()
        for r in self.win.ctx.billing.services():
            self.service.addItem(r["name"], r["default_price"])

    def suggest_price(self):
        price = self.service.currentData()
        if price and not self.value.value():
            self.value.setValue(int(price))

    def lookup_client(self):
        row = self.win.ctx.billing.find_client(self.phone.text())
        if row:
            self.name.setText(row["name"])
            self.client_state.setText("Cliente registrado")
        elif self.phone.text().strip():
            self.client_state.setText("Cliente nuevo: escriba el nombre")

    @guarded
    def add_item(self):
        if not self.service.currentText():
            return
        if not self.description.text().strip():
            raise BillingError("Escriba la descripción del artículo")
        unit = self.value.value()
        qty = self.qty.value()
        self.items.append(ItemInput(qty, self.service.currentText(), self.description.text().strip(), qty * unit))
        self.units.append(unit)
        self.qty.setValue(1)
        self.description.clear()
        self.value.clear()
        self.refresh()
        self.description.setFocus()

    def remove_item(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.items):
            del self.items[r]
            del self.units[r]
            self.refresh()

    def refresh(self):
        fill_table(self.table, [(i.qty, i.service, i.description, money.fmt(u), money.fmt(i.value))
                                for i, u in zip(self.items, self.units, strict=True)])
        self.update_totals()

    def update_totals(self):
        total = sum(i.value for i in self.items)
        self.qty_total.setText(str(sum(i.qty for i in self.items)))
        self.total.setText(money.fmt(total))
        self.balance.setText(money.fmt(total - self.deposit.value()))

    @guarded
    def create(self):
        if self.description.text().strip():
            self.add_item()  # lo que quedó escrito sin agregar
        b = self.win.ctx.billing
        old = b.name_conflict(self.phone.text(), self.name.text())
        if old and not confirm(
            self, f"El teléfono {self.phone.text().strip()} ya es del cliente {old}.\n\n"
                  f"¿Cambiar su nombre a {self.name.text().strip().upper()}?\n\n"
                  "(No = revisar el teléfono o pulsar Buscar para usar el cliente guardado)"):
            return
        is_new = b.find_client(self.phone.text()) is None
        bid = b.create_bill(self.phone.text(), self.name.text(), list(self.items), self.deposit.value())
        bill = b.get(bid)
        self.clear()
        note = f" — cliente nuevo guardado: {bill.client_name} ({bill.phone})" if is_new else ""
        self.win.status(f"Factura {bill.number} creada{note}")
        self.win.print_bill(bill)

    def clear(self):
        self.items.clear()
        self.units.clear()
        self.refresh()
        for w in (self.phone, self.name, self.description):
            w.clear()
        self.deposit.clear()
        self.client_state.clear()
        self.phone.setFocus()


# ----------------------------------------------------------------------------- Consultar
class ConsultTab(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.bill: Bill | None = None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Número de factura o código de barras (Enter)")
        find = QPushButton("Consultar")
        self.by_phone = QLineEdit()
        self.by_phone.setPlaceholderText("…o teléfono: facturas abiertas")
        find_phone = QPushButton("Buscar")
        top.addWidget(self.search, 2)
        top.addWidget(find)
        top.addWidget(self.by_phone, 1)
        top.addWidget(find_phone)
        lay.addLayout(top)
        self.open_list = make_table(["Factura", "Fecha", "Total", "Saldo", "Estado"])
        self.open_list.setMaximumHeight(130)
        self.open_list.hide()
        lay.addWidget(self.open_list)

        self.header = QLabel("Busque una factura")
        self.header.setObjectName("encabezadoFactura")
        self.header.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.header)
        left = QVBoxLayout()
        left.addWidget(QLabel("Marque las prendas que se lleva el cliente:"))
        self.items = make_table(["Entregar", "Cant", "Servicio", "Descripción", "Valor", "Estado", "Entregado"])
        left.addWidget(self.items, 2)
        self.payments = make_table(["Fecha", "Tipo", "Valor"])
        self.payments.setMaximumHeight(110)
        left.addWidget(self.payments)

        # Calculadora de entrega parcial (v1: 'Cancelación parcial') y de cambio (v1: 'Dinero recibido/Cambio').
        calc = QHBoxLayout()
        part = QGroupBox("Entrega parcial")
        pf = QFormLayout(part)
        self.q_selected = value_label("$0")
        self.q_credit = value_label("$0")
        self.q_to_pay = value_label("$0")
        self.q_credit_after = value_label("$0")
        self.q_balance_after = value_label("$0")
        pf.addRow("Valor de prendas marcadas:", self.q_selected)
        pf.addRow("Abono disponible:", self.q_credit)
        pf.addRow("<b>A cobrar por estas prendas:</b>", self.q_to_pay)
        pf.addRow("Abono disponible después:", self.q_credit_after)
        pf.addRow("Saldo después de la entrega:", self.q_balance_after)
        calc.addWidget(part, 2)
        change = QGroupBox("Cambio")
        chf = QFormLayout(change)
        self.received = MoneyEdit()
        self.change = value_label("$0")
        chf.addRow("Dinero recibido:", self.received)
        chf.addRow("Cambio:", self.change)
        calc.addWidget(change, 1)
        self.side = QWidget()
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.addLayout(calc)
        self.calc = calc

        actions = QGridLayout()
        self.pay_amount = MoneyEdit()
        pay = QPushButton("Abonar")
        self.deliver_amount = MoneyEdit()
        deliver_sel = QPushButton("Entregar marcadas")
        deliver_all = QPushButton("Entregar todo y saldar")
        reprint = QPushButton("Reimprimir (Ctrl+P)")
        preview = QPushButton("Vista previa")
        pdf = QPushButton("Guardar PDF")
        void = QPushButton("Anular…")
        deliver_all.setProperty("rol", "primario")
        void.setProperty("rol", "peligro")
        # (widget, fila, columna, ancho) en el diseño apilado de siempre y en el de dos columnas
        pay_lbl, deliver_lbl = QLabel("Abono:"), QLabel("Pago al entregar:")
        self.actions_grid = actions
        self.actions_places = [
            (pay_lbl, (0, 0, 1), (0, 0, 1)), (self.pay_amount, (0, 1, 1), (0, 1, 2)), (pay, (0, 2, 1), (0, 3, 1)),
            (deliver_lbl, (1, 0, 1), (1, 0, 1)), (self.deliver_amount, (1, 1, 1), (1, 1, 2)),
            (deliver_sel, (1, 2, 1), (1, 3, 1)), (deliver_all, (1, 3, 1), (2, 0, 4)),
            (reprint, (2, 0, 1), (3, 0, 1)), (preview, (2, 1, 1), (3, 1, 1)), (pdf, (2, 2, 1), (3, 2, 1)),
            (void, (2, 3, 1), (3, 3, 1)),
        ]
        self._place_actions(False)
        side.addStretch()
        side.addLayout(actions)
        self.body = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.body.addLayout(left, 1)
        self.body.addWidget(self.side)
        lay.addLayout(self.body, 1)

        self.search.returnPressed.connect(self.do_search)
        find.clicked.connect(self.do_search)
        self.by_phone.returnPressed.connect(self.do_phone)
        find_phone.clicked.connect(self.do_phone)
        self.open_list.cellDoubleClicked.connect(lambda *_: self.load(row_data(self.open_list)))
        self.items.itemChanged.connect(self.update_quote)
        for w in (self.received, self.deliver_amount, self.pay_amount):
            w.textChanged.connect(self.update_change)
        pay.clicked.connect(self.pay)
        deliver_sel.clicked.connect(self.deliver_selected)
        deliver_all.clicked.connect(self.deliver_all)
        reprint.clicked.connect(self.reprint)
        preview.clicked.connect(self.preview)
        pdf.clicked.connect(self.save_pdf)
        void.clicked.connect(self.void)
        self.pay_btn, self.deliver_sel_btn, self.deliver_all_btn, self.void_btn = pay, deliver_sel, deliver_all, void
        self.actions_widgets = [pay, deliver_sel, deliver_all, reprint, preview, pdf, void]
        self.set_enabled(False)

    def set_columns(self, on: bool, width: int = 500):
        """Diseño en dos columnas: prendas y pagos a la izquierda; cálculo y acciones a la derecha."""
        self.body.setDirection(QBoxLayout.Direction.LeftToRight if on else QBoxLayout.Direction.TopToBottom)
        self.calc.setDirection(QBoxLayout.Direction.TopToBottom if on else QBoxLayout.Direction.LeftToRight)
        self.side.setFixedWidth(width) if on else self.side.setMaximumWidth(16777215)
        self.side.setMinimumWidth(width if on else 0)
        self._place_actions(on)

    def _place_actions(self, columns: bool):
        for w, *_ in self.actions_places:
            self.actions_grid.removeWidget(w)
        for w, stacked, cols in self.actions_places:
            row, col, span = cols if columns else stacked
            self.actions_grid.addWidget(w, row, col, 1, span)

    def set_enabled(self, on: bool):
        for w in self.actions_widgets:
            w.setEnabled(on)

    def do_search(self):
        bill = self.win.ctx.billing.find(self.search.text())
        if bill is None:
            error(self, "No existe una factura con ese número")
            return
        self.search.clear()
        self.load(bill.id)

    def do_phone(self):
        row = self.win.ctx.billing.find_client(self.by_phone.text())
        if row is None:
            error(self, "No hay cliente con ese teléfono")
            return
        bills = [r for r in self.win.ctx.billing.list_bills(client_id=row["id"]) if r["status"] in ("PENDING", "PARTIAL")]
        fill_table(self.open_list, [
            (self.win.ctx.billing.number(r["id"]), dates.show(r["created_at"]), money.fmt(r["total"]),
             money.fmt(r["total"] - r["paid"]), STATUS_LABELS[r["status"]]) for r in bills
        ], [r["id"] for r in bills])
        self.open_list.setVisible(True)
        if len(bills) == 1:
            self.load(bills[0]["id"])
        elif not bills:
            info(self, f"{row['name']} no tiene facturas pendientes")

    def load(self, bill_id: int | None):
        if bill_id is None:
            return
        self.bill = self.win.ctx.billing.get(bill_id)
        if self.bill is None:
            return
        b = self.bill
        extra = f" — Anulada: {b.void_reason}" if b.status == "VOID" else ""
        self.header.setText(
            f"<b>Factura {b.number}</b> — Estado: <b>{b.status_label}</b>{extra}<br>"
            f"Cliente: <b>{b.client_name}</b> ({b.phone}) — Creada: {dates.show(b.created_at)} — "
            f"Entregada: {dates.show(b.delivered_at)}<br>"
            f"Prendas: {b.qty_total} — Total: <b>{money.fmt(b.total)}</b> — Abonado: {money.fmt(b.paid)} — "
            f"Abono disponible: {money.fmt(b.credit)} — Saldo: <b>{money.fmt(b.balance)}</b>"
        )
        open_bill = b.status not in ("VOID", "DELIVERED")
        self.items.blockSignals(True)
        self.items.setRowCount(len(b.items))
        for r, it in enumerate(b.items):
            check = QTableWidgetItem()
            if it.delivered_at is None and open_bill:
                check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                check.setCheckState(Qt.CheckState.Unchecked)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled)
            check.setData(Qt.ItemDataRole.UserRole, it.id)
            self.items.setItem(r, 0, check)
            state = "Entregado" if it.delivered_at else "Sin entregar"
            for c, v in enumerate((it.qty, it.service, it.description, money.fmt(it.value), state,
                                   dates.show(it.delivered_at)), start=1):
                self.items.setItem(r, c, QTableWidgetItem(str(v)))
        self.items.blockSignals(False)
        fill_table(self.payments, [(dates.show(p.created_at), KIND_LABELS[p.kind], money.fmt(p.amount))
                                   for p in b.payments])
        self.pay_amount.clear()
        self.received.clear()
        self.set_enabled(True)
        # Igual que en la v1: a una factura entregada o anulada ya no se le abona, entrega ni anula otra vez.
        self.pay_btn.setEnabled(open_bill)
        self.deliver_sel_btn.setEnabled(open_bill)
        self.deliver_all_btn.setEnabled(open_bill)
        self.void_btn.setEnabled(b.status != "VOID")
        self.update_quote()

    def selected_items(self) -> list[int]:
        ids = []
        for r in range(self.items.rowCount()):
            it = self.items.item(r, 0)
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState() == Qt.CheckState.Checked:
                ids.append(int(it.data(Qt.ItemDataRole.UserRole)))
        return ids

    def update_quote(self, *_):
        if self.bill is None:
            return
        ids = self.selected_items()
        q = self.bill.quote(ids)
        self.q_selected.setText(money.fmt(q.selected_value))
        self.q_credit.setText(money.fmt(q.credit))
        self.q_to_pay.setText(f"<b>{money.fmt(q.to_pay)}</b>")
        self.q_credit_after.setText(money.fmt(q.credit_after))
        self.q_balance_after.setText(money.fmt(q.balance_after))
        # Sin prendas marcadas se sugiere el saldo completo (para 'Entregar todo y saldar').
        self.deliver_amount.setValue(q.to_pay if ids else self.bill.balance)
        self.update_change()

    def update_change(self, *_):
        due = self.deliver_amount.value() or self.pay_amount.value()
        received = self.received.value()
        diff = received - due
        self.change.setText(money.fmt(diff) if diff >= 0 or not received else f"Faltan {money.fmt(-diff)}")

    def reload(self):
        if self.bill:
            self.load(self.bill.id)

    @guarded
    def pay(self):
        self.win.ctx.billing.add_payment(self.bill.id, self.pay_amount.value())
        self.win.status(f"Abono registrado en {self.bill.number}")
        self.reload()

    @guarded
    def deliver_selected(self):
        ids = self.selected_items()
        if not ids:
            raise BillingError("Marque los artículos a entregar")
        status = self.win.ctx.billing.deliver(self.bill.id, ids, self.deliver_amount.value())
        self.win.status(f"{self.bill.number}: {STATUS_LABELS[status]}")
        self.reload()

    @guarded
    def deliver_all(self):
        bal = self.bill.balance
        if bal and not confirm(self, f"Entregar todo y recibir {money.fmt(bal)}?"):
            return
        self.win.ctx.billing.deliver(self.bill.id, None, bal)
        self.win.status(f"{self.bill.number} entregada")
        self.reload()

    def reprint(self):
        if self.bill:
            self.win.print_bill(self.win.ctx.billing.get(self.bill.id), titles=["COPIA"])

    @guarded
    def preview(self):
        show_image(self, self.win.ctx.printer.bill_image(self.win.ctx.billing.get(self.bill.id), "COPIA"))

    @guarded
    def save_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Guardar PDF", f"recibo-{self.bill.number}.pdf", "PDF (*.pdf)")
        if path:
            self.win.ctx.printer.save_pdf(self.win.ctx.billing.get(self.bill.id), Path(path))
            self.win.status(f"PDF guardado en {path}")

    @guarded
    def void(self):
        if not ask_pin(self, self.win.ctx.settings, f"Anular la factura {self.bill.number}"):
            return
        reason, ok = QInputDialog.getText(self, "Anular", "Motivo de la anulación:")
        if not ok:
            return
        refund = self.win.ctx.billing.void(self.bill.id, reason)
        info(self, f"Factura anulada. Devolver al cliente: {money.fmt(refund)}")
        self.reload()


# ----------------------------------------------------------------------------- Clientes y facturas
class ClientsTab(QWidget):
    """v1 'Clientes y Facturas': filtrar clientes, editar cliente y filtrar facturas con fila de totales."""

    MAX_ROWS = 1000

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        outer = QHBoxLayout(self)
        split = QSplitter()
        outer.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("<b>CLIENTES</b>"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por teléfono o nombre")
        ll.addWidget(self.search)
        self.table = make_table(["Teléfono", "Nombre", "Facturas", "Abiertas"])
        ll.addWidget(self.table, 1)
        self.count = QLabel("")
        ll.addWidget(self.count)
        edit = QPushButton("Editar cliente…")
        ll.addWidget(edit)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.addWidget(QLabel("<b>FACTURAS</b> (doble clic para abrir)"))
        filters = QHBoxLayout()
        self.bill_phone = QLineEdit()
        self.bill_phone.setPlaceholderText("Teléfono exacto (vacío = todos)")
        self.bill_status = QComboBox()
        self.bill_status.addItem("Todos los estados", "")
        for k, label in STATUS_LABELS.items():
            self.bill_status.addItem(label, k)
        show_all = QPushButton("Ver todas")
        for w in (QLabel("Teléfono:"), self.bill_phone, QLabel("Estado:"), self.bill_status, show_all):
            filters.addWidget(w)
        filters.addStretch()
        rl.addLayout(filters)
        self.bills = make_table(BILL_HEADERS)
        rl.addWidget(self.bills, 1)
        self.totals = QLabel("")
        self.totals.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        rl.addWidget(self.totals)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 5)
        split.setSizes([430, 870])

        self.timer = QTimer(self, singleShot=True, interval=200)
        self.timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda: self.timer.start())
        self.table.itemSelectionChanged.connect(self.client_selected)
        self.bills.cellDoubleClicked.connect(lambda *_: self.win.open_bill(row_data(self.bills)))
        self.bill_phone.returnPressed.connect(self.show_bills)
        self.bill_phone.editingFinished.connect(self.show_bills)
        self.bill_status.currentIndexChanged.connect(self.show_bills)
        show_all.clicked.connect(self.show_all)
        edit.clicked.connect(self.edit)

    def refresh(self):
        rows = self.win.ctx.billing.search_clients(self.search.text())
        fill_table(self.table, [(r["phone"], r["name"], r["bills"], r["open_bills"]) for r in rows],
                   [dict(r) for r in rows])
        self.count.setText(f"{len(rows)} clientes")
        self.show_bills()

    def client_selected(self):
        c = row_data(self.table)
        if c:
            self.bill_phone.setText(c["phone"])
            self.show_bills()

    def show_all(self):
        self.bill_phone.clear()
        self.bill_status.setCurrentIndex(0)
        self.show_bills()

    def filters(self) -> dict:
        return {"phone": self.bill_phone.text().strip() or None, "status": self.bill_status.currentData() or None}

    def show_bills(self):
        b = self.win.ctx.billing
        f = self.filters()
        fill_bills(self.bills, b, b.list_bills(**f, limit=self.MAX_ROWS))
        t = b.bills_summary(**f)
        more = f" (se muestran las {self.MAX_ROWS} más recientes)" if t["count"] > self.MAX_ROWS else ""
        self.totals.setText(
            f"<b>TOTALES</b>: {t['count']} facturas{more} — Prendas: {t['qty']} — Total: {money.fmt(t['total'])} — "
            f"Abonado: {money.fmt(t['paid'])} — Abono disp.: {money.fmt(t['credit'])} — "
            f"Saldo: <b>{money.fmt(t['balance'])}</b>"
        )

    @guarded
    def edit(self):
        c = row_data(self.table)
        if not c:
            raise BillingError("Seleccione un cliente")
        phone, ok = QInputDialog.getText(self, "Editar cliente", "Teléfono:", text=c["phone"])
        if not ok:
            return
        name, ok = QInputDialog.getText(self, "Editar cliente", "Nombre:", text=c["name"])
        if not ok:
            return
        if phone.strip() == c["phone"] and name.strip().upper() == c["name"]:
            raise BillingError("No hay cambios en el cliente")
        self.win.ctx.billing.update_client(c["id"], phone, name)
        self.win.status("Cliente editado correctamente")
        self.refresh()


# ----------------------------------------------------------------------------- Reportes
class ReportsTab(QWidget):
    """v1 'Reportes': botones de día/semana/mes/año (actual y anterior), rango manual, facturas generadas,
    facturas con entregas, totales del periodo y estado de inventario actual."""

    QUICK = (("DÍA", "hoy", "ayer"), ("SEMANA", "semana", "semana_pasada"), ("MES", "mes", "mes_pasado"),
             ("AÑO", "ano", "ano_pasado"))

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.report: reports.PeriodReport | None = None
        self.state: reports.CurrentState | None = None
        self.last_kind = "hoy"
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.quick: dict[str, QPushButton] = {}
        for title, current, past in self.QUICK:
            box = QGroupBox(title)
            bl = QHBoxLayout(box)
            for kind, text in ((current, "Actual"), (past, "Anterior")):
                b = QPushButton(text)
                b.clicked.connect(lambda _=False, k=kind: self.generate(k))
                bl.addWidget(b)
                self.quick[kind] = b
            top.addWidget(box)
        manual = QGroupBox("RANGO MANUAL")
        ml = QHBoxLayout(manual)
        self.first = QDateEdit(QDate.currentDate())
        self.last = QDateEdit(QDate.currentDate())
        for d in (self.first, self.last):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd/MM/yyyy")
        gen = QPushButton("Generar")
        for w in (QLabel("Desde"), self.first, QLabel("Hasta"), self.last, gen):
            ml.addWidget(w)
        top.addWidget(manual)
        top.addStretch()
        lay.addLayout(top)
        self.top, self.manual = top, manual

        tools = QHBoxLayout()
        self.tools = tools
        prn = QPushButton("Imprimir cierre")
        unc = QPushButton("Sin reclamar…")
        cons = QPushButton("Consolidado de sedes…")
        self.period_label = QLabel("")
        tools.addWidget(self.period_label, 1)
        for w in (prn, unc, cons):
            tools.addWidget(w)
        lay.addLayout(tools)

        body = QHBoxLayout()
        tables = QVBoxLayout()
        self.created_label = QLabel("<b>FACTURAS GENERADAS</b>")
        tables.addWidget(self.created_label)
        self.table = make_table(BILL_HEADERS)
        tables.addWidget(self.table, 1)
        tables.addWidget(QLabel("<b>FACTURAS CON ENTREGAS</b> (entregadas o con entrega parcial en el periodo)"))
        self.delivered_table = make_table(BILL_HEADERS)
        tables.addWidget(self.delivered_table, 1)
        body.addLayout(tables, 3)

        side = QVBoxLayout()
        res = QGroupBox("RESULTADOS DEL PERIODO")
        rf = QFormLayout(res)
        self.r = {k: value_label() for k in ("bills", "items_received", "billed", "deposits", "items_delivered",
                                             "balances", "voided", "refunds", "cash")}
        rf.addRow("<b>Facturación / ingreso</b>", QLabel(""))
        rf.addRow("Facturas generadas:", self.r["bills"])
        rf.addRow("Cant. artículos ingresados:", self.r["items_received"])
        rf.addRow("Dinero facturado:", self.r["billed"])
        rf.addRow("Abonos recibidos:", self.r["deposits"])
        rf.addRow("<b>Entrega / salida</b>", QLabel(""))
        rf.addRow("Cant. artículos entregados:", self.r["items_delivered"])
        rf.addRow("Dinero recibido al entregar:", self.r["balances"])
        rf.addRow("<b>Resumen</b>", QLabel(""))
        rf.addRow("Facturas anuladas:", self.r["voided"])
        rf.addRow("Devoluciones:", self.r["refunds"])
        rf.addRow("<b>Total dinero ingresado:</b>", self.r["cash"])
        side.addWidget(res)
        st = QGroupBox("ESTADO DE INVENTARIO ACTUAL (hasta hoy)")
        sf = QFormLayout(st)
        self.s = {k: value_label() for k in ("items_received_all", "billed_all", "pending_items",
                                             "items_delivered_all", "cash_all", "pending_bills", "receivable",
                                             "unclaimed")}
        sf.addRow("Cant. artículos ingresados:", self.s["items_received_all"])
        sf.addRow("Dinero facturado:", self.s["billed_all"])
        sf.addRow("Cant. artículos en inventario:", self.s["pending_items"])
        sf.addRow("Cant. artículos entregados:", self.s["items_delivered_all"])
        sf.addRow("Dinero ingresado:", self.s["cash_all"])
        sf.addRow("Facturas pendientes:", self.s["pending_bills"])
        sf.addRow("Por cobrar:", self.s["receivable"])
        sf.addRow("Sin reclamar:", self.s["unclaimed"])
        side.addWidget(st)
        side.addStretch()
        body.addLayout(side, 1)
        lay.addLayout(body, 1)

        gen.clicked.connect(lambda: self.generate("custom"))
        prn.clicked.connect(self.print_report)
        unc.clicked.connect(self.show_unclaimed)
        cons.clicked.connect(self.consolidated)
        for t in (self.table, self.delivered_table):
            t.cellDoubleClicked.connect(lambda *_, t=t: self.win.open_bill(row_data(t)))

    def range(self, kind: str | None = None) -> tuple[date, date]:
        kind = kind or self.last_kind
        if kind == "custom":
            return dates.custom_range(self.first.date().toPython(), self.last.date().toPython())
        return dates.date_range(kind, self.win.ctx.clock().date())

    def set_compact(self, on: bool):
        """Con poco ancho (barra lateral o letra grande) el rango manual baja a la fila de herramientas."""
        target = self.tools if on else self.top
        if self.manual.parentWidget() is not None and target.indexOf(self.manual) >= 0:
            return
        (self.top if on else self.tools).removeWidget(self.manual)
        target.insertWidget(0 if on else len(self.QUICK), self.manual)

    def refresh_state(self):
        st = self.state = reports.current_state(self.win.ctx.con, self.win.ctx.clock().date(),
                                                self.win.ctx.settings.get_int("reports.unclaimed_days", 30))
        self.s["items_received_all"].setText(str(st.items_received_all))
        self.s["billed_all"].setText(money.fmt(st.billed_all))
        self.s["pending_items"].setText(str(st.pending_items))
        self.s["items_delivered_all"].setText(str(st.items_delivered_all))
        self.s["cash_all"].setText(money.fmt(st.cash_all))
        self.s["pending_bills"].setText(str(st.pending_bills))
        self.s["receivable"].setText(money.fmt(st.receivable))
        self.s["unclaimed"].setText(f"{st.unclaimed_bills} (más de {st.unclaimed_days} días)")

    @guarded
    def generate(self, kind: str | None = None):
        kind = kind or self.last_kind
        rng = self.range(kind)
        self.last_kind = kind
        con = self.win.ctx.con
        r = self.report = reports.period(con, rng)
        r.branch = self.win.ctx.settings.get("branch.name")
        title = "Rango manual" if kind == "custom" else dates.RANGE_LABELS[kind]
        self.period_label.setText(f"<b>{title}</b>: {r.label}")
        self.r["bills"].setText(str(r.bills_count))
        self.r["items_received"].setText(str(r.items_received))
        self.r["billed"].setText(money.fmt(r.bills_total))
        self.r["deposits"].setText(money.fmt(r.deposits))
        self.r["items_delivered"].setText(str(r.items_delivered))
        self.r["balances"].setText(money.fmt(r.balances))
        self.r["voided"].setText(str(r.voided_count))
        self.r["refunds"].setText(money.fmt(r.refunds))
        self.r["cash"].setText(f"<b>{money.fmt(r.cash_total)}</b>")
        self.created_label.setText("<b>FACTURAS GENERADAS</b>")
        fill_bills(self.table, self.win.ctx.billing, r.bills)
        fill_bills(self.delivered_table, self.win.ctx.billing, r.delivered_bills)
        self.refresh_state()

    @guarded
    def print_report(self):
        if self.report is None:
            self.generate()
        self.win.status(self.win.ctx.printer.print_report(self.report, self.state))

    def show_unclaimed(self):
        days = self.win.ctx.settings.get_int("reports.unclaimed_days", 30)
        rows = reports.unclaimed(self.win.ctx.con, self.win.ctx.clock().date(), days)
        fill_bills(self.table, self.win.ctx.billing, rows)
        self.created_label.setText(f"<b>{len(rows)} FACTURAS SIN RECLAMAR</b> hace más de {days} días")

    @guarded
    def consolidated(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Bases de las sedes", "", "Base de datos (*.db)")
        if not files:
            return
        total, parts = reports.consolidated([Path(f) for f in files], self.range())
        lines = [f"{p.branch}: {p.bills_count} facturas, facturado {money.fmt(p.bills_total)}, "
                 f"recibido {money.fmt(p.cash_total)}" for p in parts]
        lines.append(f"TOTAL: {total.bills_count} facturas, facturado {money.fmt(total.bills_total)}, "
                     f"recibido {money.fmt(total.cash_total)}")
        info(self, f"{total.label}\n\n" + "\n".join(lines))


# ----------------------------------------------------------------------------- Configuración
class SettingsTab(QWidget):
    TEXT_KEYS = [
        ("business.name", "Nombre del negocio"), ("business.subtitle", "Subtítulo"),
        ("business.address", "Dirección"), ("business.phone", "Teléfono"), ("business.nit", "NIT"),
        ("ticket.footer", "Pie del recibo"), ("branch.id", "Número de sede"), ("branch.name", "Nombre de sede"),
        ("branch.prefix", "Prefijo de factura"), ("printer.host", "IP impresora de red"),
        ("printer.port", "Puerto impresora de red"), ("printer.columns", "Columnas (modo texto)"),
        ("backup.extra_dir", "Copia diaria también en (Syncthing/USB)"),
        ("reports.unclaimed_days", "Días para 'sin reclamar'"), ("update.url", "URL de actualizaciones"),
    ]

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        self.unlock_btn = QPushButton("Desbloquear configuración (PIN)")
        outer.addWidget(self.unlock_btn)
        self.body = QWidget()
        outer.addWidget(self.body, 1)
        cols = QHBoxLayout(self.body)

        left = QFormLayout()
        self.edits: dict[str, QLineEdit] = {}
        for key, label in self.TEXT_KEYS:
            self.edits[key] = QLineEdit()
            left.addRow(label + ":", self.edits[key])
        self.conditions = QPlainTextEdit()
        self.conditions.setMaximumHeight(60)
        left.addRow("Condiciones:", self.conditions)
        self.mode = QComboBox()
        for k, label in PRINTER_MODES.items():
            self.mode.addItem(label, k)
        self.printer = QComboBox()
        self.printer.setEditable(True)
        self.width = QComboBox()
        self.width.addItem("80 mm (576 puntos)", "576")
        self.width.addItem("58 mm (384 puntos)", "384")
        self.copies = QSpinBox()
        self.copies.setRange(1, 2)
        left.addRow("Modo de impresión:", self.mode)
        left.addRow("Impresora:", self.printer)
        left.addRow("Papel:", self.width)
        left.addRow("Copias:", self.copies)
        cols.addLayout(left, 3)

        right = QVBoxLayout()
        buttons = [
            ("Guardar cambios", self.save), ("Revisar impresora (automático)…", self.auto_printer),
            ("Imprimir prueba", self.test_print), ("Cargar logo…", self.load_logo),
            ("Quitar logo", self.remove_logo), ("Servicios y precios…", self.edit_services),
            ("Cambiar PIN…", self.change_pin), ("Respaldar ahora en…", self.backup_to),
            ("Restaurar respaldo…", self.restore), ("Exportar configuración…", self.export_cfg),
            ("Importar configuración…", self.import_cfg), ("Buscar actualización", self.check_update),
            ("Instalar actualización desde archivo…", self.install_file), ("Abrir carpeta de datos", self.open_data),
        ]
        for text, fn in buttons:
            b = QPushButton(text)
            b.clicked.connect(fn)
            right.addWidget(b)
        right.addStretch()
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        right.addWidget(self.about)
        cols.addLayout(right, 1)

        self.unlock_btn.clicked.connect(self.unlock)
        self.body.setEnabled(False)

    def unlock(self):
        if ask_pin(self, self.win.ctx.settings, "Abrir la configuración"):
            self.load()
            self.body.setEnabled(True)
            self.unlock_btn.hide()

    def lock(self):
        self.body.setEnabled(False)
        self.unlock_btn.show()

    def load(self):
        s = self.win.ctx.settings
        for key, w in self.edits.items():
            w.setText(s.get(key))
        self.conditions.setPlainText(s.get("ticket.conditions"))
        self.mode.setCurrentIndex(max(0, self.mode.findData(s.get("printer.mode"))))
        self.printer.clear()
        self.printer.addItems(platform.list_printers())
        self.printer.setCurrentText(s.get("printer.name"))
        self.width.setCurrentIndex(max(0, self.width.findData(s.get("printer.width_dots"))))
        self.copies.setValue(s.get_int("ticket.copies", 2))
        p = self.win.ctx.paths
        self.about.setText(
            f"GC&C {__version__} — esquema {latest_version()}<br>Datos: {p.root}<br>"
            f"Logo: {'sí' if s.get_asset('logo') else 'no'}"
        )

    @guarded
    def save(self):
        values = {k: w.text().strip() for k, w in self.edits.items()}
        if not values["business.name"]:
            raise BillingError("El nombre del negocio es obligatorio")
        int(values["branch.id"])
        values.update({
            "ticket.conditions": self.conditions.toPlainText().strip(),
            "printer.mode": self.mode.currentData(),
            "printer.name": self.printer.currentText().strip(),
            "printer.width_dots": self.width.currentData(),
            "ticket.copies": str(self.copies.value()),
        })
        self.win.ctx.settings.set_many(values)
        self.win.ctx.con.execute("INSERT INTO audit_log(at, action, detail) VALUES(?, 'SETTINGS', ?)",
                                 (dates.to_db(self.win.ctx.clock()), ", ".join(sorted(values))))
        self.win.status("Configuración guardada")
        self.win.refresh_title()

    @guarded
    def auto_printer(self):
        from gcc.ui.printer_assistant import PrinterAssistant

        self.save()
        PrinterAssistant(self.win.ctx, self).exec()
        self.load()

    @guarded
    def test_print(self):
        self.save()
        info(self, self.win.ctx.printer.print_test())

    @guarded
    def load_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Logo", "", "Imágenes (*.png *.jpg *.jpeg *.bmp)")
        if path:
            self.win.ctx.settings.set_asset("logo", Path(path).read_bytes())
            self.load()

    def remove_logo(self):
        self.win.ctx.settings.set_asset("logo", None)
        self.load()

    @guarded
    def edit_services(self):
        b = self.win.ctx.billing
        current = "\n".join(f"{r['name']};{r['default_price'] or ''};{'si' if r['active'] else 'no'}"
                            for r in b.services(include_inactive=True))
        text, ok = QInputDialog.getMultiLineText(
            self, "Servicios", "Un servicio por línea: nombre;precio unitario sugerido;activo(si/no)", current)
        if not ok:
            return
        for line in text.splitlines():
            parts = [p.strip() for p in line.split(";")]
            if not parts[0]:
                continue
            price = money.parse(parts[1]) if len(parts) > 1 and parts[1] else None
            active = not (len(parts) > 2 and parts[2].lower() in ("no", "0", "n"))
            b.save_service(parts[0], price, active)
        self.win.invoice.reload_services()

    @guarded
    def change_pin(self):
        pin, ok = QInputDialog.getText(self, "Nuevo PIN", "Nuevo PIN (mínimo 4 dígitos):", QLineEdit.EchoMode.Password)
        if ok:
            self.win.ctx.settings.set("admin.pin_hash", hash_pin(pin))
            info(self, "PIN actualizado")

    @guarded
    def backup_to(self):
        folder = QFileDialog.getExistingDirectory(self, "Carpeta destino (p. ej. una USB)")
        if folder:
            dest = Path(folder) / f"gcc-sede{self.win.ctx.settings.get('branch.id')}-{self.win.ctx.clock():%Y%m%d-%H%M}.db"
            backup.backup_to(self.win.ctx.con, dest)
            info(self, f"Respaldo guardado en:\n{dest}")

    @guarded
    def restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "Respaldo a restaurar", str(self.win.ctx.paths.backups),
                                              "Base de datos (*.db)")
        if not path or not confirm(self, "Se reemplazará la base actual (se guarda una copia antes). ¿Continuar?"):
            return
        saved = self.win.ctx.restore(Path(path))
        self.win.reload_all()
        info(self, f"Restaurado. La base anterior quedó en:\n{saved}")

    @guarded
    def export_cfg(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar", "sede.gccconfig", "Configuración (*.gccconfig)")
        if path:
            self.win.ctx.settings.export_file(Path(path))
            self.win.status(f"Configuración exportada a {path}")

    @guarded
    def import_cfg(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar", "", "Configuración (*.gccconfig)")
        if path:
            keep = confirm(self, "¿Conservar el número, nombre y prefijo de ESTA sede?")
            changed = self.win.ctx.settings.import_file(Path(path), allow_branch=not keep)
            self.load()
            self.win.invoice.reload_services()
            info(self, f"Se aplicaron {len(changed)} valores")

    @guarded
    def check_update(self):
        url = self.win.ctx.settings.get("update.url")
        if not url:
            raise BillingError("Configure primero la URL de actualizaciones")
        rel = updater.check(url, __version__, timeout=10)
        if rel is None:
            info(self, f"Ya tiene la última versión ({__version__}) o no hay conexión.")
            return
        if not confirm(self, f"Hay una versión nueva: {rel.version}\n{rel.notes}\n\n¿Descargar e instalar ahora?"):
            return
        installer = updater.download(rel, self.win.ctx.paths.updates)
        self.win.install_and_quit(installer, rel.version)

    @guarded
    def install_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Instalador", "", "Instalador (*.exe)")
        if path and confirm(self, "El programa se cerrará, se instalará la actualización y volverá a abrir. ¿Seguir?"):
            self.win.install_and_quit(Path(path), Path(path).stem)

    def open_data(self):
        platform.open_folder(self.win.ctx.paths.root)


# ----------------------------------------------------------------------------- Ventana
class _UpdateSignal(QObject):
    found = Signal(object)


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.tabs = QTabWidget()
        self.invoice = InvoiceTab(self)
        self.consult = ConsultTab(self)
        self.clients = ClientsTab(self)
        self.reports = ReportsTab(self)
        self.settings_tab = SettingsTab(self)
        for w, label in ((self.invoice, "Facturar (F2)"), (self.consult, "Consultar (F3)"),
                         (self.clients, "Clientes y facturas (F4)"), (self.reports, "Reportes (F5)"),
                         (self.settings_tab, "Configuración")):
            self.tabs.addTab(self._scroll(w), label)
        self.setCentralWidget(self._shell())
        self.resize(1280, 800)
        self.refresh_title()
        self.design = designs.get(designs.CLASSIC)  # gcc.app aplica el diseño del programa con set_design
        if designs.dev_mode():
            self._design_menu()
        for key, fn in (("F2", lambda: self.go(0, self.invoice.phone)), ("F3", lambda: self.go(1, self.consult.search)),
                        ("F4", lambda: self.go(2, self.clients.search)), ("F5", lambda: self.go(3, None)),
                        ("F9", self.invoice.create), ("Ctrl+P", self.consult.reprint)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.tabs.currentChanged.connect(self.tab_changed)
        for note in ctx.notes:
            self.status(note)
        self._upd = _UpdateSignal()
        self._upd.found.connect(self.offer_update)

    def refresh_title(self):
        s = self.ctx.settings
        self.setWindowTitle(f"GC&C {__version__} — {s.get('business.name')} — {s.get('branch.name')}")
        today = dates.show_date(self.ctx.clock().date())
        modern = self.design.page_title if hasattr(self, "design") else False
        self.bar_info.setText(f"{s.get('business.name')}  ·  {s.get('branch.name')}  ·  {today}")
        if modern:
            self.header_info.setText(f"{s.get('branch.name')}  ·  {today}")
        else:
            self.header_info.setText(f"<span style='font-size:13pt; font-weight:700'>{s.get('business.name')}</span>"
                                     f"&nbsp;&nbsp;·&nbsp;&nbsp;{s.get('branch.name')}&nbsp;&nbsp;·&nbsp;&nbsp;{today}")
        self.brand.setText(f"<div style='font-size:11pt; font-weight:700'>{s.get('business.name')}</div>"
                           f"<div style='font-size:9pt; font-weight:400'>{s.get('branch.name')}</div>")

    # --- diseño (la navegación alternativa y el menú solo se usan en desarrollo; ver ui/designs.py) ---
    NAV = (("Facturar", "F2", "factura"), ("Consultar", "F3", "buscar"), ("Clientes y facturas", "F4", "clientes"),
           ("Reportes", "F5", "reportes"), ("Configuración", "", "ajustes"))
    STD_ICONS = (QStyle.StandardPixmap.SP_FileIcon, QStyle.StandardPixmap.SP_FileDialogContentsView,
                 QStyle.StandardPixmap.SP_DirHomeIcon, QStyle.StandardPixmap.SP_FileDialogDetailedView,
                 QStyle.StandardPixmap.SP_FileDialogInfoView)

    @staticmethod
    def _scroll(page: QWidget) -> QScrollArea:
        """Cada pantalla se desplaza si no cabe: así la ventana entra en 1366x768 aunque la letra sea grande."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setWidget(page)
        return area

    def _shell(self) -> QWidget:
        """[barra lateral (marca + pantallas)] [cabecera (título + sede) / pantallas]. Lo extra va oculto en «clásico»."""
        shell = QWidget()
        outer = QHBoxLayout(shell)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.side_panel = QWidget()
        self.side_panel.setObjectName("lateral")
        self.side_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.side_panel.setFixedWidth(220)
        side = QVBoxLayout(self.side_panel)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        self.brand = QLabel()
        self.brand.setObjectName("marca")
        self.brand.setWordWrap(True)
        self.brand.hide()
        side.addWidget(self.brand)
        self.side_nav = QListWidget()
        self.side_nav.setObjectName("navegacion")
        side.addWidget(self.side_nav, 1)
        self.side_panel.hide()

        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        self.header_band = QWidget()
        self.header_band.setObjectName("cabecera")
        self.header_band.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        hb = QHBoxLayout(self.header_band)
        hb.setContentsMargins(0, 0, 0, 0)
        self.page_title = QLabel()
        self.page_title.setObjectName("tituloPagina")
        self.page_title.hide()
        self.header_info = QLabel()
        self.header_info.setObjectName("infoSede")
        hb.addWidget(self.page_title)
        hb.addWidget(self.header_info, 1)
        self.header_band.hide()
        content.addWidget(self.header_band)
        content.addWidget(self.tabs, 1)

        self.nav_bar = QToolBar("Pantallas")
        self.nav_bar.setObjectName("barraNav")
        self.nav_bar.setMovable(False)
        self.nav_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        group = QActionGroup(self)
        for i, (label, key, _) in enumerate(self.NAV):
            self.side_nav.addItem(QListWidgetItem(label))
            act = self.nav_bar.addAction(label)
            act.setCheckable(True)
            act.setToolTip(f"{label} ({key})" if key else label)
            group.addAction(act)
            act.triggered.connect(lambda _=False, i=i: self.tabs.setCurrentIndex(i))
        self._nav_look(designs.get(designs.CLASSIC))
        self.side_nav.currentRowChanged.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self._sync_nav)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.nav_bar.addWidget(spacer)
        self.bar_info = QLabel()
        self.bar_info.setObjectName("infoSede")
        self.nav_bar.addWidget(self.bar_info)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.nav_bar)
        self.nav_bar.hide()

        outer.addWidget(self.side_panel)
        outer.addLayout(content, 1)
        self._sync_nav(self.tabs.currentIndex())
        return shell

    def _nav_look(self, design: designs.Design):
        """Textos e iconos de la navegación según el diseño."""
        c = design.colors
        for i, (label, key, name) in enumerate(self.NAV):
            if design.line_icons:
                side_icon = icons.icon(name, c["side_text"], c.get("side_sel_text", c["side_text"]))
                bar_icon = side_icon
            else:
                side_icon = bar_icon = self.style().standardIcon(self.STD_ICONS[i])
            text = f"{label}\n{key}" if key and design.nav_keys else label
            item = self.side_nav.item(i)
            item.setText(text)
            item.setIcon(side_icon)
            item.setToolTip(key)
            act = self.nav_bar.actions()[i]
            act.setText(f"{label}  {key}" if key and design.nav_keys else label)
            act.setIcon(bar_icon)
        size = QSize(20, 20) if design.line_icons else QSize(32, 32)
        self.side_nav.setIconSize(size)
        self.nav_bar.setIconSize(QSize(18, 18) if design.line_icons else QSize(24, 24))

    def _sync_nav(self, index: int):
        if self.side_nav.currentRow() != index:
            self.side_nav.setCurrentRow(index)
        acts = self.nav_bar.actions()
        if 0 <= index < len(acts):
            acts[index].setChecked(True)
            self.page_title.setText(self.NAV[index][0])

    def _design_menu(self):
        menu = self.menuBar().addMenu("Diseño (dev)")
        group = QActionGroup(self)
        for d in designs.DESIGNS.values():
            act = menu.addAction(d.name)
            act.setCheckable(True)
            act.setChecked(d.key == designs.CLASSIC)
            act.setToolTip(d.description)
            act.setData(d.key)
            group.addAction(act)
            act.triggered.connect(lambda _=False, k=d.key: self.set_design(designs.get(k)))
        menu.setToolTipsVisible(True)
        self.design_actions = group

    def set_design(self, design: designs.Design):
        designs.apply(QApplication.instance(), design)
        self.design = design
        self.header_band.setVisible(design.header)
        self.page_title.setVisible(design.page_title)
        self.header_info.setAlignment((Qt.AlignmentFlag.AlignRight if design.page_title else Qt.AlignmentFlag.AlignLeft)
                                      | Qt.AlignmentFlag.AlignVCenter)
        self.brand.setVisible(design.page_title)
        self.side_panel.setVisible(design.nav == "lateral")
        self.nav_bar.setVisible(design.nav == "barra")
        self.tabs.tabBar().setVisible(design.nav == "pestanas")
        self.tabs.setDocumentMode(design.nav != "pestanas")
        self._nav_look(design)
        self.refresh_title()
        big = design.font_pt >= 11
        self.invoice.set_columns(design.columns, 360 if big else 300)
        self.consult.set_columns(design.columns, 640 if big else 540)
        self.reports.set_compact(design.nav == "lateral" or big)
        font = QApplication.font()
        row_h = QFontMetrics(font).height() + (16 if design.page_title else 12)
        for t in self.findChildren(QTableWidget):
            t.setAlternatingRowColors(design.alt_rows)
            t.setShowGrid(design.grid)
            if t.property("fila0") is None:
                t.setProperty("fila0", t.verticalHeader().defaultSectionSize())
            t.setFont(font)
            t.horizontalHeader().setFont(font)
            t.verticalHeader().setDefaultSectionSize(max(int(t.property("fila0")), row_h) if design.font_pt
                                                     else int(t.property("fila0")))
        for act in getattr(self, "design_actions", QActionGroup(self)).actions():
            act.setChecked(act.data() == design.key)
        if designs.dev_mode():
            self.status(f"Diseño: {design.name}")

    def status(self, text: str):
        self.statusBar().showMessage(text, 8000)

    def go(self, index: int, focus: QWidget | None):
        self.tabs.setCurrentIndex(index)
        if focus is not None:
            focus.setFocus()

    def tab_changed(self, index: int):
        w = self.tabs.widget(index).widget()
        if w is self.clients:
            self.clients.refresh()
        if w is self.reports:
            self.reports.generate()  # como la v1: al entrar ya se ve el estado actual (y el último periodo)
        if w is not self.settings_tab:
            self.settings_tab.lock()

    def open_bill(self, bill_id):
        if bill_id is not None:
            self.tabs.setCurrentIndex(1)
            self.consult.load(bill_id)

    def reload_all(self):
        self.invoice.reload_services()
        self.settings_tab.load()
        self.refresh_title()

    def print_bill(self, bill: Bill, copies: int | None = None, titles: list[str] | None = None):
        from gcc.printing.printer import PrintError

        try:
            for msg in self.ctx.printer.print_bill(bill, copies, titles):
                self.status(msg)
        except PrintError as e:
            error(self, f"La factura quedó guardada, pero no se pudo imprimir:\n{e}\n\nPuede reimprimir desde Consultar.")

    # --- actualizaciones ---
    def check_updates_async(self):
        url = self.ctx.settings.get("update.url")
        if not url:
            return

        def work():
            rel = updater.check(url, __version__)
            if rel:
                self._upd.found.emit(rel)

        threading.Thread(target=work, daemon=True).start()

    def offer_update(self, rel: updater.Release):
        self.status(f"Hay una actualización disponible: {rel.version} (Configuración > Buscar actualización)")

    def install_and_quit(self, installer: Path, version: str):
        backup.labeled_backup(self.ctx.con, self.ctx.paths.backups, f"antes-de-{version}")
        updater.launch_installer(installer)
        QApplication.instance().quit()

    def closeEvent(self, event):  # noqa: N802
        if self.invoice.items and not confirm(self, "Hay una factura sin generar. ¿Cerrar de todas formas?"):
            event.ignore()
            return
        event.accept()
