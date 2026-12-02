"""Consultas de presupuestos requeridas por los casos de uso."""

from typing import Protocol

from services.ms3_presupuestos.domain.entities.presupuesto import PresupuestoVigente


class ConsultaPresupuestoVigente(Protocol):
    def de_orden(self, orden_id: int) -> PresupuestoVigente | None: ...
