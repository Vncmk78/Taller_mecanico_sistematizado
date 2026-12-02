"""Acceso a objetos y filas de evidencias durante una conciliación."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class ObjetoEnBucket:
    clave: str
    actualizado: datetime


@dataclass(frozen=True)
class FilaConfirmada:
    evidencia_id: UUID
    clave: str
    creada_en: datetime | None


class ObjetosConciliables(Protocol):
    def listar(self) -> Iterable[ObjetoEnBucket]: ...
    def eliminar(self, clave: str) -> None: ...


class MetadatosConciliables(Protocol):
    def claves_con_fila(self, claves: list[str]) -> set[str]: ...
    def filas_confirmadas(self) -> Iterable[FilaConfirmada]: ...
