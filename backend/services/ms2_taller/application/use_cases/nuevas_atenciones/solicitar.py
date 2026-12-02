"""Registra una nueva atención de una orden cancelada del cliente."""

from services.ms2_taller.application.ports.repositorio_nuevas_atenciones import RegistroSolicitud
from services.ms2_taller.domain.rules.nuevas_atenciones import (
    NuevaAtencionConflictoError, exigir_orden_cancelada, normalizar_solicitud,
)
from shared.domain.identidad import PrincipalAutenticado


def solicitar[Solicitud](
    registro: RegistroSolicitud[Solicitud], *,
    orden_id: int, principal: PrincipalAutenticado, descripcion: str,
) -> tuple[Solicitud, bool]:
    descripcion = normalizar_solicitud(principal, descripcion)
    with registro.transaccion():
        orden = registro.bloquear_orden_propia(orden_id, principal.usuario_id)
        exigir_orden_cancelada(orden.estado)
        existente = registro.buscar_solicitud_activa(orden_id)
        if existente is not None:
            if existente.situacion == "pendiente" and existente.descripcion == descripcion:
                return existente.solicitud, False
            raise NuevaAtencionConflictoError(
                "La orden ya tiene una solicitud de nueva atención pendiente o aceptada"
            )
        return registro.guardar_solicitud(orden, principal.usuario_id, descripcion), True
