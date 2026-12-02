from collections.abc import Collection, Mapping
from typing import Protocol

from services.ms3_presupuestos.domain.rules.disponibilidad import Existencia


class ConsultaInventario(Protocol):
    def existencias(self, ids: Collection[int]) -> Mapping[int, Existencia]: ...
    def compromisos(self, ids: Collection[int]) -> Mapping[int, Mapping[int, int]]: ...
