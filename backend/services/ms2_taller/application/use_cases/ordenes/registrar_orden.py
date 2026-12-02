"""Alta de órdenes y reutilización de ingresos mediante puertos de MS2."""
from contextlib import AbstractContextManager
from typing import Protocol

from services.ms2_taller.application.use_cases.ordenes.errores import (
    VehiculoConOrdenActivaError,
    VehiculoNoEncontradoError,
)
from services.ms2_taller.domain.rules.transiciones_orden import EventoOrden, resolver_transicion


class PersistenciaAltaOrden(Protocol):
    def transaccion_alta(self) -> AbstractContextManager[None]: ...

    def bloquear_vehiculo(self, vehiculo_id: int) -> bool: ...

    def buscar_orden_activa(self, vehiculo_id: int) -> int | None: ...

    def buscar_ingreso_abierto(self, vehiculo_id: int) -> int | None: ...

    def abrir_ingreso(self, vehiculo_id: int, administrador_id: int) -> int: ...

    def guardar_orden_recibida(
        self, vehiculo_id: int, ingreso_id: int, estado: int, administrador_id: int,
    ) -> None: ...


def crear_orden(
    persistencia: PersistenciaAltaOrden, vehiculo_id: int, administrador_id: int,
) -> None:
    with persistencia.transaccion_alta():
        registrar_orden_sin_confirmar(persistencia, vehiculo_id, administrador_id)


def registrar_orden_sin_confirmar(
    persistencia: PersistenciaAltaOrden, vehiculo_id: int, administrador_id: int,
) -> None:
    """Permite que una nueva atención agregue el alta a su propia transacción."""
    if not persistencia.bloquear_vehiculo(vehiculo_id):
        raise VehiculoNoEncontradoError("Vehículo no encontrado")

    activa = persistencia.buscar_orden_activa(vehiculo_id)
    if activa is not None:
        raise VehiculoConOrdenActivaError(activa)

    ingreso_id = persistencia.buscar_ingreso_abierto(vehiculo_id)
    if ingreso_id is None:
        ingreso_id = persistencia.abrir_ingreso(vehiculo_id, administrador_id)

    estado = resolver_transicion(None, EventoOrden.CREACION)
    persistencia.guardar_orden_recibida(vehiculo_id, ingreso_id, estado, administrador_id)
