"""Operaciones de escritura sobre el borrador y su historial de versiones."""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple, Protocol


class Partida(NamedTuple):
    tipo: str
    descripcion: str
    cantidad: Decimal
    precio_unitario: Decimal
    repuesto_id: int | None


@dataclass(frozen=True)
class HistorialVersiones:
    ultima: int
    ultima_enviada: bool
    ultima_rechazada: bool
    vigente: int | None
    siguiente: int


class RegistroBorradores[Presupuesto, Version](Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def existe_para_orden(self, orden_id: int) -> bool: ...
    def crear_presupuesto(self, orden_id: int, autor: int, items: Sequence[Partida]) -> Presupuesto: ...
    def bloquear_version(self, presupuesto_id: int, numero: int) -> tuple[bool, bool]: ...
    def reemplazar_partidas(self, items: Sequence[Partida]) -> Version: ...
    def bloquear_presupuesto(self, presupuesto_id: int) -> HistorialVersiones: ...
    def vigente(self, presupuesto_id: int) -> int | None: ...
    def crear_version(
        self, *, numero: int, autor: int, es_modificacion: bool, items: Sequence[Partida] | None,
        copiar_de: int | None, copia_explicita: bool,
    ) -> Version: ...
