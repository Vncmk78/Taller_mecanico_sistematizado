"""Operaciones del catálogo de repuestos y sus referencias históricas."""

from dataclasses import dataclass
from typing import Protocol

from services.ms3_presupuestos.application.ports.unidad_de_trabajo import UnidadDeTrabajo
from services.ms3_presupuestos.domain.entities.repuesto import FichaRepuesto


@dataclass(frozen=True)
class AltaRepuesto:
    proveedor_id: int
    nombre: str
    stock_inicial: int
    umbral_particular: int | None


@dataclass(frozen=True)
class CambiosRepuesto:
    proveedor_id: int | None
    nombre: str | None
    umbral_particular: int | None
    cambia_umbral: bool
    observacion: str | None


class RegistroRepuestos[Repuesto](UnidadDeTrabajo, Protocol):
    def verificar_proveedor(self, proveedor_id: int) -> None: ...
    def nombre_existente(
        self, proveedor_id: int, nombre: str, excepto: int | None = None,
    ) -> tuple[str, int] | None: ...
    def crear(self, datos: AltaRepuesto, administrador_id: int) -> Repuesto: ...
    def bloquear(self, repuesto_id: int) -> FichaRepuesto: ...
    def umbral_general(self) -> int | None: ...
    def cambiar_identidad(
        self, proveedor_id: int, nombre: str, administrador_id: int, observacion: str | None,
    ) -> None: ...
    def cambiar_umbral(
        self, umbral: int | None, administrador_id: int, observacion: str | None,
    ) -> None: ...
    def confirmar_cambios(self) -> Repuesto: ...
    def alertar(self, umbral: int) -> None: ...
    def tiene_historial(self, repuesto_id: int) -> bool: ...
    def eliminar(self) -> None: ...
