"""Reclamo y finalización de entregas y envío por sus canales configurados."""
from typing import Protocol

from services.ms1_auth.domain.entities.entrega_notificacion import EntregaReclamada, ResultadoEntrega


class SinConfiguracion(Exception):
    pass


class FalloCanal(Exception):
    def __init__(self, codigo: str, *, desactivar_dispositivo=False):
        self.codigo = codigo
        self.desactivar_dispositivo = desactivar_dispositivo
        super().__init__(codigo)


class ColaEntregas(Protocol):
    def reclamar(self) -> EntregaReclamada | None: ...
    def finalizar(self, entrega: EntregaReclamada, resultado: ResultadoEntrega) -> None: ...


class ProveedorNotificaciones(Protocol):
    def enviar(self, entrega: EntregaReclamada) -> str | None: ...
