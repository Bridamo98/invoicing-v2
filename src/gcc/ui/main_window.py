"""Ventana principal: Facturar, Consultar, Clientes, Reportes y Configuración (funcional, sin estilo)."""

from __future__ import annotations

import logging
import threading
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QTabWidget,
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
from gcc.services.billing import Bill
from gcc.services.security import hash_pin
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


# ----------------------------------------------------------------------------- Facturar
class InvoiceTab(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)

        client = QGroupBox("Cliente")
        cf = QFormLayout(client)
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("Teléfono (Enter para buscar)")
        self.name = QLineEdit()
        self.client_state = QLabel("")
        cf.addRow("Teléfono:", self.phone)
        cf.addRow("Nombre:", self.name)
        cf.addRow("", self.client_state)
        lay.addWidget(client)

        items = QGroupBox("Artículos")
        il = QVBoxLayout(items)
        row = QHBoxLayout()
        self.qty = QSpinBox()
        self.qty.setRange(1, 999)
        self.service = QComboBox()
        self.description = QLineEdit()
        self.description.setPlaceholderText("Descripción")
        self.value = MoneyEdit()
        add = QPushButton("Agregar (Enter)")
        for w, label in ((self.qty, "Cant"), (self.service, "Servicio"), (self.description, None),
                         (self.value, "Valor")):
            if label:
                row.addWidget(QLabel(label))
            row.addWidget(w, 3 if w is self.description else 1)
        row.addWidget(add)
        il.addLayout(row)
        self.table = make_table(["Cant", "Servicio", "Descripción", "Valor"])
        il.addWidget(self.table)
        remove = QPushButton("Quitar artículo seleccionado")
        il.addWidget(remove, alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(items, 1)

        totals = QHBoxLayout()
        self.total = QLabel("$0")
        self.deposit = MoneyEdit()
        self.balance = QLabel("$0")
        self.create_btn = QPushButton("Generar e imprimir (F9)")
        for w, label in ((self.total, "Total:"), (self.deposit, "Abono:"), (self.balance, "Saldo:")):
            totals.addWidget(QLabel(label))
            totals.addWidget(w)
        totals.addStretch()
        totals.addWidget(self.create_btn)
        lay.addLayout(totals)

        self.items: list[ItemInput] = []
        self.phone.returnPressed.connect(self.lookup_client)
        self.phone.editingFinished.connect(self.lookup_client)
        self.service.currentIndexChanged.connect(self.suggest_price)
        for w in (self.description, self.value):
            w.returnPressed.connect(self.add_item)
        add.clicked.connect(self.add_item)
        remove.clicked.connect(self.remove_item)
        self.deposit.textChanged.connect(self.update_totals)
        self.create_btn.clicked.connect(self.create)
        self.reload_services()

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

    def add_item(self):
        if not self.service.currentText():
            return
        item = ItemInput(self.qty.value(), self.service.currentText(), self.description.text().strip(),
                         self.value.value())
        self.items.append(item)
        self.qty.setValue(1)
        self.description.clear()
        self.value.clear()
        self.refresh()
        self.description.setFocus()

    def remove_item(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.items):
            del self.items[r]
            self.refresh()

    def refresh(self):
        fill_table(self.table, [(i.qty, i.service, i.description, money.fmt(i.value)) for i in self.items])
        self.update_totals()

    def update_totals(self):
        total = sum(i.value for i in self.items)
        self.total.setText(money.fmt(total))
        self.balance.setText(money.fmt(total - self.deposit.value()))

    @guarded
    def create(self):
        if self.description.text().strip() or self.value.value():
            self.add_item()  # lo que quedó escrito sin agregar
        b = self.win.ctx.billing
        bid = b.create_bill(self.phone.text(), self.name.text(), list(self.items), self.deposit.value())
        bill = b.get(bid)
        self.clear()
        self.win.status(f"Factura {bill.number} creada")
        self.win.print_bill(bill)

    def clear(self):
        self.items.clear()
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
        self.by_phone = QLineEdit()
        self.by_phone.setPlaceholderText("…o teléfono: facturas abiertas")
        top.addWidget(self.search, 2)
        top.addWidget(self.by_phone, 1)
        lay.addLayout(top)
        self.open_list = make_table(["Factura", "Fecha", "Total", "Saldo", "Estado"])
        self.open_list.setMaximumHeight(130)
        self.open_list.hide()
        lay.addWidget(self.open_list)

        self.header = QLabel("Busque una factura")
        self.header.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.header)
        self.items = make_table(["Entregar", "Cant", "Servicio", "Descripción", "Valor", "Entregado"])
        lay.addWidget(self.items, 2)
        self.payments = make_table(["Fecha", "Tipo", "Valor"])
        self.payments.setMaximumHeight(120)
        lay.addWidget(self.payments)

        actions = QGridLayout()
        self.pay_amount = MoneyEdit()
        pay = QPushButton("Abonar")
        self.deliver_amount = MoneyEdit()
        deliver_sel = QPushButton("Entregar seleccionados")
        deliver_all = QPushButton("Entregar todo y saldar")
        reprint = QPushButton("Reimprimir (Ctrl+P)")
        preview = QPushButton("Vista previa")
        pdf = QPushButton("Guardar PDF")
        void = QPushButton("Anular…")
        actions.addWidget(QLabel("Abono:"), 0, 0)
        actions.addWidget(self.pay_amount, 0, 1)
        actions.addWidget(pay, 0, 2)
        actions.addWidget(QLabel("Pago al entregar:"), 1, 0)
        actions.addWidget(self.deliver_amount, 1, 1)
        actions.addWidget(deliver_sel, 1, 2)
        actions.addWidget(deliver_all, 1, 3)
        for i, b in enumerate((reprint, preview, pdf, void)):
            actions.addWidget(b, 2, i)
        lay.addLayout(actions)

        self.search.returnPressed.connect(self.do_search)
        self.by_phone.returnPressed.connect(self.do_phone)
        self.open_list.cellDoubleClicked.connect(lambda *_: self.load(row_data(self.open_list)))
        pay.clicked.connect(self.pay)
        deliver_sel.clicked.connect(self.deliver_selected)
        deliver_all.clicked.connect(self.deliver_all)
        reprint.clicked.connect(self.reprint)
        preview.clicked.connect(self.preview)
        pdf.clicked.connect(self.save_pdf)
        void.clicked.connect(self.void)
        self.actions_widgets = [pay, deliver_sel, deliver_all, reprint, preview, pdf, void]
        self.set_enabled(False)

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
            f"<b>Factura {b.number}</b> — {b.status_label}{extra}<br>"
            f"Cliente: <b>{b.client_name}</b> ({b.phone}) — Creada: {dates.show(b.created_at)} — "
            f"Entregada: {dates.show(b.delivered_at)}<br>"
            f"Total: <b>{money.fmt(b.total)}</b> — Pagado: {money.fmt(b.paid)} — Saldo: <b>{money.fmt(b.balance)}</b>"
        )
        self.items.setRowCount(len(b.items))
        for r, it in enumerate(b.items):
            check = QTableWidgetItem()
            if it.delivered_at is None and b.status not in ("VOID", "DELIVERED"):
                check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                check.setCheckState(Qt.CheckState.Unchecked)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled)
            check.setData(Qt.ItemDataRole.UserRole, it.id)
            self.items.setItem(r, 0, check)
            for c, v in enumerate((it.qty, it.service, it.description, money.fmt(it.value),
                                   dates.show(it.delivered_at)), start=1):
                self.items.setItem(r, c, QTableWidgetItem(str(v)))
        fill_table(self.payments, [(dates.show(p.created_at), KIND_LABELS[p.kind], money.fmt(p.amount))
                                   for p in b.payments])
        self.pay_amount.clear()
        self.deliver_amount.setValue(b.balance)
        self.set_enabled(True)

    def selected_items(self) -> list[int]:
        ids = []
        for r in range(self.items.rowCount()):
            it = self.items.item(r, 0)
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState() == Qt.CheckState.Checked:
                ids.append(int(it.data(Qt.ItemDataRole.UserRole)))
        return ids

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
            self.win.print_bill(self.win.ctx.billing.get(self.bill.id), copies=1)

    @guarded
    def preview(self):
        show_image(self, self.win.ctx.printer.bill_image(self.win.ctx.billing.get(self.bill.id)))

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


