"""Hecho reclamado de la outbox de avisos de MS3."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AvisoReclamado:
    outbox_id: int
    evento_id: str
    payload: dict
    intentos: int


class FalloPublicacionAviso(Exception):
    """El receptor no confirmó el aviso enviado."""
