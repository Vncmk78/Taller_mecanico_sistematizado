"""Puertos para reservar stock aprobado y aplicar disponibilidad en MS2."""

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class AplicacionDisponibilidadPendienteError(Exception):
    """MS3 reservó stock, pero no confirmó el cambio de estado en MS2."""

    def __init__(self, orden_id: int, clave_operacion: str, status_code: int | None = None):
        super().__init__("La aplicación de disponibilidad en MS2 no está confirmada")
        self.orden_id = orden_id
        self.clave_operacion = clave_operacion
        self.status_code = status_code


class ReservaRepuestosNoAplicableError(Exception):
    """MS2 rechazó la transición por incompatibilidad de orden o reserva."""

    def __init__(self, status_code: int):
        super().__init__(f"MS2 rechazó la aplicación ({status_code})")
        self.status_code = status_code


@dataclass(frozen=True)
class VersionParaReserva:
    version_id: int
    numero: int
    aprobada: bool
    repuestos: tuple[tuple[int, Decimal], ...]
    orden_id: int | None = None
    bloqueada: bool = False
    vigente: bool = False


@dataclass(frozen=True)
class MovimientoDeReserva:
    repuesto_id: int
    orden_id: int | None
    tipo: str
    cantidad: int


class ReservaDisponibilidad(Protocol):
    def transaccion(self) -> AbstractContextManager: ...
    def liberar_conexion(self) -> None: ...
    def bloquear_presupuesto(self, orden_id: int) -> None: ...
    def bloquear_orden(self, orden_id: int) -> None: ...
    def exigir_orden_no_cancelada(self, orden_id: int) -> None: ...
    def version_vigente(self) -> VersionParaReserva | None: ...
    def consultar_version(self, version_id: int) -> VersionParaReserva | None: ...
    def movimientos_por_prefijo(self, prefijo: str) -> list[MovimientoDeReserva]: ...
    def repuestos_de_orden(self, orden_id: int) -> Iterable[int]: ...
    def bloquear_stock(self, repuesto_id: int) -> int: ...
    def compromisos(self, repuestos: Iterable[int]) -> dict[int, dict[int, int]]: ...
    def agregar_movimiento(
        self, *, clave_operacion: str, repuesto_id: int, orden_id: int,
        tipo: str, cantidad: int, registrado_por_id: int,
    ) -> None: ...


class AplicadorDisponibilidad(Protocol):
    def aplicar(self, orden_id: int, clave_operacion: str, token: str) -> object: ...
