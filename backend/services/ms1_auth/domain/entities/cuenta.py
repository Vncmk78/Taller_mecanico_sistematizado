"""Datos que intervienen en la validación del acceso."""
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CredencialesCuenta:
    activa: bool
    contrasena_hash: str
    bloqueada_hasta: datetime | None
