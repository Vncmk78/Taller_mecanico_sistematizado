"""Estados de la orden que condicionan la gestión de su presupuesto."""
from shared.domain.estados_orden import (
    CANCELADO, ENTREGADO, ESPERANDO_APROBACION_PRESUPUESTO as ESPERANDO_APROBACION, ESTADOS_ORDEN,
)


class OrdenEnConflicto(Exception):
    pass


ESTADOS_CERRADOS = frozenset({ENTREGADO, CANCELADO})
# El estado de la orden vive en MS2 (§8). MS3 lo lee al verificar la orden
# (GET /ordenes/{id}) y aplica estas reglas ANTES de escribir nada.



def nombre_estado(estado: int | None) -> str:
    return ESTADOS_ORDEN.get(estado, "desconocido") if estado is not None else "desconocido"


def orden_cerrada(estado: int | None) -> bool:
    return estado in ESTADOS_CERRADOS


def exigir_orden_abierta(orden_id: int, estado: int | None) -> None:
    """Una orden Entregada o Cancelada ya no admite presupuestos, versiones ni decisiones."""
    if orden_cerrada(estado):
        raise OrdenEnConflicto(
            f"La orden {orden_id} está {nombre_estado(estado)}: su presupuesto ya no admite "
            "cambios ni decisiones"
        )


def exigir_estado_para_decidir(orden_id: int, estado: int | None, *, primera: bool) -> None:
    """La primera decisión solo cabe si la orden espera la aprobación (estado 3).

    Si MS2 no informó el estado (None) se deja pasar: MS2 valida al aplicar.
    """
    exigir_orden_abierta(orden_id, estado)
    if primera and estado is not None and estado != ESPERANDO_APROBACION:
        raise OrdenEnConflicto(
            f"La orden {orden_id} no está esperando la aprobación del presupuesto "
            f"(estado actual: {nombre_estado(estado)})"
        )
