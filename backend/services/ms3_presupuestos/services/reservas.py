"""Compone las operaciones de reserva con sus adaptadores SQL y HTTP."""

from collections.abc import Mapping
from dataclasses import asdict
from uuid import UUID

from services.ms3_presupuestos.adapters.inbound.http.schemas.inventario import (
    FaltanteStock, MovimientoSalida, ResultadoOperacionOrden, ResultadoReserva,
)
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import MovimientoInventario
from services.ms3_presupuestos.adapters.outbound.persistence.reservas_sql import RegistroReservasSQL
from services.ms3_presupuestos.application.ports.reservas import Faltante
from services.ms3_presupuestos.application.use_cases.inventario import reservas as casos
from services.ms3_presupuestos.adapters.outbound.persistence.inventario_sql import Bloqueo
from services.ms3_presupuestos.services.inventario import StockInsuficiente


def _salida(movimientos: list[MovimientoInventario]) -> list[MovimientoSalida]:
    return [MovimientoSalida.model_validate(m) for m in movimientos]


def _faltantes(faltantes: list[Faltante]) -> list[FaltanteStock]:
    return [FaltanteStock(**asdict(faltante)) for faltante in faltantes]


def _operacion(orden_id: int, resultado: casos.Resultado[MovimientoInventario]) -> ResultadoOperacionOrden:
    return ResultadoOperacionOrden(
        orden_id=orden_id, movimientos=_salida(resultado.movimientos), repetido=resultado.repetido,
    )


def ajustar_reserva(
    uow: UnidadDeTrabajo, orden_id: int, objetivo: Mapping[int, int], *, usuario_id: int,
    bloqueo: Bloqueo | None = None,
) -> tuple[list[FaltanteStock], list[MovimientoInventario]]:
    faltantes, movimientos = casos.ajustar(RegistroReservasSQL(uow, bloqueo), orden_id, objetivo, usuario_id)
    return _faltantes(faltantes), movimientos


def reservar_presupuesto_aprobado(
    uow: UnidadDeTrabajo, orden_id: int, *, usuario_id: int,
) -> ResultadoReserva:
    def presentar(faltantes, movimientos):
        return ResultadoReserva(
            orden_id=orden_id, reservado=not faltantes,
            faltantes=_faltantes(faltantes), movimientos=_salida(movimientos),
        )

    return casos.reservar(RegistroReservasSQL(uow), orden_id, usuario_id, presentar)


def consumir_para_orden(
    uow: UnidadDeTrabajo, orden_id: int, requeridos: Mapping[int, int], *,
    usuario_id: int, clave_operacion: str,
) -> ResultadoOperacionOrden:
    try:
        return casos.consumir(
            RegistroReservasSQL(uow), orden_id, requeridos, usuario_id, clave_operacion,
            lambda resultado: _operacion(orden_id, resultado),
        )
    except casos.ConsumoSinStock as exc:
        raise StockInsuficiente(str(exc), _faltantes(exc.faltantes)) from exc


def aplicar_cancelacion(
    uow: UnidadDeTrabajo, orden_id: int, *, evento_id: UUID, usuario_id: int,
) -> None:
    casos.cancelar(
        RegistroReservasSQL(uow), orden_id, evento_id, usuario_id,
        lambda resultado: _operacion(orden_id, resultado),
    )


def liberar_orden(
    uow: UnidadDeTrabajo, orden_id: int, *, usuario_id: int, clave_operacion: str,
) -> ResultadoOperacionOrden:
    return casos.liberar(
        RegistroReservasSQL(uow), orden_id, usuario_id, clave_operacion,
        lambda resultado: _operacion(orden_id, resultado),
    )
