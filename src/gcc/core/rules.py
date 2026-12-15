"""Reglas de factura: validación de artículos y estado según entregas. Puro."""

from __future__ import annotations

from dataclasses import dataclass

STATUS_LABELS = {
    "PENDING": "Sin entregar",
    "PARTIAL": "Entrega parcial",
    "DELIVERED": "Entregado",
    "VOID": "Anulada",
}
KIND_LABELS = {"DEPOSIT": "Abono", "BALANCE": "Pago al entregar", "REFUND": "Devolución"}


class BillingError(ValueError):
    """Error de regla de negocio: el mensaje se muestra tal cual al usuario."""


@dataclass(frozen=True)
class ItemInput:
    qty: int
    service: str
    description: str
    value: int


def validate_items(items: list[ItemInput]) -> int:
    """Devuelve el total. Lanza BillingError con un mensaje claro si algo no es válido."""
    if not items:
        raise BillingError("Agregue al menos un artículo")
    total = 0
    for i, it in enumerate(items, start=1):
        if it.qty <= 0:
            raise BillingError(f"Artículo {i}: la cantidad debe ser mayor que cero")
        if not it.service.strip():
            raise BillingError(f"Artículo {i}: falta el servicio")
        if it.value < 0:
            raise BillingError(f"Artículo {i}: el valor no puede ser negativo")
        total += it.value
    return total


def validate_phone(phone: str) -> str:
    p = "".join(ch for ch in phone.strip() if ch.isdigit())
    if not p:
        raise BillingError("Ingrese el teléfono del cliente")
    return p


def status_after_delivery(total_items: int, delivered_items: int) -> str:
    if delivered_items <= 0:
        return "PENDING"
    if delivered_items >= total_items:
        return "DELIVERED"
    return "PARTIAL"


def check_payment(amount: int, balance: int, *, allow_zero: bool = False) -> None:
    if amount < 0 or (amount == 0 and not allow_zero):
        raise BillingError("El valor del pago debe ser mayor que cero")
    if amount > balance:
        raise BillingError(f"El pago ({amount}) supera el saldo pendiente ({balance})")
