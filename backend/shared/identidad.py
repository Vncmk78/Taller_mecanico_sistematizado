"""Identidad y roles compartidos por las aplicaciones del taller."""
from dataclasses import dataclass
from enum import Enum


class NombreRol(str, Enum):
    """Roles oficiales definidos por la sistematización."""

    CLIENTE = "cliente"
    MECANICO = "mecanico"
    ADMINISTRADOR = "administrador"


@dataclass(frozen=True)
class PrincipalAutenticado:
    """Identidad confiable obtenida después de validar un JWT."""

    usuario_id: int
    roles: frozenset[NombreRol]
