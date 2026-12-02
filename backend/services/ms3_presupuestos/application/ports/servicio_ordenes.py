"""Verifica con MS2 el alcance de una orden y su estado registrado."""

from dataclasses import dataclass
from typing import Protocol

from shared.domain.identidad import PrincipalAutenticado


class OrdenNoVisible(Exception):
    """La orden no existe o no pertenece a quien realiza la consulta."""


@dataclass(frozen=True)
class OrdenVisible:
    orden_id: int
    estado_codigo: int | None = None


class VerificadorOrdenes(Protocol):
    def verificar_creacion_presupuesto(
        self, orden_id: int, token: str, principal: PrincipalAutenticado,
    ) -> OrdenVisible | None: ...

    def verificar_acceso(self, orden_id: int, token: str) -> OrdenVisible | None: ...

    def verificar_propiedad(self, orden_id: int, token: str) -> OrdenVisible | None: ...
