"""Estado y valores monetarios de una versión de presupuesto."""

from collections.abc import Iterable
from decimal import Decimal

CENTAVOS = Decimal("0.01")


def calcular_estado(enviada: bool, decision: str | None) -> str:
    if decision is not None:
        return "aprobada" if decision == "aprobado" else "rechazada"
    return "enviada" if enviada else "borrador"


def dos_decimales(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(CENTAVOS)


def calcular_total(subtotales: Iterable[Decimal]) -> Decimal:
    return dos_decimales(sum(subtotales, Decimal("0")))
