"""Proyecta la versión aprobada para las consultas de disponibilidad de MS3."""

from decimal import Decimal

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import VersionPresupuesto
from services.ms3_presupuestos.domain.entities.presupuesto import PresupuestoVigente
from services.ms3_presupuestos.domain.entities.version_presupuesto import VersionAprobada


def partidas_de_version(version: VersionPresupuesto) -> tuple[tuple[int, Decimal], ...]:
    return tuple((item.repuesto_id, item.cantidad) for item in version.items if item.repuesto_id is not None)


class ConsultaPresupuestoVigenteSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow

    def de_orden(self, orden_id: int) -> PresupuestoVigente | None:
        presupuesto = self.uow.presupuestos.de_orden(orden_id)
        if presupuesto is None:
            return None
        vigente = presupuesto.version_vigente
        version = VersionAprobada(vigente.numero, partidas_de_version(vigente)) if vigente is not None else None
        return PresupuestoVigente(presupuesto.presupuesto_id, version)
