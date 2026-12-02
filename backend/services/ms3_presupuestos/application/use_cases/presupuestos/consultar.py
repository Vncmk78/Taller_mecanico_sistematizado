"""Aplica la visibilidad de versiones al consultar un presupuesto."""

from collections.abc import Sequence
from typing import Protocol

from services.ms3_presupuestos.application.ports.errores import RecursoNoEncontrado


class VersionVisible(Protocol):
    @property
    def enviada(self) -> bool: ...


def seleccionar_versiones[Version: VersionVisible](
    presupuesto_id: int, versiones: Sequence[Version], *, solo_enviadas: bool,
) -> list[Version]:
    visibles = [version for version in versiones if version.enviada or not solo_enviadas]
    if not visibles:
        raise RecursoNoEncontrado(f"Presupuesto {presupuesto_id} no existe")
    return visibles


def exigir_version_visible(
    presupuesto_id: int, numero: int, enviada: bool, *, solo_enviadas: bool,
) -> None:
    if solo_enviadas and not enviada:
        raise RecursoNoEncontrado(f"El presupuesto {presupuesto_id} no tiene versión {numero}")
