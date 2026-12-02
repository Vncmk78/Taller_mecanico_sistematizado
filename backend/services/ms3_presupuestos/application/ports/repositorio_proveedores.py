"""Operaciones del catálogo de proveedores y sus referencias históricas."""

from dataclasses import dataclass
from typing import Protocol

from services.ms3_presupuestos.application.ports.unidad_de_trabajo import UnidadDeTrabajo
from services.ms3_presupuestos.domain.entities.proveedor import FichaProveedor


@dataclass(frozen=True)
class CambiosProveedor:
    nombre: str | None
    contacto: str | None
    tipo_distribuidor: str | None


class RegistroProveedores[Proveedor](UnidadDeTrabajo, Protocol):
    def nombre_existente(self, nombre: str, excepto: int | None = None) -> str | None: ...
    def crear(self, nombre: str, contacto: str, tipo_distribuidor: str) -> Proveedor: ...
    def cargar(self, proveedor_id: int) -> None: ...
    def actualizar(self, cambios: CambiosProveedor) -> Proveedor: ...
    def ficha(self) -> FichaProveedor: ...
    def tiene_trazabilidad(self, proveedor_id: int) -> bool: ...
    def eliminar(self) -> None: ...
