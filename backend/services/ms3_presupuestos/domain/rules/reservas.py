"""Cálculos de unidades pendientes antes de reservar o consumir."""

from collections.abc import Mapping


def unidades_pendientes(
    requeridos: Mapping[int, int], consumido: Mapping[int, int],
) -> dict[int, int]:
    return {rid: max(0, requerido - consumido.get(rid, 0)) for rid, requerido in requeridos.items()}