# ----------------------------------------------------------------------------- Clientes
class ClientsTab(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por teléfono o nombre")
        lay.addWidget(self.search)
        self.table = make_table(["Teléfono", "Nombre", "Facturas", "Abiertas"])
        lay.addWidget(self.table, 2)
        row = QHBoxLayout()
        edit = QPushButton("Editar cliente…")
        row.addWidget(edit)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(QLabel("Facturas del cliente (doble clic para abrir):"))
        self.bills = make_table(["Factura", "Fecha", "Total", "Pagado", "Estado"])
        lay.addWidget(self.bills, 1)
        self.timer = QTimer(self, singleShot=True, interval=200)
        self.timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda: self.timer.start())
        self.table.itemSelectionChanged.connect(self.show_bills)
        self.bills.cellDoubleClicked.connect(lambda *_: self.win.open_bill(row_data(self.bills)))
        edit.clicked.connect(self.edit)

    def refresh(self):
        rows = self.win.ctx.billing.search_clients(self.search.text())
        fill_table(self.table, [(r["phone"], r["name"], r["bills"], r["open_bills"]) for r in rows],
                   [dict(r) for r in rows])

    def show_bills(self):
        c = row_data(self.table)
        if not c:
            return
        rows = self.win.ctx.billing.list_bills(client_id=c["id"])
        fill_table(self.bills, [
            (self.win.ctx.billing.number(r["id"]), dates.show(r["created_at"]), money.fmt(r["total"]),
             money.fmt(r["paid"]), STATUS_LABELS[r["status"]]) for r in rows
        ], [r["id"] for r in rows])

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
        self.win.ctx.billing.update_client(c["id"], phone, name)
        self.refresh()


