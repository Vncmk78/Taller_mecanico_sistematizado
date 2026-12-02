"""Evalúa conjuntamente los repuestos requeridos antes de reservar o consumir."""
from collections.abc import Mapping

from services.ms3_presupuestos.application.ports.repositorio_inventario import ConsultaInventario
from services.ms3_presupuestos.domain.rules.disponibilidad import Disponibilidad, evaluar_existencia


class RepuestosInexistentes(Exception):
    pass


def consultar_disponibilidad(
    inventario: ConsultaInventario, requeridos: Mapping[int, int], orden_id: int | None,
) -> list[Disponibilidad]:
    existencias = inventario.existencias(requeridos.keys())
    faltantes = sorted(requeridos.keys() - existencias.keys())
    if faltantes:
        raise RepuestosInexistentes("No existen los repuestos: " + ", ".join(map(str, faltantes)))
    compromisos = inventario.compromisos(requeridos.keys())
    return [
        evaluar_existencia(existencias[rid], cantidad, orden_id, compromisos.get(rid, {}))
        for rid, cantidad in sorted(requeridos.items())
    ]
