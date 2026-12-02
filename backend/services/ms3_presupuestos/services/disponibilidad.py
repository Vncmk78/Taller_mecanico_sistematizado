"""Compatibilidad para llamadas internas que esperan la respuesta de disponibilidad."""

from collections.abc import Mapping

from services.ms3_presupuestos.adapters.inbound.http.presentar_inventario import presentar_disponibilidad
from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import ResultadoDisponibilidad
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import Bloqueo, ConsultaInventarioSQL
from services.ms3_presupuestos.application.use_cases.inventario.consultar_disponibilidad import (
    DisponibilidadConsultada,
    consultar_disponibilidad,
)


def evaluar(
    uow: UnidadDeTrabajo,
    requeridos: Mapping[int, int],
    *,
    orden_id: int | None = None,
    bloquear: bool = False,
    bloqueo: Bloqueo | None = None,
) -> ResultadoDisponibilidad:
    inventario = ConsultaInventarioSQL(uow, bloquear, bloqueo)
    repuestos = consultar_disponibilidad(inventario, requeridos, orden_id)
    return presentar_disponibilidad(DisponibilidadConsultada(orden_id, repuestos))
