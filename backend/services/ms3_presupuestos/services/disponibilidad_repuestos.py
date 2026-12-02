"""Entradas compatibles para los consumidores de disponibilidad de repuestos."""

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.disponibilidad_repuestos_sql import ReservaDisponibilidadSQL
from services.ms3_presupuestos.application.use_cases.inventario import disponibilidad_repuestos as casos
from services.ms3_presupuestos.application.use_cases.inventario.disponibilidad_repuestos import (
    RepuestosInsuficientesError as RepuestosInsuficientesError,
    clave_operacion_disponibilidad as clave_operacion_disponibilidad,
)


def reservar_repuestos_aprobados(
    uow: UnidadDeTrabajo, *, orden_id: int, actor_usuario_id: int,
) -> dict[str, object]:
    return casos.reservar_repuestos_aprobados(
        ReservaDisponibilidadSQL(uow), orden_id=orden_id, actor_usuario_id=actor_usuario_id,
    )


def verificar_reserva_confirmada(
    uow: UnidadDeTrabajo, *, orden_id: int, clave_operacion: str,
) -> dict[str, object]:
    return casos.verificar_reserva_confirmada(
        ReservaDisponibilidadSQL(uow), orden_id=orden_id, clave_operacion=clave_operacion,
    )


def revertir_reserva_rechazada(
    uow: UnidadDeTrabajo, *, orden_id: int, clave_operacion: str, actor_usuario_id: int,
) -> None:
    casos.revertir_reserva_rechazada(
        ReservaDisponibilidadSQL(uow), orden_id=orden_id, clave_operacion=clave_operacion,
        actor_usuario_id=actor_usuario_id,
    )
