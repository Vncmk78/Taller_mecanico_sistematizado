"""Aplica en el inventario el cierre confirmado por el servicio de órdenes."""
from services.ms3_presupuestos.infrastructure.config import settings
from services.ms3_presupuestos.adapters.outbound.persistence.models.orden_cancelada import OrdenCancelada
from services.ms3_presupuestos.adapters.outbound.persistence import ConflictoDeDatos, UnidadDeTrabajo


def exigir_orden_no_cancelada(uow: UnidadDeTrabajo, orden_id: int) -> None:
    """Requiere el bloqueo de inventario de la orden en esta transacción."""
    # La imagen puede llegar antes que su migración. Habilitar el receptor
    # después de migrar permite mantener operativo el inventario durante el cambio.
    if settings.MS2_CANCELACION_SECRET is None:
        return
    if uow.sesion.get(OrdenCancelada, orden_id) is not None:
        raise ConflictoDeDatos(f"La orden {orden_id} está Cancelada")
