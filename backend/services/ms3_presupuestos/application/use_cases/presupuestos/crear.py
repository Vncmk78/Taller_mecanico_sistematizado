"""Crea el presupuesto inicial y su primer borrador."""

from collections.abc import Sequence

from services.ms3_presupuestos.application.ports.repositorio_presupuestos import Partida, RegistroBorradores
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos


def crear[Presupuesto](
    registro: RegistroBorradores[Presupuesto, object],
    orden_id: int, autor: int, items: Sequence[Partida],
) -> Presupuesto:
    with registro.transaccion():
        if registro.existe_para_orden(orden_id):
            raise ConflictoDeDatos(
                f"La orden {orden_id} ya tiene presupuesto; las correcciones se "
                "registran como una nueva versión"
            )
        return registro.crear_presupuesto(orden_id, autor, items)
