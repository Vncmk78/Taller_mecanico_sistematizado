"""Operaciones requeridas para recibir un aviso idempotente."""
from contextlib import AbstractContextManager
from typing import Protocol, TypeVar
from uuid import UUID

from services.ms1_auth.domain.entities.notificacion import AvisoOrden

Notificacion = TypeVar("Notificacion", covariant=True)


class DestinatarioNotificacionInvalidoError(Exception):
    """El identificador no corresponde a un cliente activo de MS1."""


class PersistenciaNotificacionError(Exception):
    """No fue posible persistir o consultar el aviso."""


class EventoYaRegistrado(Exception):
    """La escritura compitió por una clave única cuya fila podría existir."""


class RegistroAvisos(Protocol[Notificacion]):
    def transaccion(self) -> AbstractContextManager[None]: ...
    def buscar(self, evento_id: UUID) -> Notificacion | None: ...
    def cliente_activo(self, usuario_id: int) -> bool: ...
    def encolar(self, aviso: AvisoOrden) -> Notificacion: ...
