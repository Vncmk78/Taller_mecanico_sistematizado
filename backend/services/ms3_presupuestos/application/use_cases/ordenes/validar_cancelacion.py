"""Impide operaciones de inventario tras la cancelación confirmada."""

from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos


def exigir_orden_activa(orden_id: int, cancelada: bool) -> None:
    if cancelada:
        raise ConflictoDeDatos(f"La orden {orden_id} está Cancelada")
