"""Consultas y confirmaciones requeridas para coordinar presupuestos con MS2."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CabeceraPresupuesto:
    orden_id: int
    con_aprobacion: bool


@dataclass(frozen=True)
class DecisionConfirmada:
    orden_id: int
    decision_id: int
    primera_decision: bool


class ConsultasCoordinacion(Protocol):
    def cabecera(self, presupuesto_id: int) -> CabeceraPresupuesto: ...
    def exigir_version_enviada(self, presupuesto_id: int, numero: int) -> None: ...
    def envio_inicial(self, presupuesto_id: int) -> int: ...
    def decision(self, decision_id: int, usuario_id: int) -> DecisionConfirmada: ...
    def liberar_conexion(self) -> None: ...
    def liberar_reservas(self, orden_id: int, usuario_id: int) -> None: ...
