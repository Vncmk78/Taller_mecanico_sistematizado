"""Registra una revisión, sea aceptación o rechazo, con reintentos idempotentes."""
from typing import TypeVar

from services.ms2_taller.application.ports.repositorio_nuevas_atenciones import RegistroRevision
from services.ms2_taller.domain.rules.nuevas_atenciones import (
    exigir_administrador, normalizar_revision, revision_repetida,
)
from shared.domain.identidad import PrincipalAutenticado

Solicitud = TypeVar("Solicitud")


def revisar(
    registro: RegistroRevision[Solicitud], principal: PrincipalAutenticado,
    decision: str, respuesta: str,
) -> Solicitud:
    exigir_administrador(principal)
    respuesta = normalizar_revision(decision, respuesta)
    with registro.transaccion():
        situacion, anterior = registro.bloquear_solicitud()
        if revision_repetida(situacion, anterior, decision, respuesta):
            return registro.conservar_revision()
        return registro.guardar_revision(decision, respuesta, principal.usuario_id)
