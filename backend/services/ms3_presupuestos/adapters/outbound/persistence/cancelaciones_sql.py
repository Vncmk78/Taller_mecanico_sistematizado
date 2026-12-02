"""Consulta el recibo de cancelación mientras se mantiene el bloqueo de orden."""

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models.orden_cancelada import OrdenCancelada


def cancelacion_registrada(uow: UnidadDeTrabajo, orden_id: int) -> bool:
    return uow.sesion.get(OrdenCancelada, orden_id) is not None
