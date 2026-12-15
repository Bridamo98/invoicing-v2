"""Dinero en pesos enteros. Formato manual: no depende del idioma configurado en Windows."""

from __future__ import annotations


def fmt(value: int | None) -> str:
    n = int(value or 0)
    sign = "-" if n < 0 else ""
    return f"{sign}${abs(n):,}".replace(",", ".")


def parse(text: str | int | None) -> int:
    """'$ 12.500' -> 12500. Vacío -> 0. Ignora todo lo que no sea dígito (y respeta un '-' inicial)."""
    if text is None:
        return 0
    if isinstance(text, int):
        return text
    s = str(text).strip()
    negative = s.startswith("-")
    digits = "".join(ch for ch in s if ch.isdigit())
    if not digits:
        return 0
    n = int(digits)
    return -n if negative else n
