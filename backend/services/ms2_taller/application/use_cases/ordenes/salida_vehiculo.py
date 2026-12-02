"""Entrega tras reparación y devolución de una atención cancelada."""
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from services.ms2_taller.application.use_cases.ordenes.errores import (
    EntregaOrdenInconsistenteError,
    OrdenTransicionNoPermitidaError,
    SalidaVehiculoNoPermitidaError,
)
from services.ms2_taller.domain.rules.transiciones_orden import EventoOrden, resolver_transicion
from shared.domain.estados_orden import CANCELADO, ENTREGADO, LISTO


@dataclass(frozen=True)
class EstanciaDeOrden:
    orden_id: int
    estado_codigo: int
    ingreso_id: int
    salida_en: datetime | None
    devuelto_en: datetime | None
    devuelto_por_id: int | None
    entregado_en: datetime | None
    entregado_por_id: int | None


class PersistenciaSalida(Protocol):
    def transaccion(self, mensaje_error: str) -> AbstractContextManager[None]: ...

    def bloquear_estancia(self, orden_id: int) -> EstanciaDeOrden: ...

    def buscar_registro_entrega(self, orden_id: int) -> bool: ...

    def buscar_otra_orden_activa(self, estancia: EstanciaDeOrden) -> int | None: ...

    def guardar_devolucion(self, administrador_id: int) -> None: ...

    def guardar_entrega(
        self, estancia: EstanciaDeOrden, destino: int, administrador_id: int,
        observacion: str | None,
    ) -> None: ...


def registrar_devolucion(
    persistencia: PersistenciaSalida, *, orden_id: int, administrador_id: int,
) -> None:
    with persistencia.transaccion("No fue posible registrar la devolución física"):
        estancia = persistencia.bloquear_estancia(orden_id)
        if estancia.estado_codigo != CANCELADO:
            raise SalidaVehiculoNoPermitidaError(
                "La devolución física solo se puede registrar de una orden Cancelada"
            )
        if estancia.devuelto_en is not None or estancia.devuelto_por_id is not None:
            if (estancia.devuelto_en is None or estancia.devuelto_por_id is None
                    or estancia.salida_en is None):
                raise SalidaVehiculoNoPermitidaError(
                    "La devolución histórica está incompleta; requiere revisión"
                )
            return

        _validar_ingreso_para_salida(persistencia, estancia)
        persistencia.guardar_devolucion(administrador_id)


def registrar_entrega(
    persistencia: PersistenciaSalida, *, orden_id: int, administrador_id: int,
    observacion: str | None,
) -> None:
    with persistencia.transaccion("No fue posible registrar la entrega física"):
        estancia = persistencia.bloquear_estancia(orden_id)
        if estancia.estado_codigo == ENTREGADO:
            tiene_registro = persistencia.buscar_registro_entrega(orden_id)
            if not tiene_registro or estancia.entregado_en is None or estancia.entregado_por_id is None:
                raise EntregaOrdenInconsistenteError(
                    "La orden entregada no conserva el registro de entrega completo"
                )
            # Los registros de entrega antiguos pueden carecer de salida_en.
            return

        if estancia.estado_codigo != LISTO:
            raise OrdenTransicionNoPermitidaError(
                "La entrega física solo se puede registrar desde Listo"
            )
        _validar_ingreso_para_salida(persistencia, estancia)
        destino = resolver_transicion(estancia.estado_codigo, EventoOrden.ENTREGA_FISICA)
        persistencia.guardar_entrega(estancia, destino, administrador_id, observacion)


def _validar_ingreso_para_salida(
    persistencia: PersistenciaSalida, estancia: EstanciaDeOrden,
) -> None:
    if estancia.salida_en is not None:
        raise SalidaVehiculoNoPermitidaError("El ingreso ya tiene una salida física registrada")
    otra_activa = persistencia.buscar_otra_orden_activa(estancia)
    if otra_activa is not None:
        raise SalidaVehiculoNoPermitidaError(
            f"El vehículo no puede salir: la orden n° {otra_activa} sigue activa en el mismo ingreso"
        )
