"""Lecturas de inventario que requieren los casos de uso de MS3."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from services.ms3_presupuestos.domain.rules.disponibilidad import Existencia


@dataclass(frozen=True)
class ExistenciaConUmbral:
    existencia: Existencia
    umbral_particular: int | None


class ConsultaInventario(Protocol):
    def existencias(self, ids: Collection[int]) -> Mapping[int, Existencia]: ...
    def compromisos(self, ids: Collection[int]) -> Mapping[int, Mapping[int, int]]: ...


class ConsultaConsumos(Protocol):
    def consumido_por_orden(self, orden_id: int) -> Mapping[int, int]: ...


class ConsultaStock(Protocol):
    def leer_repuesto(self, repuesto_id: int) -> ExistenciaConUmbral: ...
    def umbral_general(self) -> int | None: ...
    def compromisos_del_repuesto(self, repuesto_id: int) -> Mapping[int, int]: ...


class ConsultaAlertas(Protocol):
    def umbral_general(self) -> int | None: ...
    def bajo_umbral(self, general: int | None, limite: int) -> Sequence[ExistenciaConUmbral]: ...
