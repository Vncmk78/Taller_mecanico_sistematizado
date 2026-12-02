"""Contrato de escritura de los vehículos registrados en MS2."""
from collections.abc import Mapping
from contextlib import AbstractContextManager
from typing import Protocol, TypeVar

VehiculoLeido = TypeVar("VehiculoLeido", covariant=True)
Campo = str | int | None


class PatenteDuplicadaError(Exception):
    """La patente exacta ya se encuentra registrada."""


class PersistenciaVehiculoError(Exception):
    """La operación de persistencia no pudo completarse de forma segura."""


class VehiculoNoEncontradoError(Exception):
    """No existe un vehículo propio que coincida con el identificador."""


class EscrituraVehiculos(Protocol[VehiculoLeido]):
    def transaccion_alta(self) -> AbstractContextManager[None]: ...
    def patente_existe(self, patente: str) -> bool: ...
    def guardar(self, cliente_id: int, datos: Mapping[str, Campo]) -> VehiculoLeido: ...
