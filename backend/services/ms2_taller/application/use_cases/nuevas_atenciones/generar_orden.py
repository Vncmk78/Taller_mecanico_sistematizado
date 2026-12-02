"""Genera una orden a partir de una solicitud revisada, o recupera la ya vinculada."""

from services.ms2_taller.application.ports.repositorio_nuevas_atenciones import RegistroGeneracion
from services.ms2_taller.domain.rules.nuevas_atenciones import (
    NuevaAtencionConflictoError, exigir_administrador, validar_generacion,
)
from shared.domain.identidad import PrincipalAutenticado


def generar[Solicitud, Orden](
    registro: RegistroGeneracion[Solicitud, Orden], solicitud_id: int, principal: PrincipalAutenticado,
) -> tuple[Solicitud, Orden, bool]:
    exigir_administrador(principal)
    with registro.transaccion():
        contexto = registro.bloquear_solicitud(solicitud_id)
        if contexto.orden_generada_id is not None:
            orden = registro.recuperar_orden(contexto.orden_generada_id, contexto.vehiculo_id)
            if orden is None:
                raise NuevaAtencionConflictoError("La asociación histórica de la solicitud requiere revisión")
            return contexto.solicitud, orden, False

        validar_generacion(contexto.situacion, contexto.estado_antecedente)
        orden = registro.crear_y_vincular_orden(contexto.vehiculo_id, principal.usuario_id)
        return contexto.solicitud, orden, True
