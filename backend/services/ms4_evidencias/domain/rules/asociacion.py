"""Reglas para incorporar una evidencia a una orden y a su presupuesto."""
from shared.domain.estados_orden import CANCELADO, ENTREGADO

ESTADOS_ORDEN_CERRADA = frozenset({ENTREGADO, CANCELADO})


class OrdenCerrada(Exception):
    pass


class PresupuestoDeOtraOrden(Exception):
    pass


def exigir_orden_abierta(estado_codigo: int | None) -> None:
    if estado_codigo in ESTADOS_ORDEN_CERRADA:
        raise OrdenCerrada


def exigir_misma_orden(orden_id: int, orden_del_presupuesto: int) -> None:
    if orden_id != orden_del_presupuesto:
        raise PresupuestoDeOtraOrden
