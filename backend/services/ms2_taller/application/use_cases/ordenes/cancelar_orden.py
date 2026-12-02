"""Solicitud y confirmación de cancelación antes de la primera aprobación."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
    OrdenObservacionInvalidaError,
    OrdenTransicionNoPermitidaError,
)
from services.ms2_taller.application.ports.ordenes import OrdenParaTransicion
from services.ms2_taller.domain.rules.transiciones_orden import (
    EstadoOrdenDesconocidoError,
    EventoOrden,
    TransicionOrdenNoPermitidaError,
    resolver_transicion,
)
from shared.domain.estados_orden import (
    CANCELADO,
    ESPERANDO_APROBACION_PRESUPUESTO,
    ESPERANDO_DIAGNOSTICO,
    RECIBIDO,
)
from shared.domain.identidad import NombreRol, PrincipalAutenticado


ESTADOS_CANCELABLES = (RECIBIDO, ESPERANDO_DIAGNOSTICO, ESPERANDO_APROBACION_PRESUPUESTO)


@dataclass(frozen=True)
class SolicitudParaCancelar:
    cliente_usuario_id: int
    motivo: str
    estado: str


class AprobacionInicialVerificada(Protocol):
    aprobacion_registrada: bool


class VerificadorAprobacionInicial(Protocol):
    def consultar(self, orden_id: int, token: str) -> AprobacionInicialVerificada: ...


class PersistenciaCancelacion(Protocol):
    def transaccion(self, mensaje_error: str) -> AbstractContextManager[None]: ...

    def bloquear_orden(self, orden_id: int) -> OrdenParaTransicion: ...

    def obtener_propietario(self, orden_id: int) -> int | None: ...

    def buscar_solicitud(self, orden_id: int) -> SolicitudParaCancelar | None: ...

    def guardar_solicitud(
        self, orden: OrdenParaTransicion, cliente_id: int, motivo: str,
    ) -> None: ...

    def guardar_confirmacion(
        self, orden: OrdenParaTransicion, destino: int, administrador_id: int, motivo: str,
    ) -> None: ...


def solicitar_cancelacion(
    persistencia: PersistenciaCancelacion,
    verificador: VerificadorAprobacionInicial,
    *,
    orden_id: int,
    principal: PrincipalAutenticado,
    token: str,
    motivo: str,
) -> bool:
    """Indica si se creó la solicitud o si se devolvió un reintento idéntico."""
    if NombreRol.CLIENTE not in principal.roles:
        raise OrdenEstadoNoAutorizadoError("Se requiere rol Cliente")
    motivo = motivo.strip()
    if not motivo:
        raise OrdenObservacionInvalidaError("El motivo de cancelación no puede estar vacío")

    with persistencia.transaccion("No fue posible registrar la solicitud de cancelación"):
        orden = persistencia.bloquear_orden(orden_id)
        if persistencia.obtener_propietario(orden_id) != principal.usuario_id:
            raise OrdenNoEncontradaError("Orden no encontrada")
        existente = persistencia.buscar_solicitud(orden_id)
        if existente is not None:
            if existente.cliente_usuario_id == principal.usuario_id and existente.motivo == motivo:
                return False
            raise OrdenTransicionNoPermitidaError("La orden ya tiene una solicitud de cancelación")
        if orden.estado_codigo not in ESTADOS_CANCELABLES:
            raise OrdenTransicionNoPermitidaError(
                "La cancelación solo se puede solicitar antes de la primera aprobación"
            )
        if verificador.consultar(orden_id, token).aprobacion_registrada:
            raise OrdenTransicionNoPermitidaError(
                "No se puede cancelar: ya existe una aprobación inicial del presupuesto"
            )
        persistencia.guardar_solicitud(orden, principal.usuario_id, motivo)
        return True


def confirmar_cancelacion(
    persistencia: PersistenciaCancelacion,
    verificador: VerificadorAprobacionInicial,
    *,
    orden_id: int,
    principal: PrincipalAutenticado,
    token: str,
) -> None:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")

    with persistencia.transaccion("No fue posible confirmar la cancelación"):
        orden = persistencia.bloquear_orden(orden_id)
        solicitud = persistencia.buscar_solicitud(orden_id)
        if solicitud is None:
            raise OrdenTransicionNoPermitidaError(
                "No existe una solicitud de cancelación pendiente"
            )
        if solicitud.estado == "confirmada" and orden.estado_codigo == CANCELADO:
            return
        if solicitud.estado != "pendiente" or orden.estado_codigo not in ESTADOS_CANCELABLES:
            raise OrdenTransicionNoPermitidaError(
                "La solicitud ya no se puede confirmar en el estado actual"
            )
        if verificador.consultar(orden_id, token).aprobacion_registrada:
            raise OrdenTransicionNoPermitidaError(
                "No se puede confirmar: existe una aprobación inicial del presupuesto"
            )
        try:
            destino = resolver_transicion(
                orden.estado_codigo, EventoOrden.CANCELACION_SOLICITADA_CONFIRMADA,
            )
        except (EstadoOrdenDesconocidoError, TransicionOrdenNoPermitidaError) as exc:
            raise OrdenTransicionNoPermitidaError(str(exc)) from exc

        persistencia.guardar_confirmacion(orden, destino, principal.usuario_id, solicitud.motivo)
