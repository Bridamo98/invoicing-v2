"""Envía recibos y cierres a la salida configurada (printer.mode), leyendo la configuración en cada impresión."""

from __future__ import annotations

import logging
import socket
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QImage

from gcc.db.settings import Settings
from gcc.paths import DataPaths
from gcc.platform import current as platform
from gcc.printing import escpos, receipt, render
from gcc.services.billing import Bill, Item, Payment
from gcc.services.reports import CurrentState, PeriodReport

log = logging.getLogger(__name__)
COPY_TITLES = ("RECIBO", "COPIA")


class PrintError(Exception):
    pass


def sample_bill(prefix: str = "") -> Bill:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return Bill(
        id=1234, number=f"{prefix}-1234" if prefix else "1234", client_id=1, phone="3001234567",
        client_name="CLIENTE DE PRUEBA", total=45000, status="PENDING", created_at=now,
        delivered_at=None, voided_at=None, void_reason=None,
        items=[
            Item(1, 2, "Lavado", "Chaqueta de cuero café", 30000, None),
            Item(2, 1, "Tintura", "Bota negra", 15000, None),
        ],
        payments=[Payment(1, 20000, "DEPOSIT", now)],
    )


class ReceiptPrinter:
    def __init__(self, settings: Settings, paths: DataPaths, clock: Callable[[], datetime] = datetime.now):
        self.settings = settings
        self.paths = paths
        self.clock = clock

    # --- imágenes ---
    def _width(self, cfg: dict[str, str]) -> int:
        try:
            return max(200, int(cfg.get("printer.width_dots", "576")))
        except ValueError:
            return 576

    def _resources(self, width: int, number: str | None) -> dict[str, QImage]:
        res: dict[str, QImage] = {}
        if number:
            res["barcode"] = render.barcode_image(number, width - 40)
        logo = self.settings.get_asset("logo")
        if logo:
            img = render.logo_image(logo, width)
            if img is not None:
                res["logo"] = img
        return res

    def bill_image(self, bill: Bill, title: str = "RECIBO") -> QImage:
        cfg = self.settings.all()
        width = self._width(cfg)
        res = self._resources(width, bill.number)
        ctx = receipt.bill_context(bill, cfg, title, self.clock())
        html = receipt.render_html("recibo.html", ctx, has_logo="logo" in res)
        return render.html_to_image(html, width, res)

    def report_image(self, rep: PeriodReport, state: CurrentState | None, title: str = "CIERRE DE CAJA") -> QImage:
        cfg = self.settings.all()
        width = self._width(cfg)
        ctx = receipt.report_context(rep, state, cfg, title, self.clock())
        return render.html_to_image(receipt.render_html("cierre.html", ctx), width)

    # --- impresión ---
    def print_bill(self, bill: Bill, copies: int | None = None, titles: list[str] | None = None) -> list[str]:
        """Al facturar: RECIBO (+ COPIA). Al reimprimir desde Consultar se pasa titles=['COPIA'] (v1: 'CONSULTA - COPIA')."""
        cfg = self.settings.all()
        if titles is None:
            n = copies if copies is not None else self.settings.get_int("ticket.copies", 2)
            titles = list(COPY_TITLES[: max(1, min(n, 2))])
        done = []
        for title in titles:
            done.append(
                self._output(
                    cfg,
                    lambda t=title: self.bill_image(bill, t),
                    lambda c, t=title: receipt.bill_lines(receipt.bill_context(bill, cfg, t, self.clock()), c),
                    f"{title.lower()}-{bill.number}",
                )
            )
        return done

    def print_report(self, rep: PeriodReport, state: CurrentState | None, title: str = "CIERRE DE CAJA") -> str:
        cfg = self.settings.all()
        return self._output(
            cfg,
            lambda: self.report_image(rep, state, title),
            lambda c: receipt.report_lines(receipt.report_context(rep, state, cfg, title, self.clock()), c),
            "cierre",
        )

    def print_test(self) -> str:
        bill = sample_bill(self.settings.get("branch.prefix"))
        return self.print_bill(bill, copies=1)[0]

    def _output(self, cfg: dict[str, str], make_image: Callable[[], QImage],
                make_lines: Callable[[int], list[tuple[str, str]]], job: str) -> str:
        mode = cfg.get("printer.mode", "file")
        name = cfg.get("printer.name", "")
        try:
            if mode == "text":
                columns = int(cfg.get("printer.columns", "48") or 48)
                platform.send_raw(name, escpos.text_job(make_lines(columns)), f"GCC {job}")
                return f"Impreso (texto) en {name}"
            if mode == "driver":
                return self._print_driver(make_image(), name, job)
            img = make_image()
            data = escpos.image_job(*render.gray_bytes(img))
            if mode == "image":
                platform.send_raw(name, data, f"GCC {job}")
                return f"Impreso en {name}"
            if mode == "network":
                host, port = cfg.get("printer.host", ""), int(cfg.get("printer.port", "9100") or 9100)
                with socket.create_connection((host, port), timeout=5) as s:
                    s.sendall(data)
                return f"Impreso en {host}:{port}"
            # file
            stamp = self.clock().strftime("%Y%m%d-%H%M%S")
            folder = self.paths.prints
            png = render.save_png(img, folder / f"{stamp}-{job}.png")
            (folder / f"{stamp}-{job}.escpos").write_bytes(data)
            return f"Guardado en {png}"
        except Exception as e:
            log.exception("Error de impresión (%s, %s)", mode, name)
            raise PrintError(f"No se pudo imprimir ({mode} / {name or '-'}): {e}") from e

    def _print_driver(self, img: QImage, name: str, job: str) -> str:
        from PySide6.QtCore import QMarginsF, QRectF, QSizeF
        from PySide6.QtGui import QPageLayout, QPageSize, QPainter
        from PySide6.QtPrintSupport import QPrinter

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        if name:
            printer.setPrinterName(name)
        printer.setDocName(f"GCC {job}")
        width_mm = 72.0
        height_mm = img.height() * width_mm / img.width()
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QSizeF(width_mm + 8, height_mm + 4), QPageSize.Unit.Millimeter, "recibo"),
                QPageLayout.Orientation.Portrait,
                QMarginsF(0, 0, 0, 0),
            )
        )
        painter = QPainter()
        if not painter.begin(printer):
            raise PrintError(f"No se pudo abrir la impresora '{name}'")
        page = painter.viewport()
        painter.drawImage(QRectF(0, 0, page.width(), page.width() * img.height() / img.width()), img)
        painter.end()
        return f"Enviado al driver de {name or 'la impresora predeterminada'}"

    def save_pdf(self, bill: Bill, path: Path) -> Path:
        return render.save_pdf(self.bill_image(bill, "RECIBO"), path)
