"""Datos de una versión necesarios para consultar el inventario."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class VersionAprobada:
    numero: int
    partidas: tuple[tuple[int, Decimal], ...]
