"""Contratos del alta de evidencias. La aplicación decide cuándo compensar."""
from collections.abc import Mapping
from typing import BinaryIO, Protocol
from uuid import UUID


class ArchivosEvidencia(Protocol):
    def subir(self, clave: str, archivo: BinaryIO, tipo: str, evidencia_id: UUID,
              orden_id: int, sha256: str, autor_id: int) -> None: ...
    def eliminar(self, clave: str) -> None: ...
    def compensar_transferencia(self, clave: str, evidencia_id: UUID, orden_id: int) -> None: ...


class RegistroEvidencias(Protocol):
    def confirmar(self, campos: Mapping[str, object]) -> None: ...
