"""Punto de entrada de la ventana (gcc.exe)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
from pathlib import Path

from gcc import __version__
from gcc.paths import DataPaths, default_data_dir

log = logging.getLogger("gcc")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gcc")
    parser.add_argument("--datos", help="Carpeta de datos")
    parser.add_argument("--salir-tras", type=float, default=0, help="Cerrar solo tras N segundos (pruebas)")
    parser.add_argument("--impresora", action="store_true", help="Solo el asistente de impresora (lo usa el instalador)")
    parser.add_argument("--diseno", default=os.environ.get("GCC_DISENO", ""),
                        help="Solo en desarrollo: diseño de interfaz (clasico, fusion, tarjetas, lateral, oscuro, mostrador)")
    args, qt_args = parser.parse_known_args(argv if argv is not None else sys.argv[1:])

    from PySide6.QtCore import QLockFile, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from gcc.context import AppContext, setup_logging
    from gcc.printing.render import ensure_fonts

    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("GC&C")
    app.setApplicationVersion(__version__)
    set_app_icon(app)
    spanish_qt(app)
    root = Path(args.datos) if args.datos else default_data_dir()
    paths = DataPaths(root).ensure()
    setup_logging(paths.logs)

    def excepthook(etype, value, tb):
        log.error("Error no controlado:\n%s", "".join(traceback.format_exception(etype, value, tb)))
        QMessageBox.critical(None, "GC&C", f"Ocurrió un error inesperado:\n{value}\n\nDetalle en {paths.logs}")

    sys.excepthook = excepthook

    if args.salir_tras:
        def bye():
            for w in app.topLevelWidgets():
                w.close()
            app.exit(0)

        QTimer.singleShot(int(args.salir_tras * 1000), bye)

    lock = QLockFile(str(paths.root / "gcc.lock"))
    if not lock.tryLock(200):
        QMessageBox.information(None, "GC&C", "El programa ya está abierto en este computador.")
        return 1

    try:
        ctx = AppContext.open(root)
    except Exception as e:
        log.exception("No se pudo abrir la base de datos")
        QMessageBox.critical(None, "GC&C", f"No se pudo abrir la base de datos:\n{e}")
        return 1
    ensure_fonts()

    try:
        ctx.periodic_backup()
    except Exception:
        log.exception("Falló el respaldo automático")

    from gcc.ui import designs
    from gcc.ui.main_window import MainWindow
    from gcc.ui.wizard import SetupWizard

    design = designs.get(designs.DEFAULT)
    if args.diseno and designs.dev_mode():
        design = designs.get(args.diseno)
    elif args.diseno:
        log.warning("--diseno solo funciona en modo desarrollo (GCC_DEV=1); se usa el diseño %s", design.key)
    designs.apply(app, design)
    log.info("Diseño: %s", design.key)

    try:
        if args.impresora:
            from gcc.ui.printer_assistant import PrinterAssistant

            PrinterAssistant(ctx).exec()
            return 0
        if not ctx.settings.configured:
            wizard = SetupWizard(ctx)
            if not wizard.exec():
                log.info("Asistente cancelado")
                return 0
        win = MainWindow(ctx)
        win.set_design(design)
        win.show()
        win.invoice.phone.setFocus()
        win.check_updates_async()
        log.info("Ventana principal abierta")
        return app.exec()
    finally:
        ctx.close()
        lock.unlock()


def set_app_icon(app) -> None:
    """Ícono de todas las ventanas. En Windows, un AppUserModelID propio hace que la barra de tareas muestre
    este ícono también al correr desde el código (`uv run gcc`, que si no aparecería como python.exe)."""
    from gcc.ui import app_icon

    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GamuzasCueroColor.GCC")
        except Exception:
            log.debug("No se pudo fijar el AppUserModelID", exc_info=True)
    app.setWindowIcon(app_icon.qicon())


def spanish_qt(app) -> bool:
    """Botones estándar de Qt en español (Sí/No, Cancelar, «< Atrás», «Siguiente >»…). Vienen con PySide6."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    tr = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if tr.load(QLocale(QLocale.Language.Spanish, QLocale.Country.Colombia), "qtbase", "_", folder):
        app.installTranslator(tr)
        return True
    log.warning("No se encontró la traducción de Qt al español en %s", folder)
    return False


if __name__ == "__main__":
    sys.exit(main())
