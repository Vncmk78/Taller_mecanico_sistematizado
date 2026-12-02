"""Reglas de una decisión sobre la última versión enviada."""
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class VersionEnDecision:
    numero: int
    ultima: int
    enviada: bool
    con_decision: bool
    primera_decision: bool
    orden_id: int


class VersionEnConflicto(Exception):
    pass


class ConfirmacionCancelacionRequerida(Exception):
    pass


def validar_version(version: VersionEnDecision) -> None:
    if not version.enviada:
        raise VersionEnConflicto(f"La versión {version.numero} aún no se envía al cliente")
    if version.con_decision:
        raise VersionEnConflicto(f"La versión {version.numero} ya tiene una decisión registrada")
    if version.numero != version.ultima:
        raise VersionEnConflicto(
            f"La versión {version.numero} fue reemplazada por la versión {version.ultima}"
        )


def validar_confirmacion(
    decision: str, primera_decision: bool, confirmar_cancelacion: bool,
) -> None:
    if decision == "rechazado" and primera_decision and not confirmar_cancelacion:
        raise ConfirmacionCancelacionRequerida(
            "Rechazar el presupuesto antes de la primera aprobación cancela el "
            "servicio; confirme con confirmar_cancelacion=true"
        )


def efecto_decision(decision: str, primera_decision: bool, con_faltantes: bool) -> str | None:
    if decision == "aprobado":
        return "esperando_repuestos" if con_faltantes else "en_reparacion"
    return "cancelado" if primera_decision else None



@dataclass(frozen=True)
class RepuestoFaltante:
    repuesto_id: int
    nombre: str
    requerido: Decimal
    disponible: int
