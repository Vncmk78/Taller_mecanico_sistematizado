"""Consultas y confirmaciones requeridas para coordinar presupuestos con MS2."""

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


@dataclass(frozen=True)
class CabeceraPresupuesto:
    orden_id: int
    con_aprobacion: bool


@dataclass(frozen=True)
class DecisionConfirmada:
    orden_id: int
    decision_id: int
    primera_decision: bool


class ConsultasCoordinacion(Protocol):
    def cabecera(self, presupuesto_id: int) -> CabeceraPresupuesto: ...
    def exigir_version_enviada(self, presupuesto_id: int, numero: int) -> None: ...
    def envio_inicial(self, presupuesto_id: int) -> int: ...
    def decision(self, decision_id: int, usuario_id: int) -> DecisionConfirmada: ...
    def liberar_conexion(self) -> None: ...
    def liberar_reservas(self, orden_id: int, usuario_id: int) -> None: ...
