"""Asistente de impresora: un botón revisa el equipo y guía paso a paso hasta imprimir un recibo de prueba."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gcc.context import AppContext
from gcc.core.printer_plan import Plan, Scan, is_virtual
from gcc.printing import assistant
from gcc.ui.common import error, guarded

ICONS = {"lista": "✅", "instalar": "🛠️", "desconectada": "🔌", "sin-impresora": "🖨️"}
PRIMARY = {
    "lista": "Configurar e imprimir prueba",
    "instalar": "Instalar impresora",
    "desconectada": "Revisar de nuevo",
    "sin-impresora": "Revisar de nuevo",
}


class Busy:
    def __enter__(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()

    def __exit__(self, *exc):
        QApplication.restoreOverrideCursor()


class PrinterAssistant(QDialog):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None, *, autostart: bool = True):
        super().__init__(parent)
        self.ctx = ctx
        self.plan: Plan | None = None
        self.scan: Scan | None = None
        self.done_ok = False
        self.setWindowTitle("Revisar impresora")
        self.resize(560, 360)

        lay = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.title.setWordWrap(True)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setStyleSheet("color: gray;")
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.title)
        lay.addWidget(self.message)
        lay.addStretch()
        lay.addWidget(self.details)

        row = QHBoxLayout()
        self.file_btn = QPushButton("Seguir sin impresora")
        self.file_btn.setToolTip("Los recibos se guardan como imagen en la carpeta de datos")
        self.file_btn.clicked.connect(self.use_file_mode)
        self.retry_btn = QPushButton("Revisar de nuevo")
        self.retry_btn.clicked.connect(self.refresh)
        self.primary_btn = QPushButton()
        self.primary_btn.setDefault(True)
        self.primary_btn.setProperty("rol", "primario")
        self.primary_btn.clicked.connect(self.primary)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.close_dialog)
        row.addWidget(self.file_btn)
        row.addStretch()
        row.addWidget(self.retry_btn)
        row.addWidget(self.primary_btn)
        row.addWidget(close)
        lay.addLayout(row)

        if autostart:
            self.refresh()

    # --- revisión ---
    @guarded
    def refresh(self):
        with Busy():
            self.plan, self.scan = assistant.check(self.ctx.settings)
        self.show_plan()

    def show_plan(self):
        p, scan = self.plan, self.scan
        assert p is not None and scan is not None
        self.title.setText(f"{ICONS.get(p.status, '')} {p.title}")
        self.message.setText(p.message)
        self.primary_btn.setText(PRIMARY[p.status])
        self.retry_btn.setVisible(p.status in {"lista", "instalar"})
        self.file_btn.setVisible(p.status != "lista")
        queues = [f"{x.name} ({x.port}{', sin conexión' if x.offline else ''})"
                  for x in scan.printers if not is_virtual(x)]
        usb = [f"{d.port} {d.description or ''} — {'conectada' if d.present else 'desconectada'}" for d in scan.usb]
        com = [f"{d.port} {d.description or ''} — {'conectado' if d.present else 'desconectado'}"
               for d in scan.serial]
        self.details.setText(
            "Impresoras en Windows: " + (", ".join(queues) or "ninguna")
            + "<br>Dispositivos USB de impresión: " + ("; ".join(usb) or "ninguno")
            + ("<br>Puertos COM de equipos USB: " + "; ".join(com) if com else "")
        )

    # --- acciones ---
    @guarded
    def primary(self):
        p = self.plan
        if p is None or p.status in {"desconectada", "sin-impresora"}:
            self.refresh()
            return
        if p.status == "instalar":
            with Busy():
                assistant.install(p)
                self.plan, self.scan = assistant.check(self.ctx.settings)
            self.show_plan()
            if self.plan.status != "lista":
                error(self, "La impresora se instaló pero Windows aún no la muestra lista. Pulse «Revisar de nuevo».")
                return
        self.configure_and_test(self.plan.printer)

    def configure_and_test(self, printer: str):
        if self.plan and self.plan.set_online:
            assistant.set_online(printer)
        width = self.ctx.settings.get("printer.width_dots") or "576"
        for mode in ("image", "text"):
            assistant.apply(self.ctx.settings, printer, mode, width)
            with Busy():
                msg = self.ctx.printer.print_test()
            answer = self.ask_result(msg, mode)
            if answer == "ok":
                self.finish(f"Listo. Los recibos saldrán por «{printer}».")
                return
            if answer == "58":
                width = "384"
                assistant.apply(self.ctx.settings, printer, mode, width)
                with Busy():
                    self.ctx.printer.print_test()
                if self.ask_result("Se imprimió de nuevo para papel de 58 mm.", mode) == "ok":
                    self.finish(f"Listo. «{printer}» quedó con papel de 58 mm.")
                    return
                width = "576"
            if answer == "nada":
                break
        error(self, "La impresora quedó configurada pero la prueba no salió bien.\n\n"
                    "Revise que tenga papel y la tapa cerrada, apáguela y enciéndala, y pulse «Revisar de nuevo». "
                    "Si sigue igual, en Configuración puede probar el modo «Driver de Windows».")
        self.refresh()

    def ask_result(self, msg: str, mode: str) -> str:
        box = QMessageBox(self)
        box.setWindowTitle("Recibo de prueba")
        box.setText(f"{msg}\n\n¿Salió el recibo de prueba completo y legible?")
        ok = box.addButton("Sí, salió bien", QMessageBox.ButtonRole.YesRole)
        cut = box.addButton("Salió cortado (papel de 58 mm)", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Salió raro o lento" if mode == "image" else "Salió mal", QMessageBox.ButtonRole.NoRole)
        none = box.addButton("No salió nada", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(ok)
        box.exec()
        clicked = box.clickedButton()
        if clicked is ok:
            return "ok"
        if clicked is cut:
            return "58"
        if clicked is none:
            return "nada"
        return "mal"

    @guarded
    def use_file_mode(self):
        self.ctx.settings.set_many({"printer.mode": "file"})
        self.finish("Sin impresora: los recibos se guardarán como imagen en la carpeta de datos. "
                    "Puede volver a este asistente cuando conecte la impresora.")

    def finish(self, text: str):
        self.done_ok = True
        QMessageBox.information(self, "Impresora", text)
        self.accept()

    def close_dialog(self):
        if self.done_ok:
            self.accept()
        else:
            self.reject()
