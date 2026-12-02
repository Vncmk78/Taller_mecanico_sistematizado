"""Caso de uso de cambio directo de estado de una orden."""
from collections.abc import Set

from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenEstadoInvalidoError,
    OrdenEstadoNoAutorizadoError,
    OrdenTransicionNoPermitidaError,
)
from services.ms2_taller.application.ports.ordenes import PersistenciaTransiciones
from services.ms2_taller.domain.rules.observaciones_orden import normalizar_observacion
from services.ms2_taller.domain.rules.transiciones_orden import (
    EstadoOrdenDesconocidoError,
    EventoOrden,
    TRANSICIONES_PERMITIDAS,
    TransicionOrdenNoPermitidaError,
    validar_transicion,
)
from shared.domain.estados_orden import CANCELADO
from shared.domain.identidad import NombreRol


# El PATCH solo permite las transiciones cuyo hecho de negocio puede comprobar
# por sí mismo. Los eventos sin operación coordinadora quedan bloqueados hasta
# que su flujo específico se implemente.
_OPERACIONES_ESPECIFICAS_POR_EVENTO = {
    EventoOrden.PRIMERA_ASIGNACION: "PUT /ordenes/{orden_id}/mecanico",
    EventoOrden.ENVIO_PRIMER_PRESUPUESTO:
        "POST /ordenes/{orden_id}/envios-presupuesto",
    EventoOrden.PRIMERA_APROBACION_CON_REPUESTOS:
        "POST /ordenes/{orden_id}/decisiones-presupuesto",
    EventoOrden.PRIMERA_APROBACION_SIN_REPUESTOS:
        "POST /ordenes/{orden_id}/decisiones-presupuesto",
    EventoOrden.ENTREGA_FISICA: "POST /ordenes/{orden_id}/entrega",
}

_EVENTOS_SIN_OPERACION_FUNCIONAL = {
    EventoOrden.DISPONIBILIDAD_REPUESTOS:
        "La disponibilidad de repuestos aún no tiene una operación verificada",
    EventoOrden.ENTREGA_FISICA:
        "La entrega requiere el registro válido de entrega, aún no disponible",
    EventoOrden.RECHAZO_PRIMER_PRESUPUESTO:
        "Usa la operación específica de decisión del presupuesto",
    EventoOrden.CANCELACION_SOLICITADA_CONFIRMADA:
        "La cancelación requiere su flujo de negocio específico, aún no disponible",
}


def cambiar_estado(
    persistencia: PersistenciaTransiciones,
    *,
    orden_id: int,
    estado_destino: int,
    actor_id: int,
    roles: Set[str],
    observacion: str | None,
) -> None:
    with persistencia.transaccion("No fue posible cambiar el estado de la orden"):
        orden = persistencia.bloquear_orden(orden_id)
        _validar_cambio_directo(
            orden.estado_codigo, estado_destino, orden.mecanico_actual_id,
            actor_id, roles, observacion,
        )
        persistencia.registrar_cambio(
            orden, estado_destino, actor_id, normalizar_observacion(estado_destino, observacion),
        )


def _validar_cambio_directo(
    estado_actual: int,
    estado_destino: int,
    mecanico_actual_id: int | None,
    actor_id: int,
    roles: Set[str],
    observacion: str | None,
) -> None:
    es_mecanico_asignado = NombreRol.MECANICO in roles and mecanico_actual_id == actor_id
    if not (NombreRol.ADMINISTRADOR in roles or es_mecanico_asignado):
        raise OrdenEstadoNoAutorizadoError(
            "No tienes permiso para cambiar el estado de esta orden"
        )

    try:
        validar_transicion(estado_actual, estado_destino)
    except EstadoOrdenDesconocidoError as exc:
        raise OrdenEstadoInvalidoError(str(exc)) from exc
    except TransicionOrdenNoPermitidaError as exc:
        raise OrdenTransicionNoPermitidaError(str(exc)) from exc

    # El contrato existente exige motivo para Cancelado. Mantener primero
    # ese error de validación (422); un motivo válido no sustituye el flujo
    # de negocio de rechazo/cancelación, que se bloquea más abajo.
    if estado_destino == CANCELADO:
        normalizar_observacion(estado_destino, observacion)

    for (origen, evento), destino in TRANSICIONES_PERMITIDAS.items():
        if origen == estado_actual and destino == estado_destino:
            operacion = _OPERACIONES_ESPECIFICAS_POR_EVENTO.get(evento)
            if operacion is not None:
                raise OrdenTransicionNoPermitidaError(
                    f"Esta transición requiere la operación específica {operacion}"
                )
            motivo_bloqueo = _EVENTOS_SIN_OPERACION_FUNCIONAL.get(evento)
            if motivo_bloqueo is not None:
                raise OrdenTransicionNoPermitidaError(motivo_bloqueo)

            if evento == EventoOrden.FINALIZACION_TRABAJO and not es_mecanico_asignado:
                raise OrdenEstadoNoAutorizadoError(
                    "Solo el mecánico asignado puede finalizar el trabajo"
                )
