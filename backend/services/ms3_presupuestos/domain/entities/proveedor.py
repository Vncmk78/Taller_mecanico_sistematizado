"""Datos de negocio del proveedor usados al editar el catálogo."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FichaProveedor:
    nombre: str
    repuestos: int
