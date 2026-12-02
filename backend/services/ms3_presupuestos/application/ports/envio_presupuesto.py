"""Registro transaccional del envío de una versión de presupuesto."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VersionParaEnviar:
    numero: int
    ultima: int
    enviada: bool
    tiene_items: bool
    items_sin_precio: tuple[str, ...]
    con_aprobacion: bool


class RegistroEnvio(Protocol):
    def transaccion(self) -> AbstractContextManager[None]: ...
    def bloquear_version(self) -> VersionParaEnviar: ...
    def confirmar_envio(self) -> None: ...
