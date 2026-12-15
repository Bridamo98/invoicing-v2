"""Piezas compartidas de la interfaz."""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable, Sequence

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QImage, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gcc.core import money
from gcc.core.rules import BillingError
from gcc.db.settings import Settings
from gcc.services.security import verify_pin

log = logging.getLogger(__name__)


class MoneyEdit(QLineEdit):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setValidator(QRegularExpressionValidator(QRegularExpression(r"[\d.$ ]{0,15}"), self))
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setPlaceholderText("$0")
        self.editingFinished.connect(lambda: self.setValue(self.value()))

    def value(self) -> int:
        return money.parse(self.text())

    def setValue(self, value: int) -> None:  # noqa: N802 (estilo Qt)
        self.setText(money.fmt(value) if value else "")


def info(parent: QWidget | None, text: str) -> None:
    QMessageBox.information(parent, "GC&C", text)


def error(parent: QWidget | None, text: str) -> None:
    QMessageBox.warning(parent, "GC&C", text)


def confirm(parent: QWidget | None, text: str) -> bool:
    return QMessageBox.question(parent, "GC&C", text) == QMessageBox.StandardButton.Yes


def ask_pin(parent: QWidget | None, settings: Settings, reason: str = "Acción protegida") -> bool:
    stored = settings.get("admin.pin_hash")
    if not stored:
        return True
    pin, ok = QInputDialog.getText(parent, "PIN de administrador", f"{reason}\nIngrese el PIN:",
                                   QLineEdit.EchoMode.Password)
    if not ok:
        return False
    if verify_pin(pin, stored):
        return True
    error(parent, "PIN incorrecto")
    return False


def guarded(fn: Callable) -> Callable:
    """Muestra los errores de negocio/impresión al usuario en vez de cerrar el programa."""

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        from gcc.printing.printer import PrintError
        from gcc.services.setup import SetupError

        try:
            return fn(self, *args, **kwargs)
        except (BillingError, PrintError, SetupError, ValueError) as e:
            error(self, str(e))
        except Exception as e:  # registrado y mostrado; el programa sigue abierto
            log.exception("Error en %s", fn.__name__)
            error(self, f"Error inesperado: {e}\nDetalle en la carpeta de datos/logs.")
        return None

    return wrapper


def make_table(headers: Sequence[str], parent: QWidget | None = None) -> QTableWidget:
    t = QTableWidget(0, len(headers), parent)
    t.setHorizontalHeaderLabels(list(headers))
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def fill_table(table: QTableWidget, rows: Sequence[Sequence[object]], data: Sequence[object] | None = None) -> None:
    table.setRowCount(0)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QTableWidgetItem("" if value is None else str(value))
            if isinstance(value, str) and value.startswith(("$", "-$")):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if c == 0 and data is not None:
                item.setData(Qt.ItemDataRole.UserRole, data[r])
            table.setItem(r, c, item)


def row_data(table: QTableWidget) -> object | None:
    row = table.currentRow()
    if row < 0 or table.item(row, 0) is None:
        return None
    return table.item(row, 0).data(Qt.ItemDataRole.UserRole)


def show_image(parent: QWidget | None, img: QImage, title: str = "Vista previa") -> None:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    area = QScrollArea()
    label = QLabel()
    label.setPixmap(QPixmap.fromImage(img))
    area.setWidget(label)
    area.setMinimumSize(min(img.width() + 30, 640), 600)
    lay.addWidget(area)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dlg.reject)
    lay.addWidget(buttons)
    dlg.exec()