# ----------------------------------------------------------------------------- Reportes
class ReportsTab(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.report: reports.PeriodReport | None = None
        self.state: reports.CurrentState | None = None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.kind = QComboBox()
        for k, label in dates.RANGE_LABELS.items():
            self.kind.addItem(label, k)
        self.kind.addItem("Personalizado", "custom")
        self.first = QDateEdit(QDate.currentDate())
        self.last = QDateEdit(QDate.currentDate())
        for d in (self.first, self.last):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd/MM/yyyy")
        gen = QPushButton("Generar")
        prn = QPushButton("Imprimir cierre")
        unc = QPushButton("Sin reclamar…")
        cons = QPushButton("Consolidado de sedes…")
        for w in (QLabel("Periodo:"), self.kind, QLabel("Desde:"), self.first, QLabel("Hasta:"), self.last, gen, prn,
                  unc, cons):
            top.addWidget(w)
        top.addStretch()
        lay.addLayout(top)
        self.summary = QLabel()
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.summary)
        self.table = make_table(["Factura", "Fecha", "Cliente", "Total", "Estado"])
        lay.addWidget(self.table, 1)
        gen.clicked.connect(self.generate)
        prn.clicked.connect(self.print_report)
        unc.clicked.connect(self.show_unclaimed)
        cons.clicked.connect(self.consolidated)
        self.table.cellDoubleClicked.connect(lambda *_: self.win.open_bill(row_data(self.table)))
        self.kind.currentIndexChanged.connect(self.toggle_dates)
        self.toggle_dates()

    def toggle_dates(self):
        custom = self.kind.currentData() == "custom"
        self.first.setEnabled(custom)
        self.last.setEnabled(custom)

    def range(self) -> tuple[date, date]:
        if self.kind.currentData() == "custom":
            return dates.custom_range(self.first.date().toPython(), self.last.date().toPython())
        return dates.date_range(self.kind.currentData(), self.win.ctx.clock().date())

    @guarded
    def generate(self):
        con = self.win.ctx.con
        r = self.report = reports.period(con, self.range())
        r.branch = self.win.ctx.settings.get("branch.name")
        s = self.state = reports.current_state(con, self.win.ctx.clock().date(),
                                               self.win.ctx.settings.get_int("reports.unclaimed_days", 30))
        self.summary.setText(
            f"<b>{r.label}</b><br>"
            f"Facturas: {r.bills_count} por {money.fmt(r.bills_total)} — Prendas recibidas: {r.items_received} — "
            f"Entregadas: {r.items_delivered} — Anuladas: {r.voided_count}<br>"
            f"Abonos: {money.fmt(r.deposits)} — Pagos al entregar: {money.fmt(r.balances)} — "
            f"Devoluciones: {money.fmt(r.refunds)} — <b>Dinero recibido: {money.fmt(r.cash_total)}</b><br>"
            f"Hoy: {s.pending_bills} facturas pendientes, {s.pending_items} prendas por entregar, "
            f"por cobrar {money.fmt(s.receivable)}, {s.unclaimed_bills} sin reclamar &gt;{s.unclaimed_days} días"
        )
        fill_table(self.table, [
            (self.win.ctx.billing.number(b[0]), dates.show(b[1]), b[2], money.fmt(b[3]), STATUS_LABELS[b[4]])
            for b in r.bills
        ], [b[0] for b in r.bills])

    @guarded
    def print_report(self):
        if self.report is None:
            self.generate()
        self.win.status(self.win.ctx.printer.print_report(self.report, self.state))

    def show_unclaimed(self):
        days = self.win.ctx.settings.get_int("reports.unclaimed_days", 30)
        rows = reports.unclaimed(self.win.ctx.con, self.win.ctx.clock().date(), days)
        fill_table(self.table, [(self.win.ctx.billing.number(r["id"]), dates.show(r["created_at"]),
                                 f"{r['name']} ({r['phone']})", money.fmt(r["total"]), "Sin reclamar")
                                for r in rows], [r["id"] for r in rows])
        self.summary.setText(f"<b>{len(rows)} facturas sin reclamar hace más de {days} días</b>")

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
            ("Guardar cambios", self.save), ("Imprimir prueba", self.test_print), ("Cargar logo…", self.load_logo),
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
            self, "Servicios", "Un servicio por línea: nombre;precio sugerido;activo(si/no)", current)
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
                         (self.clients, "Clientes (F4)"), (self.reports, "Reportes (F5)"),
                         (self.settings_tab, "Configuración")):
            self.tabs.addTab(w, label)
        self.setCentralWidget(self.tabs)
        self.resize(1200, 720)
        self.refresh_title()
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

    def status(self, text: str):
        self.statusBar().showMessage(text, 8000)

    def go(self, index: int, focus: QWidget | None):
        self.tabs.setCurrentIndex(index)
        if focus is not None:
            focus.setFocus()

    def tab_changed(self, index: int):
        if self.tabs.widget(index) is self.clients:
            self.clients.refresh()
        if self.tabs.widget(index) is not self.settings_tab:
            self.settings_tab.lock()

    def open_bill(self, bill_id):
        if bill_id is not None:
            self.tabs.setCurrentWidget(self.consult)
            self.consult.load(bill_id)

    def reload_all(self):
        self.invoice.reload_services()
        self.settings_tab.load()
        self.refresh_title()

    def print_bill(self, bill: Bill, copies: int | None = None):
        from gcc.printing.printer import PrintError

        try:
            for msg in self.ctx.printer.print_bill(bill, copies):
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
