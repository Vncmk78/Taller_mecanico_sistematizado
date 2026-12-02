"""Consultas de presupuesto y escritura de borradores y versiones."""

from collections.abc import Sequence
from decimal import Decimal
from typing import NamedTuple, Protocol

from services.ms3_presupuestos.application.ports.unidad_de_trabajo import UnidadDeTrabajo
from services.ms3_presupuestos.domain.entities.presupuesto import PresupuestoVigente
from services.ms3_presupuestos.domain.entities.version_presupuesto import HistorialVersiones


class Partida(NamedTuple):
    tipo: str
    descripcion: str
    cantidad: Decimal
    precio_unitario: Decimal
    repuesto_id: int | None


class RegistroBorradores[Presupuesto, Version](UnidadDeTrabajo, Protocol):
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


class ConsultaPresupuestoVigente(Protocol):
    def de_orden(self, orden_id: int) -> PresupuestoVigente | None: ...
