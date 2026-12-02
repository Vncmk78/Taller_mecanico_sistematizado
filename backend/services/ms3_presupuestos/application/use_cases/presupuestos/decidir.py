"""Registra aprobación o rechazo junto con sus efectos locales."""
from dataclasses import dataclass
from typing import Generic, TypeVar

from services.ms3_presupuestos.application.ports.decision_presupuesto import RegistroDecision
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos, ReglaDeDatosViolada
from services.ms3_presupuestos.domain.rules.decision_presupuesto import (
    ConfirmacionCancelacionRequerida, VersionEnConflicto, efecto_decision,
    validar_confirmacion, validar_version,
)

Faltante = TypeVar("Faltante")


@dataclass(frozen=True)
class DecisionRegistrada(Generic[Faltante]):
    decision_id: int
    efecto: str | None
    faltantes: list[Faltante]
    reservados: dict[int, int]


def decidir(
    registro: RegistroDecision[Faltante], *, cliente_usuario_id: int,
    decision: str, motivo: str | None, confirmar_cancelacion: bool,
) -> DecisionRegistrada[Faltante]:
    with registro.transaccion():
        version = registro.cargar_version()
        try:
            validar_version(version)
        except VersionEnConflicto as exc:
            raise ConflictoDeDatos(str(exc)) from exc
        registro.bloquear_inventario_vigente(version.orden_id)
        try:
            validar_confirmacion(decision, version.primera_decision, confirmar_cancelacion)
        except ConfirmacionCancelacionRequerida as exc:
            raise ReglaDeDatosViolada(str(exc)) from exc

        aprobada = decision == "aprobado"
        faltantes: list[Faltante] = []
        reservados: dict[int, int] = {}
        if aprobada:
            pendientes = registro.calcular_pendientes()
            faltantes = registro.bloquear_y_consultar_faltantes(pendientes)
            if not faltantes:
                registro.ajustar_reserva(pendientes, cliente_usuario_id)
                reservados = {repuesto_id: cantidad for repuesto_id, cantidad in pendientes.items() if cantidad}
        decision_id = registro.guardar_decision(
            cliente_usuario_id, decision, motivo or None, not faltantes if aprobada else None,
        )
        efecto = efecto_decision(decision, version.primera_decision, bool(faltantes))
    return DecisionRegistrada(decision_id, efecto, faltantes, reservados)
