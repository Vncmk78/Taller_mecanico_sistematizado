"""Hecho persistido de una decisión confirmada por el cliente."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DecisionGuardada:
    decision_id: int
    orden_id: int
    cliente_usuario_id: int
    decision: str
    primera_decision: bool
    repuestos_disponibles: bool | None
    motivo: str | None
