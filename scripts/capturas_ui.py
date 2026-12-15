"""Capturas reales de cada pantalla en cada diseño (herramienta de desarrollo; no va en el instalador).

    scripts/win.sh py scripts/capturas_ui.py C:\\dev\\gcc-win\\out\\capturas     (en Windows, como en una sede)
    uv run python scripts/capturas_ui.py out/capturas                          (Linux, para revisar rápido)

Crea una base de prueba temporal con datos ficticios, abre la ventana real y guarda un PNG por diseño y pantalla.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gcc.app import spanish_qt
from gcc.context import AppContext
from gcc.core.rules import ItemInput
from gcc.services.setup import BranchSetup, new_branch
from gcc.ui import designs
from gcc.ui.main_window import MainWindow
from gcc.ui.wizard import SetupWizard

SCREENS = ("facturar", "consultar", "clientes", "reportes", "configuracion")


class Clock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def seed(ctx: AppContext, clock: Clock) -> int:
    new_branch(ctx.con, ctx.settings, BranchSetup(
        business_name="GAMUZAS, CUERO & COLOR", branch_id=1, branch_name="Sede Centro", prefix="S1", pin="1234",
        business={"subtitle": "Lavandería y tintorería", "phone": "601 000 0000"},
        printer={"mode": "file"}), next_number=2150, now=clock())
    services = [r["name"] for r in ctx.billing.services()]
    if not services:
        for name, price in (("Lavado", 18000), ("Tintura", 45000), ("Arreglo", 12000), ("Restauración", 60000)):
            ctx.billing.save_service(name, price)
        services = [r["name"] for r in ctx.billing.services()]
    s = (services * 4)[:4]
    start = clock.now
    bills = [  # (días atrás, teléfono, nombre, artículos, abono)
        (6, "3001112233", "ANA MARÍA PÉREZ", [(1, s[0], "Chaqueta de gamuza café", 38000),
                                              (2, s[1], "Botas cuero negro", 90000)], 50000),
        (5, "3104445566", "LUIS GÓMEZ", [(1, s[0], "Sofá 3 puestos", 120000)], 0),
        (4, "3207778899", "CAROLINA RUIZ", [(1, s[2], "Ruedo pantalón", 12000),
                                            (1, s[0], "Abrigo lana", 35000)], 47000),
        (3, "3001112233", "ANA MARÍA PÉREZ", [(3, s[0], "Cojines", 45000)], 20000),
        (2, "3155550000", "JORGE RAMÍREZ", [(1, s[3], "Cartera de cuero", 60000),
                                            (1, s[1], "Chaqueta motociclista", 85000),
                                            (2, s[0], "Tapetes pequeños", 30000)], 100000),
        (1, "3012223344", "MARTA LUCÍA ORTIZ", [(1, s[0], "Vestido de fiesta", 28000)], 10000),
    ]
    ids = []
    for days, phone, name, items, deposit in bills:
        clock.now = start - timedelta(days=days, hours=-days % 5)
        ids.append(ctx.billing.create_bill(phone, name, [ItemInput(*i) for i in items], deposit))
    clock.now = start - timedelta(days=1)
    b = ctx.billing.get(ids[2])
    ctx.billing.deliver(ids[2], None, b.balance)  # entregada completa
    b = ctx.billing.get(ids[4])
    ctx.billing.deliver(ids[4], [b.items[0].id], 0)  # entrega parcial
    clock.now = start
    return ids[4]


def stage(win: MainWindow, consult_bill: int) -> None:
    inv = win.invoice
    inv.phone.setText("3001112233")
    inv.lookup_client()
    svc = [inv.service.itemText(i) for i in range(inv.service.count())]
    for qty, service, desc, unit in ((1, svc[0], "Chaqueta de cuero negra", 38000),
                                     (2, svc[min(1, len(svc) - 1)], "Zapatos gamuza azul", 32000),
                                     (1, svc[0], "Bolso de mano", 25000)):
        inv.items.append(ItemInput(qty, service, desc, qty * unit))
        inv.units.append(unit)
    inv.refresh()
    inv.deposit.setValue(60000)
    inv.update_totals()
    win.consult.load(consult_bill)
    it = win.consult.items.item(1, 0)
    if it is not None and it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
        it.setCheckState(Qt.CheckState.Checked)
    win.consult.received.setValue(100000)
    win.consult.received.editingFinished.emit()


def settle(app: QApplication, rounds: int = 6) -> None:
    for _ in range(rounds):
        app.processEvents()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("salida")
    ap.add_argument("--ancho", type=int, default=1366)
    ap.add_argument("--alto", type=int, default=705)  # 1366x768 maximizada, menos barra de tareas y título
    ap.add_argument("--disenos", default=",".join(designs.DESIGNS))
    ap.add_argument("--impresora", action="store_true", help="también el asistente de impresora (revisa la PC real)")
    args = ap.parse_args()
    out = Path(args.salida)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    spanish_qt(app)  # como en el programa: botones de Qt en español
    keys = [k.strip() for k in args.disenos.split(",") if k.strip()]
    meta = {"ancho": args.ancho, "alto": args.alto, "plataforma": sys.platform, "estilo_nativo": app.style().name(),
            "disenos": []}
    with tempfile.TemporaryDirectory() as tmp:
        clock = Clock(datetime.now().replace(second=0, microsecond=0))
        ctx = AppContext.open(Path(tmp) / "datos", clock=clock)
        try:
            bill = seed(ctx, clock)
            win = MainWindow(ctx)
            stage(win, bill)
            win.menuBar().hide()  # el menú «Diseño (dev)» no existe en el instalado
            win.resize(args.ancho, args.alto)
            win.show()
            fresh = AppContext.open(Path(tmp) / "nueva", clock=clock)
            wizard = SetupWizard(fresh)
            for key in keys:
                d = designs.get(key)
                win.set_design(d)
                win.resize(args.ancho, args.alto)
                win.statusBar().showMessage("Factura S1-2155 generada e impresa")
                shots = []
                for i, name in enumerate(SCREENS):
                    win.tabs.setCurrentIndex(i)
                    settle(app)
                    path = out / f"{d.key}-{name}.png"
                    win.grab().save(str(path))
                    if (win.width(), win.height()) != (args.ancho, args.alto):
                        print(f"  {path.name}: la ventana quedó de {win.width()}x{win.height()}")
                    shots.append(path.name)
                wizard.restart()
                wizard.show()
                settle(app)
                wizard.grab().save(str(out / f"{d.key}-asistente.png"))
                wizard.hide()
                shots.append(f"{d.key}-asistente.png")
                if args.impresora:
                    from gcc.ui.printer_assistant import PrinterAssistant

                    dlg = PrinterAssistant(ctx)
                    dlg.show()
                    for _ in range(30):
                        settle(app)
                    dlg.grab().save(str(out / f"{d.key}-impresora.png"))
                    dlg.reject()
                meta["disenos"].append({"clave": d.key, "nombre": d.name, "descripcion": d.description,
                                        "capturas": shots})
                print(d.key, "ok")
            win.invoice.items.clear()  # sin factura a medias: no pregunta al cerrar
            win.close()
            fresh.close()
        finally:
            ctx.close()
    (out / "capturas.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
