"""Datos de un aviso consumido desde el outbox del taller."""
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class AvisoOrden:
    evento_id: UUID
    cliente_usuario_id: int
    tipo: str
    orden_id: int
    vehiculo_id: int
    ocurrido_en: datetime
    titulo: str
    mensaje: str
    solicitud_id: int | None = None
    presupuesto_id: int | None = None
