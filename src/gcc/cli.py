"""gcc-cli: soporte técnico y pruebas sin abrir la ventana (también va dentro del instalador)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

from gcc import __version__
from gcc.core import dates, money
from gcc.core.rules import ItemInput
from gcc.db import backup, legacy
from gcc.db.migrations import latest_version
from gcc.paths import DataPaths, default_data_dir
from gcc.services import reports, setup, updater


def _ctx(args):
    from gcc.context import AppContext, setup_logging

    root = Path(args.datos) if args.datos else default_data_dir()
    setup_logging(DataPaths(root).logs)
    return AppContext.open(root)


def _branch_cfg(args) -> setup.BranchSetup:
    return setup.BranchSetup(
        business_name=args.negocio,
        branch_id=args.sede,
        branch_name=args.nombre_sede or "",
        prefix=args.prefijo or "",
        pin=args.pin or "",
        business={"phone": args.telefono or "", "address": args.direccion or ""},
        printer={"mode": args.modo_impresora, "name": args.impresora or ""},
    )


def cmd_version(args) -> int:
    print(f"GC&C {__version__} (esquema {latest_version()})")
    return 0


def cmd_info(args) -> int:
    ctx = _ctx(args)
    try:
        con = ctx.con
        info = {
            "version": __version__,
            "datos": str(ctx.paths.root),
            "esquema": con.execute("PRAGMA user_version").fetchone()[0],
            "configurada": ctx.settings.configured,
            "negocio": ctx.settings.get("business.name"),
            "sede": f"{ctx.settings.get('branch.id')} {ctx.settings.get('branch.name')}".strip(),
            "clientes": con.execute("SELECT count(*) FROM clients").fetchone()[0],
            "facturas": con.execute("SELECT count(*) FROM bills").fetchone()[0],
            "siguiente_factura": (con.execute("SELECT seq FROM sqlite_sequence WHERE name='bills'").fetchone()
                                  or [0])[0] + 1,
            "impresora": f"{ctx.settings.get('printer.mode')} {ctx.settings.get('printer.name')}".strip(),
        }
    finally:
        ctx.close()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_nueva_sede(args) -> int:
    ctx = _ctx(args)
    try:
        if ctx.settings.configured and not args.forzar:
            print("Esta instalación ya está configurada (use --forzar para reconfigurar)", file=sys.stderr)
            return 2
        if args.config:
            ctx.settings.import_file(Path(args.config))
        copied = setup.new_branch(
            ctx.con, ctx.settings, _branch_cfg(args), next_number=args.consecutivo,
            clients_from=Path(args.clientes_de) if args.clientes_de else None,
        )
        print(f"Sede {args.sede} lista. Clientes copiados: {copied}")
    finally:
        ctx.close()
    return 0


def cmd_importar_v1(args) -> int:
    ctx = _ctx(args)
    try:
        if args.config:
            ctx.settings.import_file(Path(args.config))
        rep = setup.migrate_v1(ctx.con, ctx.settings, _branch_cfg(args), Path(args.base), ctx.paths)
        print(rep.summary())
        for w in rep.warnings[:50]:
            print("  !", w)
    finally:
        ctx.close()
    return 0


def cmd_respaldar(args) -> int:
    ctx = _ctx(args)
    try:
        if args.destino:
            dest = Path(args.destino)
            if dest.is_dir() or not dest.suffix:
                dest = dest / f"gcc-{datetime.now():%Y%m%d-%H%M%S}.db"
            out = backup.backup_to(ctx.con, dest)
        else:
            out = backup.labeled_backup(ctx.con, ctx.paths.backups, "manual")
    finally:
        ctx.close()
    print(out)
    return 0


def cmd_verificar(args) -> int:
    ok, msg = backup.check_db(Path(args.base))
    print(f"{'OK' if ok else 'ERROR'}: {msg} (tipo: {legacy.detect(Path(args.base))})")
    return 0 if ok else 1


def cmd_restaurar(args) -> int:
    from gcc.context import setup_logging

    paths = DataPaths(Path(args.datos) if args.datos else default_data_dir()).ensure()
    setup_logging(paths.logs)
    saved = setup.restore_v2(paths, Path(args.base))
    print(f"Restaurado. La base anterior quedó en: {saved}")
    return 0


def cmd_config(args) -> int:
    ctx = _ctx(args)
    try:
        if args.accion == "exportar":
            ctx.settings.export_file(Path(args.archivo), include_branch=not args.sin_sede)
            print(f"Exportada a {args.archivo}")
        else:
            changed = ctx.settings.import_file(Path(args.archivo), allow_branch=not args.sin_sede)
            print(f"Aplicadas {len(changed)} claves")
    finally:
        ctx.close()
    return 0


def cmd_imprimir_prueba(args) -> int:
    ctx = _ctx(args)
    try:
        from gcc.printing.render import ensure_app

        ensure_app()
        print(ctx.printer.print_test())
    finally:
        ctx.close()
    return 0


def _dump(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_impresora_revisar(args) -> int:
    from gcc.printing import assistant

    if args.datos or default_data_dir().joinpath("gcc.db").exists():
        ctx = _ctx(args)
        try:
            p, scan = assistant.check(ctx.settings)
        finally:
            ctx.close()
    else:
        from gcc.core.printer_plan import plan
        from gcc.platform import current as platform

        scan = platform.scan_printers()
        p = plan(scan)
    _dump(assistant.report(p, scan))
    return 0 if p.status == "lista" else 3


def cmd_impresora_instalar(args) -> int:
    """Crea la cola de impresión (requiere administrador). La ventana lo lanza con UAC."""
    from gcc.core.printer_plan import DEFAULT_QUEUE, GENERIC_DRIVER, is_com, plan, port_key
    from gcc.platform import current as platform

    result: dict = {"ok": False}
    try:
        port, driver, name, create = args.puerto, args.driver, args.nombre, args.crear_puerto
        if not port:
            p = plan(platform.scan_printers())
            if p.status != "instalar":
                raise RuntimeError(f"No hay nada que instalar: {p.title}")
            port, driver, name = p.port, driver or p.driver, name or p.queue_name
            create = create or p.create_port
        if is_com(port):  # impresora en modo «COM virtual»: Windows nombra el puerto de impresora "COM5:"
            port, create = f"{port_key(port)}:", True
        if not platform.is_admin():
            raise RuntimeError("Requiere permiso de administrador (o use: gcc-cli impresora configurar --instalar)")
        driver, name = driver or GENERIC_DRIVER, name or DEFAULT_QUEUE
        platform.install_printer(name, driver, port, create_port=create)
        result = {"ok": True, "impresora": name, "driver": driver, "puerto": port}
    except Exception as e:
        result["error"] = str(e)
    if args.resultado:
        Path(args.resultado).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    _dump(result)
    return 0 if result["ok"] else 2


def cmd_impresora_en_linea(args) -> int:
    from gcc.platform import current as platform

    platform.set_online(args.nombre)
    return 0


def cmd_impresora_configurar(args) -> int:
    """Revisión de un clic: detecta, instala si hace falta (con --instalar), configura e imprime prueba."""
    from gcc.printing import assistant

    ctx = _ctx(args)
    try:
        p, scan = assistant.check(ctx.settings)
        if p.status == "instalar" and args.instalar:
            assistant.install(p, elevate=args.elevar)
            p, scan = assistant.check(ctx.settings)
        out = assistant.report(p, scan)
        if p.status == "lista":
            if p.set_online:
                assistant.set_online(p.printer, elevate=args.elevar)
            assistant.apply(ctx.settings, p.printer, args.modo)
            out["configurada"] = True
            if not args.sin_prueba:
                from gcc.printing.render import ensure_app

                ensure_app()
                out["prueba"] = ctx.printer.print_test()
        _dump(out)
        return 0 if p.status == "lista" else 3
    except assistant.AssistantError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    finally:
        ctx.close()


def cmd_consolidado(args) -> int:
    rng = dates.date_range(args.rango, date.today())
    total, parts = reports.consolidated([Path(p) for p in args.bases], rng)
    for r in [*parts, total]:
        print(f"{r.branch:<20} facturas={r.bills_count:<5} facturado={money.fmt(r.bills_total):<14} "
              f"recibido={money.fmt(r.cash_total)}")
    return 0


def cmd_actualizar(args) -> int:
    ctx = _ctx(args)
    try:
        url = args.url or ctx.settings.get("update.url")
        rel = updater.check(url, __version__, timeout=10)
        if rel is None:
            print(f"Sin actualizaciones (versión actual {__version__})")
            return 0
        print(f"Nueva versión {rel.version}; descargando {rel.url}")
        installer = updater.download(rel, ctx.paths.updates)
        backup.labeled_backup(ctx.con, ctx.paths.backups, f"antes-de-{rel.version}")
        print(f"Verificado: {installer}")
    finally:
        ctx.close()
    if not args.no_instalar:
        updater.launch_installer(installer, ["/NOLAUNCH"] if args.sin_abrir else None)
        print("Instalador lanzado en modo silencioso")
    return 0


def cmd_manifiesto(args) -> int:
    print(updater.write_manifest(Path(args.instalador), args.version, args.url))
    return 0


def cmd_autoprueba(args) -> int:
    """Recorre todo el flujo en una carpeta temporal: sede nueva, factura, abono, entrega, anulación,
    reportes, recibo PNG/PDF/ESC-POS, respaldo y restauración. Sirve para validar el ejecutable."""
    from gcc.context import AppContext
    from gcc.printing import escpos, receipt, render

    out_dir = Path(args.salida) if args.salida else Path(tempfile.mkdtemp(prefix="gcc-autoprueba-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.WARNING)
    ctx = AppContext.open(out_dir / "datos")
    results: dict[str, object] = {"version": __version__}
    try:
        setup.new_branch(ctx.con, ctx.settings, setup.BranchSetup(
            business_name="GAMUZAS, CUERO & COLOR", branch_id=9, branch_name="Prueba", prefix="P9", pin="1234",
            business={"subtitle": "LAVANDERÍA Y TINTORERÍA", "phone": "3000000000", "address": "Calle 1 # 2-3"},
            ticket={"conditions": "Después de 30 días no se responde por prendas."},
        ), next_number=5000)
        b = ctx.billing
        bid = b.create_bill("3001112233", "Cliente Ñandú", [
            ItemInput(1, "Lavado", "Chaqueta de cuero", 30000),
            ItemInput(2, "Tintura", "Botas", 20000),
        ], deposit=10000)
        b.add_payment(bid, 5000)
        bill = b.get(bid)
        b.deliver(bid, [bill.items[0].id], 15000)
        b.deliver(bid, None, b.get(bid).balance)
        bid2 = b.create_bill("3001112233", "", [ItemInput(1, "Arreglo", "Ruedo", 8000)], deposit=8000)
        b.void(bid2, "Prueba de anulación")
        bill = b.get(bid)
        results["factura"] = bill.number
        results["estado"] = bill.status
        rep = reports.period(ctx.con, dates.date_range("hoy", date.today()))
        results["dinero_hoy"] = rep.cash_total
        results["facturado_hoy"] = rep.bills_total

        render.ensure_app()
        printer = ctx.printer
        img = printer.bill_image(bill)
        results["recibo_px"] = [img.width(), img.height()]
        render.save_png(img, out_dir / "recibo.png")
        render.save_pdf(img, out_dir / "recibo.pdf")
        (out_dir / "recibo.escpos").write_bytes(escpos.image_job(*render.gray_bytes(img)))
        ctx_txt = receipt.bill_context(bill, ctx.settings.all(), "RECIBO")
        (out_dir / "recibo-texto.escpos").write_bytes(escpos.text_job(receipt.bill_lines(ctx_txt)))
        render.save_png(printer.report_image(rep, reports.current_state(ctx.con, date.today())), out_dir / "cierre.png")
        results["impresion_archivo"] = printer.print_test()

        bkp = backup.labeled_backup(ctx.con, ctx.paths.backups, "autoprueba")
        results["respaldo_ok"] = backup.check_db(bkp)[0]
    finally:
        ctx.close()
    setup.restore_v2(DataPaths(out_dir / "datos"), bkp)
    ctx = AppContext.open(out_dir / "datos")
    try:
        results["restaurado_facturas"] = ctx.con.execute("SELECT count(*) FROM bills").fetchone()[0]
    finally:
        ctx.close()
    results["salida"] = str(out_dir)
    ok = (results["estado"] == "DELIVERED" and results["dinero_hoy"] == 50000
          and results["restaurado_facturas"] == 2 and results["respaldo_ok"])
    results["ok"] = ok
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gcc-cli", description="Herramientas de GC&C")
    p.add_argument("--datos", help="Carpeta de datos (por defecto la de la instalación)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("version").set_defaults(fn=cmd_version)
    sub.add_parser("info").set_defaults(fn=cmd_info)

    def branch_args(sp):
        sp.add_argument("--negocio", required=True)
        sp.add_argument("--sede", type=int, default=1)
        sp.add_argument("--nombre-sede")
        sp.add_argument("--prefijo")
        sp.add_argument("--pin")
        sp.add_argument("--telefono")
        sp.add_argument("--direccion")
        sp.add_argument("--impresora")
        sp.add_argument("--modo-impresora", default="image", choices=["image", "text", "driver", "network", "file"])
        sp.add_argument("--config", help="Archivo .gccconfig a aplicar primero")

    sp = sub.add_parser("nueva-sede")
    branch_args(sp)
    sp.add_argument("--consecutivo", type=int)
    sp.add_argument("--clientes-de")
    sp.add_argument("--forzar", action="store_true")
    sp.set_defaults(fn=cmd_nueva_sede)

    sp = sub.add_parser("importar-v1")
    sp.add_argument("base")
    branch_args(sp)
    sp.set_defaults(fn=cmd_importar_v1)

    sp = sub.add_parser("respaldar")
    sp.add_argument("--destino")
    sp.set_defaults(fn=cmd_respaldar)

    sp = sub.add_parser("verificar")
    sp.add_argument("base")
    sp.set_defaults(fn=cmd_verificar)

    sp = sub.add_parser("restaurar")
    sp.add_argument("base")
    sp.set_defaults(fn=cmd_restaurar)

    sp = sub.add_parser("config")
    sp.add_argument("accion", choices=["exportar", "importar"])
    sp.add_argument("archivo")
    sp.add_argument("--sin-sede", action="store_true")
    sp.set_defaults(fn=cmd_config)

    sub.add_parser("imprimir-prueba").set_defaults(fn=cmd_imprimir_prueba)

    imp = sub.add_parser("impresora", help="Revisar e instalar la impresora térmica").add_subparsers(
        dest="accion", required=True)
    sp = imp.add_parser("revisar", help="Qué impresoras hay y qué haría falta (no cambia nada)")
    sp.set_defaults(fn=cmd_impresora_revisar)
    sp = imp.add_parser("instalar", help="Crea la cola de impresión (administrador)")
    sp.add_argument("--puerto", help="USB001, COM3, IP_192.168.1.50 o una ruta de archivo (con --crear-puerto)")
    sp.add_argument("--driver")
    sp.add_argument("--nombre")
    sp.add_argument("--crear-puerto", action="store_true", help="Crear el puerto local si no existe (pruebas)")
    sp.add_argument("--resultado", help="Escribir el resultado en este JSON")
    sp.set_defaults(fn=cmd_impresora_instalar)
    sp = imp.add_parser("en-linea", help="Quitar la marca 'sin conexión' de una impresora")
    sp.add_argument("nombre")
    sp.set_defaults(fn=cmd_impresora_en_linea)
    sp = imp.add_parser("configurar", help="Revisar, instalar si falta, configurar e imprimir prueba")
    sp.add_argument("--instalar", action="store_true", help="Instalar si hay una impresora USB sin driver")
    sp.add_argument("--elevar", action="store_true", help="Pedir permiso de administrador (UAC) si hace falta")
    sp.add_argument("--modo", default="image", choices=["image", "text", "driver"])
    sp.add_argument("--sin-prueba", action="store_true")
    sp.set_defaults(fn=cmd_impresora_configurar)

    sp = sub.add_parser("consolidado")
    sp.add_argument("bases", nargs="+")
    sp.add_argument("--rango", default="mes", choices=list(dates.RANGE_LABELS))
    sp.set_defaults(fn=cmd_consolidado)

    sp = sub.add_parser("actualizar")
    sp.add_argument("--url")
    sp.add_argument("--no-instalar", action="store_true")
    sp.add_argument("--sin-abrir", action="store_true", help="No abrir el programa al terminar de instalar")
    sp.set_defaults(fn=cmd_actualizar)

    sp = sub.add_parser("manifiesto")
    sp.add_argument("instalador")
    sp.add_argument("version")
    sp.add_argument("--url")
    sp.set_defaults(fn=cmd_manifiesto)

    sp = sub.add_parser("autoprueba")
    sp.add_argument("--salida")
    sp.set_defaults(fn=cmd_autoprueba)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except (setup.SetupError, legacy.ImportFailed, updater.UpdateError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
