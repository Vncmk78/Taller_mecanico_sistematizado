"""Verificación y asignación del responsable de una orden."""
from contextlib import AbstractContextManager
from typing import Protocol

from services.ms2_taller.application.use_cases.ordenes.errores import (
    AutoasignacionMecanicoError,
    OrdenEstadoNoAutorizadoError,
    OrdenTerminalError,
)
from services.ms2_taller.application.ports.ordenes import OrdenParaTransicion
from services.ms2_taller.domain.rules.transiciones_orden import (
    EventoOrden,
    TransicionOrdenTerminalError,
    resolver_transicion,
    validar_estado_no_terminal,
)
from shared.domain.estados_orden import RECIBIDO
from shared.domain.identidad import NombreRol, PrincipalAutenticado


class VerificadorMecanicos(Protocol):
    def verificar(self, mecanico_id: int, token: str) -> None: ...


class PersistenciaAsignacion(Protocol):
    def transaccion(self, mensaje_error: str) -> AbstractContextManager[None]: ...

    def bloquear_orden(self, orden_id: int) -> OrdenParaTransicion: ...

    def validar_capacidad(
        self, orden: OrdenParaTransicion, mecanico_id: int, administrador_id: int,
    ) -> None: ...

    def guardar_asignacion(
        self,
        orden: OrdenParaTransicion,
        mecanico_id: int,
        administrador_id: int,
        observacion: str | None,
        estado_nuevo: int | None,
    ) -> None: ...


def verificar_y_asignar_mecanico(
    persistencia: PersistenciaAsignacion,
    verificador: VerificadorMecanicos,
    *,
    orden_id: int,
    mecanico_id: int,
    principal: PrincipalAutenticado,
    token: str,
    observacion: str | None,
) -> None:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise OrdenEstadoNoAutorizadoError("Se requiere rol Administrador")
    if NombreRol.MECANICO in principal.roles and mecanico_id == principal.usuario_id:
        raise AutoasignacionMecanicoError("Un mecánico no puede autoasignarse una orden")
    verificador.verificar(mecanico_id, token)
    asignar_mecanico(
        persistencia, orden_id=orden_id, mecanico_id=mecanico_id,
        administrador_id=principal.usuario_id, observacion=observacion,
    )


def asignar_mecanico(
    persistencia: PersistenciaAsignacion,
    *,
    orden_id: int,
    mecanico_id: int,
    administrador_id: int,
    observacion: str | None,
) -> None:
    with persistencia.transaccion("No fue posible asignar el mecánico"):
        orden = persistencia.bloquear_orden(orden_id)
        try:
            validar_estado_no_terminal(orden.estado_codigo)
        except TransicionOrdenTerminalError as exc:
            raise OrdenTerminalError(
                "No se puede cambiar el mecánico de una orden terminal"
            ) from exc

        if orden.mecanico_actual_id == mecanico_id:
            return

        persistencia.validar_capacidad(orden, mecanico_id, administrador_id)
        estado_nuevo = None
        if orden.mecanico_actual_id is None and orden.estado_codigo == RECIBIDO:
            estado_nuevo = resolver_transicion(orden.estado_codigo, EventoOrden.PRIMERA_ASIGNACION)
        persistencia.guardar_asignacion(
            orden, mecanico_id, administrador_id, observacion, estado_nuevo,
        )
