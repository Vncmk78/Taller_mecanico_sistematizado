"""Presupuesto y versión aprobada visibles para la consulta de una orden."""

from dataclasses import dataclass

from services.ms3_presupuestos.domain.entities.version_presupuesto import VersionAprobada


@dataclass(frozen=True)
class PresupuestoVigente:
    presupuesto_id: int
    version: VersionAprobada | None
