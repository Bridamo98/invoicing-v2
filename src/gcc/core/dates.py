"""Fechas: ISO en la base (ordenable), dd/mm/aaaa en pantalla y recibo. Rangos con fin exclusivo."""

from __future__ import annotations

from datetime import date, datetime, timedelta

DB_FORMAT = "%Y-%m-%d %H:%M:%S"
SHOW_FORMAT = "%d/%m/%Y %H:%M"
SHOW_DATE = "%d/%m/%Y"
LEGACY_FORMATS = ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y")

RANGE_LABELS: dict[str, str] = {
    "hoy": "Hoy",
    "ayer": "Ayer",
    "semana": "Esta semana",
    "semana_pasada": "Semana pasada",
    "mes": "Este mes",
    "mes_pasado": "Mes pasado",
    "ano": "Este año",
    "ano_pasado": "Año pasado",
}


def to_db(dt: datetime) -> str:
    return dt.strftime(DB_FORMAT)


def from_db(value: str) -> datetime:
    return datetime.strptime(value, DB_FORMAT)


def show(value: str | None) -> str:
    return from_db(value).strftime(SHOW_FORMAT) if value else "-"


def show_date(d: date) -> str:
    return d.strftime(SHOW_DATE)


def parse_legacy(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in LEGACY_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _next_month(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def date_range(kind: str, today: date) -> tuple[date, date]:
    """Devuelve (inicio, fin_exclusivo). Nunca construye fechas inválidas (el error de diciembre de la v1)."""
    if kind == "hoy":
        return today, today + timedelta(days=1)
    if kind == "ayer":
        return today - timedelta(days=1), today
    if kind == "semana":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=7)
    if kind == "semana_pasada":
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=7)
    if kind == "mes":
        start = _month_start(today)
        return start, _next_month(start)
    if kind == "mes_pasado":
        end = _month_start(today)
        return _month_start(end - timedelta(days=1)), end
    if kind == "ano":
        return date(today.year, 1, 1), date(today.year + 1, 1, 1)
    if kind == "ano_pasado":
        return date(today.year - 1, 1, 1), date(today.year, 1, 1)
    raise ValueError(f"Rango desconocido: {kind}")


def custom_range(first: date, last_inclusive: date) -> tuple[date, date]:
    if last_inclusive < first:
        raise ValueError("La fecha inicial es mayor a la fecha final")
    return first, last_inclusive + timedelta(days=1)


def range_to_db(rng: tuple[date, date]) -> tuple[str, str]:
    start, end = rng
    return f"{start.isoformat()} 00:00:00", f"{end.isoformat()} 00:00:00"
