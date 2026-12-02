"""Consulta existencias físicas y calcula el stock disponible por repuesto."""

from dataclasses import dataclass

from services.ms3_presupuestos.application.ports.repositorio_inventario import ConsultaStock
from services.ms3_presupuestos.domain.rules.disponibilidad import Existencia
from services.ms3_presupuestos.domain.rules.inventario import esta_bajo_umbral, resolver_umbral


@dataclass(frozen=True)
class EstadoStock:
    existencia: Existencia
    comprometido: int
    disponible: int
    umbral_efectivo: int | None
    bajo_umbral: bool
    compromisos: tuple[tuple[int, int], ...]


def consultar_stock(
    inventario: ConsultaStock, repuesto_id: int, general: int | None = None,
) -> EstadoStock:
    repuesto = inventario.leer_repuesto(repuesto_id)
    if general is None:
        general = inventario.umbral_general()
    compromisos = inventario.compromisos_del_repuesto(repuesto_id)
    comprometido = sum(compromisos.values())
    efectivo = resolver_umbral(repuesto.umbral_particular, general)
    existencia = repuesto.existencia
    return EstadoStock(
        existencia,
        comprometido,
        existencia.stock - comprometido,
        efectivo,
        esta_bajo_umbral(existencia.stock, efectivo),
        tuple(sorted(compromisos.items())),
    )
