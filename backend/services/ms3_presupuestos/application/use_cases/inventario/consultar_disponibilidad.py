"""Evalúa el inventario que se puede usar con o sin una orden asociada."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, RecursoNoEncontrado
from services.ms3_presupuestos.application.ports.repositorio_inventario import ConsultaConsumos, ConsultaInventario
from services.ms3_presupuestos.application.ports.repositorio_presupuestos import ConsultaPresupuestoVigente
from services.ms3_presupuestos.domain.rules.disponibilidad import (
    Disponibilidad,
    cantidades_por_repuesto,
    evaluar_existencia,
    unidades,
)
from services.ms3_presupuestos.domain.rules.reservas import unidades_pendientes


@dataclass(frozen=True)
class DisponibilidadConsultada:
    orden_id: int | None
    repuestos: list[Disponibilidad]
    presupuesto_id: int | None = None
    version: int | None = None

    @property
    def disponible(self) -> bool:
        return all(repuesto.alcanza for repuesto in self.repuestos)


def consultar_disponibilidad(
    inventario: ConsultaInventario, requeridos: Mapping[int, int], orden_id: int | None,
) -> list[Disponibilidad]:
    existencias = inventario.existencias(requeridos.keys())
    faltantes = sorted(requeridos.keys() - existencias.keys())
    if faltantes:
        raise RecursoNoEncontrado("No existen los repuestos: " + ", ".join(map(str, faltantes)))
    compromisos = inventario.compromisos(requeridos.keys())
    return [
        evaluar_existencia(existencias[rid], cantidad, orden_id, compromisos.get(rid, {}))
        for rid, cantidad in sorted(requeridos.items())
    ]


def pendientes_de_partidas(
    partidas: tuple[tuple[int, Decimal], ...], consumido: Mapping[int, int],
) -> dict[int, int]:
    requeridos = {rid: unidades(cantidad) for rid, cantidad in cantidades_por_repuesto(partidas).items()}
    return unidades_pendientes(requeridos, consumido)


def pendientes_de_orden(
    presupuestos: ConsultaPresupuestoVigente, consumos: ConsultaConsumos, orden_id: int,
) -> tuple[int, int, dict[int, int]]:
    presupuesto = presupuestos.de_orden(orden_id)
    if presupuesto is None:
        raise RecursoNoEncontrado(f"La orden {orden_id} no tiene presupuesto")
    version = presupuesto.version
    if version is None:
        raise ConflictoDeDatos(f"La orden {orden_id} no tiene un presupuesto aprobado")
    pendientes = pendientes_de_partidas(version.partidas, consumos.consumido_por_orden(orden_id))
    return presupuesto.presupuesto_id, version.numero, pendientes


def consultar_disponibilidad_de_orden(
    inventario: ConsultaInventario,
    presupuestos: ConsultaPresupuestoVigente,
    consumos: ConsultaConsumos,
    orden_id: int,
) -> DisponibilidadConsultada:
    presupuesto_id, numero, pendientes = pendientes_de_orden(presupuestos, consumos, orden_id)
    repuestos = consultar_disponibilidad(inventario, pendientes, orden_id) if pendientes else []
    return DisponibilidadConsultada(orden_id, repuestos, presupuesto_id, numero)
