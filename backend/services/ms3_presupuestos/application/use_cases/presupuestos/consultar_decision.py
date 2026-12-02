"""Recupera una decisión histórica utilizable para confirmar el estado en MS2."""

from collections.abc import Callable

from services.ms3_presupuestos.application.ports.decision_guardada import DecisionGuardada
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, RecursoNoEncontrado


def consultar_decision(buscar: Callable[[], DecisionGuardada | None]) -> DecisionGuardada:
    registro = buscar()
    if registro is None:
        raise RecursoNoEncontrado("Decisión no encontrada")
    if registro.primera_decision and registro.decision == "aprobado" and registro.repuestos_disponibles is None:
        raise ConflictoDeDatos(
            "La decisión histórica no conserva la disponibilidad al aprobar; "
            "no puede aplicarse automáticamente"
        )
    return registro
