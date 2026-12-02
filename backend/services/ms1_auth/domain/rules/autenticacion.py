"""Reglas de credenciales y vigencia del bloqueo de una cuenta."""
from datetime import datetime, timezone
from math import ceil


class CredencialesInvalidasError(Exception):
    """El correo, la contraseña o el estado de la cuenta no permiten ingresar."""


class CuentaBloqueadaError(Exception):
    """La cuenta está bloqueada temporalmente por intentos fallidos repetidos.

    Lleva los segundos que faltan para que el bloqueo expire, de modo que el
    router pueda anunciarlos en la cabecera `Retry-After`.
    """

    def __init__(self, segundos_restantes: int) -> None:
        super().__init__(
            "Demasiados intentos fallidos. Inténtalo de nuevo más tarde"
        )
        self.segundos_restantes = segundos_restantes


def segundos_de_bloqueo(hasta: datetime | None, ahora: datetime) -> int:
    if hasta is None:
        return 0
    if hasta.tzinfo is None:
        hasta = hasta.replace(tzinfo=timezone.utc)
    return max(0, ceil((hasta - ahora).total_seconds()))
