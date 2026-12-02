"""Lectura de existencias y reservas dentro de la transacción de MS3."""
from collections.abc import Collection
from sqlalchemy import select

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import Repuesto
from services.ms3_presupuestos.domain.rules.disponibilidad import Existencia

Bloqueo = tuple[dict[int, Repuesto], dict[int, dict[int, int]]]


def existencia_de(repuesto: Repuesto) -> Existencia:
    return Existencia(repuesto.repuesto_id, repuesto.nombre, repuesto.proveedor.nombre, repuesto.stock)


class ConsultaInventarioSQL:
    def __init__(self, uow: UnidadDeTrabajo, bloquear: bool, bloqueo: Bloqueo | None):
        self.uow = uow
        self.bloquear = bloquear
        self.bloqueo = bloqueo

    def existencias(self, ids: Collection[int]) -> dict[int, Existencia]:
        if self.bloqueo is not None:
            filas = self.bloqueo[0].values()
        elif self.bloquear:
            filas = self.uow.repuestos.bloquear_varios(ids).values()
        else:
            filas = self.uow.sesion.scalars(select(Repuesto).where(Repuesto.repuesto_id.in_(ids)))
        return {r.repuesto_id: existencia_de(r) for r in filas if r.repuesto_id in ids}

    def compromisos(self, ids: Collection[int]) -> dict[int, dict[int, int]]:
        if self.bloqueo is not None:
            return self.bloqueo[1]
        return self.uow.movimientos.comprometido_por_ordenes(ids)
