"""Transacción y operaciones requeridas para decidir un presupuesto."""
from contextlib import AbstractContextManager
from typing import Protocol, TypeVar

from services.ms3_presupuestos.domain.rules.decision_presupuesto import VersionEnDecision

Faltante = TypeVar("Faltante", )


class RegistroDecision(Protocol[Faltante]):
    def transaccion(self) -> AbstractContextManager: ...
    def cargar_version(self) -> VersionEnDecision: ...
    def bloquear_inventario_vigente(self, orden_id: int) -> None: ...
    def reservar_si_hay_stock(self, cliente_usuario_id: int) -> tuple[list[Faltante], dict[int, int]]: ...
    def guardar_decision(
        self, cliente_usuario_id: int, decision: str, motivo: str | None,
        repuestos_disponibles: bool | None,
    ) -> int: ...
