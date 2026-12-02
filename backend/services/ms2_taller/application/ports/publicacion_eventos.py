"""Datos y errores de la publicación de eventos propios de MS2."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EventoReclamado:
    outbox_id: int
    evento_id: str
    payload: dict[str, Any]
    intentos: int


class FalloPublicacion(Exception):
    """El receptor no confirmó el evento enviado."""
