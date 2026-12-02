"""Procesa el aviso y tolera entregas concurrentes del mismo evento."""
from typing import TypeVar

from services.ms1_auth.application.ports.repositorio_notificaciones import (
    DestinatarioNotificacionInvalidoError, EventoYaRegistrado, PersistenciaNotificacionError,
    RegistroAvisos,
)
from services.ms1_auth.domain.entities.notificacion import AvisoOrden

Notificacion = TypeVar("Notificacion")


def recibir_aviso(
    registro: RegistroAvisos[Notificacion], aviso: AvisoOrden,
) -> tuple[Notificacion, bool]:
    try:
        with registro.transaccion():
            existente = registro.buscar(aviso.evento_id)
            if existente is not None:
                return existente, True
            if not registro.cliente_activo(aviso.cliente_usuario_id):
                raise DestinatarioNotificacionInvalidoError
            return registro.encolar(aviso), False
    except EventoYaRegistrado as exc:
        existente = registro.buscar(aviso.evento_id)
        if existente is not None:
            return existente, True
        raise PersistenciaNotificacionError from exc
