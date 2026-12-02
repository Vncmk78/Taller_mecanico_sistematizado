"""Efectos persistentes del intento de ingreso a la cuenta consultada."""
from typing import Protocol


class RegistroIntentos(Protocol):
    def registrar_fallo(self) -> None: ...
    def reiniciar(self) -> None: ...


class PersistenciaAutenticacionError(Exception):
    """La operación no pudo persistirse o consultarse de manera segura."""
