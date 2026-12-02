"""Casos de uso que aplican hechos de presupuesto e inventario a una orden."""
from collections.abc import Set

from services.ms2_taller.application.use_cases.ordenes.errores import (
    DecisionNoAplicableError,
    DecisionNoVisibleError,
    DisponibilidadRepuestosNoVisibleError,
    EnvioPresupuestoNoVisibleError,
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
    OrdenTransicionNoPermitidaError,
)
from services.ms2_taller.application.ports.ordenes import (
    PersistenciaTransiciones,
    ReferenciaTransicion,
    TipoReferenciaTransicion,
    TransicionAplicada,
    VerificadorDecisiones,
    VerificadorDisponibilidadRepuestos,
    VerificadorEnviosPresupuesto,
)
from services.ms2_taller.domain.rules.observaciones_orden import normalizar_observacion
from services.ms2_taller.domain.rules.transiciones_orden import (
    EstadoOrdenDesconocidoError,
    EventoOrden,
    TransicionOrdenNoPermitidaError,
    resolver_transicion,
)
from shared.domain.identidad import NombreRol


def aplicar_decision_presupuesto(
    persistencia: PersistenciaTransiciones,
    verificador: VerificadorDecisiones,
    *,
    orden_id: int,
    decision_id: int,
    actor_id: int,
    roles: Set[str],
    token: str,
) -> TransicionAplicada:
    """Registra una vez el efecto de la primera decisión del cliente propietario."""
    with persistencia.transaccion("No fue posible aplicar la decisión"):
        if NombreRol.CLIENTE not in roles:
            raise OrdenEstadoNoAutorizadoError("Se requiere rol Cliente")
        orden = persistencia.bloquear_orden(orden_id)
        if persistencia.obtener_propietario(orden_id) != actor_id:
            raise OrdenNoEncontradaError("Orden no encontrada")

        referencia = ReferenciaTransicion(TipoReferenciaTransicion.DECISION, decision_id)
        historial = persistencia.buscar_transicion(referencia)
        if historial is not None:
            if historial.orden_id != orden_id or historial.actor_usuario_id != actor_id:
                raise DecisionNoVisibleError("Decisión no encontrada")
            return historial

        decision = verificador.consultar(decision_id, token)
        if (decision.decision_id != decision_id or decision.orden_id != orden_id
                or decision.cliente_usuario_id != actor_id):
            raise DecisionNoVisibleError("Decisión no encontrada")
        if not decision.primera_decision:
            raise DecisionNoAplicableError("Una modificación no produce esta transición inicial")

        if decision.decision == "rechazado":
            evento = EventoOrden.RECHAZO_PRIMER_PRESUPUESTO
        elif decision.repuestos_disponibles is True:
            evento = EventoOrden.PRIMERA_APROBACION_CON_REPUESTOS
        elif decision.repuestos_disponibles is False:
            evento = EventoOrden.PRIMERA_APROBACION_SIN_REPUESTOS
        else:
            raise DecisionNoAplicableError("La aprobación no conserva una evaluación de stock")

        destino = _resolver_destino(orden.estado_codigo, evento)
        motivo = decision.motivo if decision.decision == "rechazado" else None
        return persistencia.registrar_cambio(
            orden, destino, actor_id,
            observacion=normalizar_observacion(destino, motivo),
            referencia=referencia,
        )


def aplicar_envio_inicial_presupuesto(
    persistencia: PersistenciaTransiciones,
    verificador: VerificadorEnviosPresupuesto,
    *,
    orden_id: int,
    presupuesto_id: int,
    actor_id: int,
    roles: Set[str],
    token: str,
) -> TransicionAplicada:
    """Avanza a espera de aprobación al confirmar el primer envío en MS3."""
    with persistencia.transaccion("No fue posible aplicar el envío del presupuesto"):
        if NombreRol.ADMINISTRADOR not in roles:
            raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")
        orden = persistencia.bloquear_orden(orden_id)

        referencia = ReferenciaTransicion(TipoReferenciaTransicion.ENVIO, presupuesto_id)
        historial = persistencia.buscar_transicion(referencia)
        if historial is not None:
            if historial.orden_id != orden_id:
                raise EnvioPresupuestoNoVisibleError("Envío inicial no encontrado")
            return historial

        envio = verificador.consultar(presupuesto_id, token)
        if envio.orden_id != orden_id or envio.presupuesto_id != presupuesto_id:
            raise EnvioPresupuestoNoVisibleError("Envío inicial no encontrado")

        destino = _resolver_destino(orden.estado_codigo, EventoOrden.ENVIO_PRIMER_PRESUPUESTO)
        return persistencia.registrar_cambio(orden, destino, actor_id, referencia=referencia)


def aplicar_disponibilidad_repuestos(
    persistencia: PersistenciaTransiciones,
    verificador: VerificadorDisponibilidadRepuestos,
    *,
    orden_id: int,
    clave_operacion: str,
    actor_id: int,
    roles: Set[str],
    token: str,
) -> TransicionAplicada:
    """Avanza a reparación con una reserva de repuestos confirmada en MS3."""
    with persistencia.transaccion("No fue posible aplicar la disponibilidad de repuestos"):
        if NombreRol.ADMINISTRADOR not in roles:
            raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")
        orden = persistencia.bloquear_orden(orden_id)

        referencia = ReferenciaTransicion(TipoReferenciaTransicion.DISPONIBILIDAD, clave_operacion)
        historial = persistencia.buscar_transicion(referencia)
        if historial is not None:
            if historial.orden_id != orden_id:
                raise DisponibilidadRepuestosNoVisibleError("Reserva de repuestos no encontrada")
            return historial

        hecho = verificador.consultar(orden_id, clave_operacion, token)
        if hecho.orden_id != orden_id or hecho.clave_operacion != clave_operacion:
            raise DisponibilidadRepuestosNoVisibleError("Reserva de repuestos no encontrada")

        destino = _resolver_destino(orden.estado_codigo, EventoOrden.DISPONIBILIDAD_REPUESTOS)
        return persistencia.registrar_cambio(
            orden, destino, actor_id,
            observacion="Disponibilidad de repuestos confirmada por MS3",
            referencia=referencia,
        )


def _resolver_destino(estado_actual: int, evento: EventoOrden) -> int:
    try:
        return resolver_transicion(estado_actual, evento)
    except (EstadoOrdenDesconocidoError, TransicionOrdenNoPermitidaError) as exc:
        raise OrdenTransicionNoPermitidaError(str(exc)) from exc
