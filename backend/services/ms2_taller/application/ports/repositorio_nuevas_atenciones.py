"""Registro de la revisión administrativa de una nueva atención."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol, TypeVar

Solicitud = TypeVar("Solicitud", covariant=True)


class RegistroRevision(Protocol[Solicitud]):
    def transaccion(self) -> AbstractContextManager[None]: ...
    def bloquear_solicitud(self) -> tuple[str, str | None]: ...
    def conservar_revision(self) -> Solicitud: ...
    def guardar_revision(self, decision: str, respuesta: str, administrador_id: int) -> Solicitud: ...



@dataclass(frozen=True)
class ContextoGeneracion[Solicitud]:
    solicitud: Solicitud
    vehiculo_id: int
    situacion: str
    orden_generada_id: int | None
    estado_antecedente: int


class RegistroGeneracion[Solicitud, Orden](Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def bloquear_solicitud(self, solicitud_id: int) -> ContextoGeneracion[Solicitud]: ...
    def recuperar_orden(self, orden_id: int, vehiculo_id: int) -> Orden | None: ...
    def crear_y_vincular_orden(self, vehiculo_id: int, administrador_id: int) -> Orden: ...


class PersistenciaNuevaAtencionError(Exception):
    """La operación no pudo completarse contra la base propia de MS2."""
