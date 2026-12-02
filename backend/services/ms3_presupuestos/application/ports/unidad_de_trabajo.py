"""Límite transaccional requerido por los casos de uso de escritura."""

from contextlib import AbstractContextManager
from typing import Protocol


class UnidadDeTrabajo(Protocol):
    def transaccion(self) -> AbstractContextManager: ...
