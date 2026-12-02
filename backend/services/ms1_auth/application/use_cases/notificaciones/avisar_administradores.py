"""Encola un aviso una sola vez para cada administrador activo."""

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid5


@dataclass(frozen=True)
class AvisoPersonal:
    evento_id: UUID
    tipo: str
    ocurrido_en: datetime
    titulo: str
    mensaje: str
    orden_id: int | None = None
    vehiculo_id: int | None = None
    solicitud_id: int | None = None
    presupuesto_id: int | None = None
    repuesto_id: int | None = None


class AvisosAdministrativos(Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def administradores_activos(self) -> Iterable[int]: ...
    def existe(self, clave: UUID) -> bool: ...
    def encolar(self, aviso: AvisoPersonal, destinatario_id: int, clave: UUID) -> None: ...


def recibir(registro: AvisosAdministrativos, aviso: AvisoPersonal) -> tuple[int, int]:
    creadas = existentes = 0
    with registro.transaccion():
        for usuario_id in registro.administradores_activos():
            clave = uuid5(aviso.evento_id, f"administrador:{usuario_id}")
            if registro.existe(clave):
                existentes += 1
            else:
                registro.encolar(aviso, usuario_id, clave)
                creadas += 1
    return creadas, existentes
