"""Persistencia del parámetro general y sus avisos de stock."""

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class UmbralVigente:
    umbral_general: int | None
    vigente_desde: datetime | None
    actualizado_por_id: int | None


@dataclass(frozen=True)
class StockParaUmbral:
    repuesto_id: int
    stock: int
    umbral_particular: int | None


class RegistroUmbral(Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def bloquear_umbral(self) -> int | None: ...
    def guardar_cambio(self, valor: int, anterior: int | None, actor_id: int, observacion: str | None) -> None: ...
    def bloquear_repuestos(self, *, incluir_particulares: bool) -> Iterable[StockParaUmbral]: ...
    def alertar(self, repuesto_id: int, efectivo: int) -> None: ...
    def vigente(self) -> UmbralVigente: ...
