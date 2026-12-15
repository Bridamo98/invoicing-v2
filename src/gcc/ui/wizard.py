"""Asistente de primera ejecución: sede nueva, migrar desde la v1 o restaurar un respaldo."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from gcc.context import AppContext
from gcc.db import legacy
from gcc.db.settings import PRINTER_MODES
from gcc.platform import current as platform
from gcc.services import setup
from gcc.ui.common import error, guarded, info

NEW, MIGRATE, RESTORE = 0, 1, 2
P_MODE, P_SOURCE, P_BUSINESS, P_BRANCH, P_PRINTER = range(5)


def _file_row(parent: QWidget, edit: QLineEdit, title: str, filt: str = "Base de datos (*.db *.sqlite);;Todos (*)"):
    btn = QPushButton("Buscar…")
    btn.clicked.connect(lambda: edit.setText(QFileDialog.getOpenFileName(parent, title, "", filt)[0] or edit.text()))
    row = QHBoxLayout()
    row.addWidget(edit)
    row.addWidget(btn)
    return row


class ModePage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Bienvenido a GC&C")
        self.setSubTitle("¿Cómo quiere empezar en este computador?")
        lay = QVBoxLayout(self)
        self.group = QButtonGroup(self)
        for i, text in enumerate([
            "Sede nueva (base vacía; opcionalmente copiar clientes de otra sede)",
            "Migrar desde el sistema anterior (archivo .db de la versión 1)",
            "Restaurar un respaldo de esta versión (archivo .db)",
        ]):
            rb = QRadioButton(text)
            rb.setChecked(i == 0)
            self.group.addButton(rb, i)
            lay.addWidget(rb)
        lay.addStretch()

    def mode(self) -> int:
        return self.group.checkedId()


class SourcePage(QWizardPage):
    def __init__(self, wiz: SetupWizard):
        super().__init__()
        self.wiz = wiz
        self.form = QFormLayout(self)
        self.file = QLineEdit()
        self.form.addRow("Archivo:", _file_row(self, self.file, "Elegir base de datos"))
        self.copy_clients = QCheckBox("Copiar solo los clientes de ese archivo (sin facturas)")
        self.form.addRow("", self.copy_clients)
        self.next_number = QSpinBox()
        self.next_number.setRange(1, 99_999_999)
        self.next_number.setValue(1)
        self.form.addRow("Primera factura número:", self.next_number)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.form.addRow(self.detail)
        self.file.textChanged.connect(self._inspect)

    def initializePage(self):  # noqa: N802
        mode = self.wiz.mode_page.mode()
        titles = {
            NEW: ("Sede nueva", "Opcional: archivo de otra sede para copiar sus clientes."),
            MIGRATE: ("Migrar desde la versión anterior",
                      "Elija el archivo de la v1 (p. ej. migration_test.db). Se guarda una copia intacta."),
            RESTORE: ("Restaurar respaldo", "Elija un respaldo de esta versión. Se restaura con su configuración."),
        }
        self.setTitle(titles[mode][0])
        self.setSubTitle(titles[mode][1])
        self.copy_clients.setVisible(mode == NEW)
        self.next_number.setEnabled(mode == NEW)
        self.form.labelForField(self.next_number).setEnabled(mode == NEW)
        self._inspect()

    def _inspect(self):
        path = Path(self.file.text().strip())
        if not self.file.text().strip():
            self.detail.setText("")
            return
        kind = legacy.detect(path) if path.exists() else "no existe"
        self.detail.setText(f"Tipo de archivo: {kind}")

    def validatePage(self) -> bool:  # noqa: N802
        mode = self.wiz.mode_page.mode()
        text = self.file.text().strip()
        if mode == NEW and not (text and self.copy_clients.isChecked()):
            return True
        kind = legacy.detect(Path(text)) if text and Path(text).exists() else "no existe"
        expected = {NEW: ("v1", "v2"), MIGRATE: ("v1",), RESTORE: ("v2",)}[mode]
        if kind not in expected:
            error(self, f"El archivo no sirve para esta opción (tipo detectado: {kind}).")
            return False
        return True

    def nextId(self) -> int:  # noqa: N802
        return -1 if self.wiz.mode_page.mode() == RESTORE else P_BUSINESS


class BusinessPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Datos del negocio")
        self.setSubTitle("Aparecen en cada recibo. Se pueden cambiar después en Configuración.")
        form = QFormLayout(self)
        self.fields: dict[str, QLineEdit] = {}
        for key, label in [("name", "Nombre *"), ("subtitle", "Subtítulo"), ("address", "Dirección"),
                           ("phone", "Teléfono"), ("nit", "NIT")]:
            self.fields[key] = QLineEdit()
            form.addRow(label + ":", self.fields[key])
        self.fields["subtitle"].setText("LAVANDERÍA Y TINTORERÍA")
        self.footer = QLineEdit("Gracias por su confianza")
        self.conditions = QPlainTextEdit()
        self.conditions.setMaximumHeight(70)
        form.addRow("Pie del recibo:", self.footer)
        form.addRow("Condiciones:", self.conditions)
        self.registerField("business_name*", self.fields["name"])


class BranchPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Sede y seguridad")
        form = QFormLayout(self)
        self.branch_id = QSpinBox()
        self.branch_id.setRange(1, 999)
        self.branch_name = QLineEdit()
        self.prefix = QLineEdit()
        self.prefix.setMaxLength(6)
        self.prefix.setPlaceholderText("p. ej. S2 (vacío = sin prefijo)")
        self.pin1 = QLineEdit()
        self.pin2 = QLineEdit()
        for p in (self.pin1, self.pin2):
            p.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Número de sede:", self.branch_id)
        form.addRow("Nombre de la sede:", self.branch_name)
        form.addRow("Prefijo de factura:", self.prefix)
        form.addRow("PIN de administrador:", self.pin1)
        form.addRow("Repetir PIN:", self.pin2)
        form.addRow(QLabel("El PIN protege anulaciones, configuración y restauraciones (mínimo 4 dígitos)."))

    def validatePage(self) -> bool:  # noqa: N802
        if self.pin1.text() != self.pin2.text():
            error(self, "Los PIN no coinciden")
            return False
        if self.pin1.text() and (len(self.pin1.text()) < 4 or not self.pin1.text().isdigit()):
            error(self, "El PIN debe tener al menos 4 dígitos")
            return False
        if not self.pin1.text():
            error(self, "Defina un PIN de administrador")
            return False
        return True


class PrinterPage(QWizardPage):
    def __init__(self, wiz: SetupWizard):
        super().__init__()
        self.wiz = wiz
        self.setTitle("Impresora")
        self.setSubTitle("Pruebe la impresión antes de terminar.")
        form = QFormLayout(self)
        self.mode = QComboBox()
        for key, label in PRINTER_MODES.items():
            self.mode.addItem(label, key)
        self.printer = QComboBox()
        self.printer.setEditable(True)
        printers = platform.list_printers()
        self.printer.addItems(printers)
        default = platform.default_printer()
        if default:
            self.printer.setCurrentText(default)
        if not printers:
            self.mode.setCurrentIndex(list(PRINTER_MODES).index("file"))
        self.width = QComboBox()
        self.width.addItem("80 mm (576 puntos)", "576")
        self.width.addItem("58 mm (384 puntos)", "384")
        self.host = QLineEdit()
        self.host.setPlaceholderText("IP, solo para impresora de red")
        self.copies = QSpinBox()
        self.copies.setRange(1, 2)
        self.copies.setValue(2)
        auto = QPushButton("Revisar e instalar la impresora automáticamente…")
        auto.setStyleSheet("font-weight: bold; padding: 6px;")
        auto.setProperty("rol", "primario")
        auto.clicked.connect(self.auto_setup)
        form.addRow(auto)
        test = QPushButton("Imprimir prueba")
        test.clicked.connect(self.test_print)
        form.addRow("Modo:", self.mode)
        form.addRow("Impresora:", self.printer)
        form.addRow("Papel:", self.width)
        form.addRow("IP de red:", self.host)
        form.addRow("Copias (recibo + copia):", self.copies)
        form.addRow(test)
        self.load_from_settings()

    def load_from_settings(self):
        """Si el asistente de impresora ya corrió (por ejemplo desde el instalador), usar lo que dejó."""
        s = self.wiz.ctx.settings
        if s.get("printer.name") and s.get("printer.mode") != "file":
            self.mode.setCurrentIndex(max(0, self.mode.findData(s.get("printer.mode"))))
            if self.printer.findText(s.get("printer.name")) < 0:
                self.printer.addItem(s.get("printer.name"))
            self.printer.setCurrentText(s.get("printer.name"))
            self.width.setCurrentIndex(max(0, self.width.findData(s.get("printer.width_dots"))))

    @guarded
    def auto_setup(self):
        from gcc.ui.printer_assistant import PrinterAssistant

        PrinterAssistant(self.wiz.ctx, self).exec()
        self.printer.clear()
        self.printer.addItems(platform.list_printers())
        self.load_from_settings()
        if self.wiz.ctx.settings.get("printer.mode") == "file":
            self.mode.setCurrentIndex(max(0, self.mode.findData("file")))

    def values(self) -> dict[str, str]:
        width = self.width.currentData()
        return {
            "mode": self.mode.currentData(),
            "name": self.printer.currentText().strip(),
            "width_dots": width,
            "columns": "48" if width == "576" else "32",
            "host": self.host.text().strip(),
        }

    @guarded
    def test_print(self):
        self.wiz.ctx.settings.set_many({f"printer.{k}": v for k, v in self.values().items()})
        info(self, self.wiz.ctx.printer.print_test())


class SetupWizard(QWizard):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Configuración inicial de GC&C")
        self.setOption(QWizard.WizardOption.NoBackButtonOnLastPage, False)
        self.mode_page = ModePage()
        self.source_page = SourcePage(self)
        self.business_page = BusinessPage()
        self.branch_page = BranchPage()
        self.printer_page = PrinterPage(self)
        for pid, page in [(P_MODE, self.mode_page), (P_SOURCE, self.source_page), (P_BUSINESS, self.business_page),
                          (P_BRANCH, self.branch_page), (P_PRINTER, self.printer_page)]:
            self.setPage(pid, page)
        self.resize(640, 480)
        self.result_text = ""

    def branch_setup(self) -> setup.BranchSetup:
        b, br = self.business_page, self.branch_page
        return setup.BranchSetup(
            business_name=b.fields["name"].text(),
            branch_id=br.branch_id.value(),
            branch_name=br.branch_name.text(),
            prefix=br.prefix.text(),
            pin=br.pin1.text(),
            business={k: w.text().strip() for k, w in b.fields.items() if k != "name"},
            ticket={"footer": b.footer.text().strip(), "conditions": b.conditions.toPlainText().strip(),
                    "copies": str(self.printer_page.copies.value())},
            printer=self.printer_page.values(),
        )

    def accept(self):
        if self.run():
            info(self, self.result_text)
            super().accept()

    @guarded
    def _run(self) -> bool:
        mode = self.mode_page.mode()
        path_text = self.source_page.file.text().strip()
        if mode == RESTORE:
            saved = self.ctx.restore(Path(path_text))
            if not self.ctx.settings.configured:
                self.ctx.settings.set("setup.completed", "1")
            self.result_text = f"Respaldo restaurado.\nLa base anterior quedó en:\n{saved}"
            return True
        cfg = self.branch_setup()
        if mode == MIGRATE:
            rep = setup.migrate_v1(self.ctx.con, self.ctx.settings, cfg, Path(path_text), self.ctx.paths)
            warn = "\n".join(rep.warnings[:15])
            self.result_text = "Migración completa.\n\n" + rep.summary() + (f"\n\nAdvertencias:\n{warn}" if warn else "")
            return True
        clients = Path(path_text) if path_text and self.source_page.copy_clients.isChecked() else None
        copied = setup.new_branch(self.ctx.con, self.ctx.settings, cfg,
                                  next_number=self.source_page.next_number.value(), clients_from=clients)
        self.result_text = f"Sede lista.\nClientes copiados: {copied}"
        return True

    def run(self) -> bool:
        return bool(self._run())
