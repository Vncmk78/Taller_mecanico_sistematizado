"""Datos de negocio del repuesto usados al editar el catálogo."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FichaRepuesto:
    proveedor_id: int
    nombre: str
    stock: int
    umbral_particular: int | None
