"""Contratos que necesitan los casos de uso de transición de MS2."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import Enum, auto
from typing import Protocol


@dataclass(frozen=True)
class OrdenParaTransicion:
    orden_id: int
    estado_codigo: int
    mecanico_actual_id: int | None


@dataclass(frozen=True)
class TransicionAplicada:
    orden_id: int
    estado_aplicado: int
    historial_id: int
    actor_usuario_id: int | None


class TipoReferenciaTransicion(Enum):
    DECISION = auto()
    ENVIO = auto()
    DISPONIBILIDAD = auto()


@dataclass(frozen=True)
class ReferenciaTransicion:
    tipo: TipoReferenciaTransicion
    valor: int | str


class PersistenciaTransiciones(Protocol):
    def transaccion(self, mensaje_error: str) -> AbstractContextManager[None]: ...

    def bloquear_orden(self, orden_id: int) -> OrdenParaTransicion: ...

    def obtener_propietario(self, orden_id: int) -> int | None: ...

    def buscar_transicion(
        self, referencia: ReferenciaTransicion,
    ) -> TransicionAplicada | None: ...

    def registrar_cambio(
        self,
        orden: OrdenParaTransicion,
        destino: int,
        actor_id: int,
        observacion: str | None = None,
        referencia: ReferenciaTransicion | None = None,
    ) -> TransicionAplicada: ...


class DecisionVerificada(Protocol):
    decision_id: int
    orden_id: int
    cliente_usuario_id: int
    primera_decision: bool
    repuestos_disponibles: bool | None
    motivo: str | None

    @property
    def decision(self) -> str: ...


class EnvioVerificado(Protocol):
    presupuesto_id: int
    orden_id: int


class DisponibilidadVerificada(Protocol):
    orden_id: int
    clave_operacion: str


class VerificadorDecisiones(Protocol):
    def consultar(self, decision_id: int, token: str) -> DecisionVerificada: ...


class VerificadorEnviosPresupuesto(Protocol):
    def consultar(self, presupuesto_id: int, token: str) -> EnvioVerificado: ...


class VerificadorDisponibilidadRepuestos(Protocol):
    def consultar(
        self, orden_id: int, clave_operacion: str, token: str,
    ) -> DisponibilidadVerificada: ...
