"""Resumen de movimientos y abastecimiento para la trazabilidad del catálogo."""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class UsoOrden:
    orden_id: int
    reservado: int
    consumido: int


def resumir_uso(
    consumido: Mapping[int, int], reservado: Mapping[int, int],
) -> list[UsoOrden]:
    return [
        UsoOrden(orden_id, reservado.get(orden_id, 0), int(consumido.get(orden_id, 0)))
        for orden_id in sorted(consumido.keys() | reservado.keys())
    ]
