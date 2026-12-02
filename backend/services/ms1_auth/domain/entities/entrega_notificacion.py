"""Datos del trabajo de notificación reclamado por el worker."""
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True)
class EntregaReclamada:
    entrega_id: int
    intento_id: int
    lease: UUID
    permitido: bool
    canal: str
    destino: str = field(repr=False)
    titulo: str
    mensaje: str
    evento: str
    orden: int | None
    notificacion_id: int


@dataclass(frozen=True)
class ResultadoEntrega:
    estado: str
    codigo: str | None = None
    proveedor: str | None = None
    desactivar_dispositivo: bool = False
