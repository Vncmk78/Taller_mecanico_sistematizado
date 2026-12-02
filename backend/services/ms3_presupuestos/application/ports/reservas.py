"""Registro de reservas y consumos bajo los bloqueos de inventario."""

from collections.abc import Collection, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class StockRepuesto:
    nombre: str
    stock: int


@dataclass(frozen=True)
class Faltante:
    repuesto_id: int
    nombre: str
    solicitado: int
    disponible: int
    faltan: int


@dataclass(frozen=True)
class MovimientoGuardado[Movimiento]:
    registro: Movimiento
    repuesto_id: int
    orden_id: int | None
    tipo: str
    cantidad: int
    clave: str


class RegistroReservas[Movimiento](Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def bloquear_orden(self, orden_id: int) -> None: ...
    def exigir_orden_activa(self, orden_id: int) -> None: ...
    def marcar_cancelada(self, orden_id: int) -> bool: ...
    def pendientes(self, orden_id: int) -> Mapping[int, int]: ...
    def bloquear_repuestos(self, ids: Collection[int]) -> Mapping[int, StockRepuesto]: ...
    def compromisos(self, ids: Collection[int]) -> Mapping[int, Mapping[int, int]]: ...
    def por_clave(self, clave: str) -> MovimientoGuardado[Movimiento] | None: ...
    def movimientos_orden(self, orden_id: int) -> Sequence[MovimientoGuardado[Movimiento]]: ...
    def mover(
        self, repuesto_id: int, tipo: str, cantidad: int, orden_id: int, usuario_id: int, clave: str,
    ) -> Movimiento: ...
