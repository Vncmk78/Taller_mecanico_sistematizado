"""Aplica en el inventario el cierre confirmado por el servicio de órdenes."""
from services.ms3_presupuestos.models.orden_cancelada import OrdenCancelada
from services.ms3_presupuestos.persistencia import ConflictoDeDatos, UnidadDeTrabajo


def exigir_orden_no_cancelada(uow: UnidadDeTrabajo, orden_id: int) -> None:
    """Requiere el bloqueo de inventario de la orden en esta transacción."""
    if uow.sesion.get(OrdenCancelada, orden_id) is not None:
        raise ConflictoDeDatos(f"La orden {orden_id} está Cancelada")
