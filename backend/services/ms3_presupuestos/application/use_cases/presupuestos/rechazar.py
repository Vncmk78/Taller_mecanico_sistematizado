"""Exige confirmación al rechazar el servicio antes de su primera aprobación."""

from services.ms3_presupuestos.application.ports.errores import ReglaDeDatosViolada
from services.ms3_presupuestos.domain.rules.decision_presupuesto import (
    ConfirmacionCancelacionRequerida,
    validar_confirmacion,
)


def preparar_rechazo(primera_decision: bool, confirmar_cancelacion: bool) -> None:
    try:
        validar_confirmacion("rechazado", primera_decision, confirmar_cancelacion)
    except ConfirmacionCancelacionRequerida as exc:
        raise ReglaDeDatosViolada(str(exc)) from exc
