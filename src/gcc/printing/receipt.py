"""Contenido del recibo y del cierre de caja: datos -> HTML (Jinja2) o -> líneas de texto. Sin Qt.

La configuración se lee en cada impresión: si cambian el teléfono o el pie, el siguiente recibo ya sale bien.
"""

from __future__ import annotations

import textwrap
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from gcc.core import dates, money
from gcc.core.rules import STATUS_LABELS
from gcc.services.billing import Bill
from gcc.services.reports import CurrentState, PeriodReport

TEMPLATES = Path(__file__).resolve().parent / "templates"
_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
_env.filters["money"] = money.fmt


def bill_context(bill: Bill, cfg: dict[str, str], title: str, printed_at: datetime | None = None) -> dict:
    return {
        "title": title,
        "number": bill.number,
        "business": {k.split(".", 1)[1]: v for k, v in cfg.items() if k.startswith("business.")},
        "branch": cfg.get("branch.name", ""),
        "created": dates.show(bill.created_at),
        "client": bill.client_name,
        "phone": bill.phone,
        "items": [
            {"qty": i.qty, "service": i.service, "description": i.description, "value": i.value,
             "delivered": i.delivered_at is not None}
            for i in bill.items
        ],
        "qty_total": bill.qty_total,
        "total": bill.total,
        "paid": bill.paid,
        "balance": bill.balance,
        "status": bill.status_label,
        "delivered_at": dates.show(bill.delivered_at) if bill.delivered_at else "",
        "void": bill.status == "VOID",
        "footer": cfg.get("ticket.footer", ""),
        "conditions": cfg.get("ticket.conditions", ""),
        "printed": (printed_at or datetime.now()).strftime(dates.SHOW_FORMAT),
    }


def report_context(rep: PeriodReport, state: CurrentState | None, cfg: dict[str, str], title: str,
                   printed_at: datetime | None = None) -> dict:
    return {
        "title": title,
        "business": {k.split(".", 1)[1]: v for k, v in cfg.items() if k.startswith("business.")},
        "branch": rep.branch or cfg.get("branch.name", ""),
        "period": rep.label,
        "r": rep,
        "s": state,
        "printed": (printed_at or datetime.now()).strftime(dates.SHOW_FORMAT),
        "status_labels": STATUS_LABELS,
    }


def render_html(template: str, ctx: dict, *, has_logo: bool = False) -> str:
    return _env.get_template(template).render(**ctx, has_logo=has_logo)


def _two_cols(left: str, right: str, width: int) -> str:
    space = width - len(right) - 1
    left = left[:space] if space > 0 else ""
    return f"{left:<{space}} {right}"


def bill_lines(ctx: dict, columns: int = 48) -> list[tuple[str, str]]:
    """Versión texto (modo 'text') del mismo recibo."""
    b = ctx["business"]
    sep = "-" * columns
    lines: list[tuple[str, str]] = [("title", b.get("name", ""))]
    for key in ("subtitle", "address", "phone", "nit"):
        if b.get(key):
            prefix = {"phone": "Tel: ", "nit": "NIT: "}.get(key, "")
            lines.append(("center", f"{prefix}{b[key]}"))
    lines += [
        ("center", sep),
        ("title", f"{ctx['title']} {ctx['number']}"),
        ("normal", f"Fecha: {ctx['created']}"),
        ("normal", f"Cliente: {ctx['client']}"),
        ("normal", f"Teléfono: {ctx['phone']}"),
        ("normal", f"Estado: {ctx['status']}"),
    ]
    if ctx["delivered_at"]:
        lines.append(("normal", f"Entregada: {ctx['delivered_at']}"))
    lines.append(("normal", sep))
    for it in ctx["items"]:
        desc = f"{it['qty']} {it['service']} {it['description']}".strip()
        wrapped = textwrap.wrap(desc, columns - 12) or [""]
        lines.append(("normal", _two_cols(wrapped[0], money.fmt(it["value"]), columns)))
        lines += [("normal", "  " + w) for w in wrapped[1:]]
    lines += [
        ("normal", sep),
        ("bold", _two_cols(f"TOTAL ({ctx['qty_total']} prendas)", money.fmt(ctx["total"]), columns)),
        ("normal", _two_cols("Abonado", money.fmt(ctx["paid"]), columns)),
        ("bold", _two_cols("SALDO", money.fmt(ctx["balance"]), columns)),
    ]
    if ctx["void"]:
        lines.append(("title", "*** ANULADA ***"))
    lines.append(("barcode", ctx["number"]))
    for text in (ctx.get("conditions"), ctx.get("footer")):
        if text:
            lines += [("center", w) for w in textwrap.wrap(text, columns)]
    lines.append(("center", f"Impreso {ctx['printed']}"))
    return lines


def report_lines(ctx: dict, columns: int = 48) -> list[tuple[str, str]]:
    r: PeriodReport = ctx["r"]
    s: CurrentState | None = ctx["s"]
    sep = "-" * columns
    lines = [
        ("title", ctx["title"]),
        ("center", ctx["business"].get("name", "")),
        ("center", ctx["branch"]),
        ("center", ctx["period"]),
        ("normal", sep),
        ("normal", _two_cols(f"Facturas ({r.bills_count})", money.fmt(r.bills_total), columns)),
        ("normal", _two_cols("Prendas recibidas", str(r.items_received), columns)),
        ("normal", _two_cols("Prendas entregadas", str(r.items_delivered), columns)),
        ("normal", _two_cols("Anuladas", str(r.voided_count), columns)),
        ("normal", sep),
        ("normal", _two_cols("Abonos", money.fmt(r.deposits), columns)),
        ("normal", _two_cols("Pagos al entregar", money.fmt(r.balances), columns)),
        ("normal", _two_cols("Devoluciones", money.fmt(r.refunds), columns)),
        ("bold", _two_cols("DINERO RECIBIDO", money.fmt(r.cash_total), columns)),
    ]
    if s is not None:
        lines += [
            ("normal", sep),
            ("normal", _two_cols("Facturas pendientes", str(s.pending_bills), columns)),
            ("normal", _two_cols("Prendas por entregar", str(s.pending_items), columns)),
            ("normal", _two_cols("Por cobrar", money.fmt(s.receivable), columns)),
            ("normal", _two_cols(f"Sin reclamar >{s.unclaimed_days} días", str(s.unclaimed_bills), columns)),
        ]
    lines.append(("center", f"Impreso {ctx['printed']}"))
    return lines
