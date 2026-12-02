"""Escrituras del catálogo y sus referencias históricas."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CambiosProveedor:
    nombre: str | None
    contacto: str | None
    tipo_distribuidor: str | None


@dataclass(frozen=True)
class FichaProveedor:
    nombre: str
    repuestos: int


class RegistroProveedores[Proveedor](Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def nombre_existente(self, nombre: str, excepto: int | None = None) -> str | None: ...
    def crear(self, nombre: str, contacto: str, tipo_distribuidor: str) -> Proveedor: ...
    def cargar(self, proveedor_id: int) -> None: ...
    def actualizar(self, cambios: CambiosProveedor) -> Proveedor: ...
    def ficha(self) -> FichaProveedor: ...
    def tiene_trazabilidad(self, proveedor_id: int) -> bool: ...
    def eliminar(self) -> None: ...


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


@dataclass(frozen=True)
class FichaRepuesto:
    proveedor_id: int
    nombre: str
    stock: int
    umbral_particular: int | None


class RegistroRepuestos[Repuesto](Protocol):
    def transaccion(self) -> AbstractContextManager: ...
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
