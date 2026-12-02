"""Aplica en el inventario el cierre confirmado por el servicio de órdenes."""
from services.ms3_presupuestos.infrastructure.config import settings
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.cancelaciones_sql import cancelacion_registrada
from services.ms3_presupuestos.application.use_cases.ordenes.validar_cancelacion import exigir_orden_activa


def exigir_orden_no_cancelada(uow: UnidadDeTrabajo, orden_id: int) -> None:
    """Requiere el bloqueo de inventario de la orden en esta transacción."""
    # La imagen puede llegar antes que su migración. Habilitar el receptor
    # después de migrar permite mantener operativo el inventario durante el cambio.
    if settings.MS2_CANCELACION_SECRET is None:
        return
    exigir_orden_activa(orden_id, cancelacion_registrada(uow, orden_id))
