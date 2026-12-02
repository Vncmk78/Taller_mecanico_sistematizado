"""Escritura de historial y outbox, y bloqueo de filas para las transiciones."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from services.ms2_taller.domain.rules.observaciones_orden import (
    OrdenObservacionInvalidaError,
    normalizar_observacion,
)
from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.evento_outbox import EventoOutbox
from services.ms2_taller.adapters.outbound.persistence.models.historial_estado import HistorialEstado
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo
from shared.domain.estados_orden import CANCELADO


def registrar_historial_estado(
    db: Session,
    *,
    orden_id: int,
    estado_anterior: int | None,
    estado_nuevo: int,
    actor_usuario_id: int | None,
    origen: str,
    observacion: str | None = None,
    decision_presupuesto_id: int | None = None,
    envio_presupuesto_id: int | None = None,
    disponibilidad_repuestos_clave_operacion: str | None = None,
) -> HistorialEstado:
    """Agrega el cambio de estado a la sesión sin confirmar la transacción.

    La base genera la fecha/hora y aplica las restricciones del modelo. La
    operación que invoca esta función controla flush, commit y rollback para
    persistir el historial junto con el resto de sus cambios de forma atómica.
    """

    observacion = normalizar_observacion(estado_nuevo, observacion)
    if estado_anterior != estado_nuevo and estado_nuevo == CANCELADO:
        if actor_usuario_id is None:
            raise OrdenObservacionInvalidaError("La cancelación requiere un actor")
        evento_id = uuid4()
        db.add(EventoOutbox(
            evento_id=evento_id,
            tipo="orden.cancelada",
            payload={
                "evento_id": str(evento_id),
                "tipo": "orden.cancelada",
                "orden_id": orden_id,
                "actor_usuario_id": actor_usuario_id,
            },
        ))

    historial = HistorialEstado(
        orden_id=orden_id,
        estado_anterior=estado_anterior,
        estado_nuevo=estado_nuevo,
        actor_usuario_id=actor_usuario_id,
        origen=origen,
        observacion=observacion,
        decision_presupuesto_id=decision_presupuesto_id,
        envio_presupuesto_id=envio_presupuesto_id,
        disponibilidad_repuestos_clave_operacion=disponibilidad_repuestos_clave_operacion,
    )
    db.add(historial)
    if estado_anterior != estado_nuevo:
        fila = db.execute(
            select(OrdenTrabajo.vehiculo_id, Cliente.usuario_id)
            .join(Vehiculo, Vehiculo.vehiculo_id == OrdenTrabajo.vehiculo_id)
            .join(Cliente, Cliente.cliente_id == Vehiculo.cliente_id)
            .where(OrdenTrabajo.orden_id == orden_id)
        ).one()
        evento_id = uuid4()
        ocurrido_en = datetime.now(timezone.utc)
        db.add(
            EventoOutbox(
                evento_id=evento_id,
                tipo="orden.estado_cambiado",
                payload={
                    "evento_id": str(evento_id),
                    "tipo": "orden.estado_cambiado",
                    "ocurrido_en": ocurrido_en.isoformat(),
                    "orden_id": orden_id,
                    "vehiculo_id": fila.vehiculo_id,
                    "cliente_usuario_id": fila.usuario_id,
                    "estado_anterior": estado_anterior,
                    "estado_nuevo": estado_nuevo,
                },
            )
        )
    return historial


def consulta_orden_para_actualizacion(
    orden_id: int,
) -> Select[tuple[OrdenTrabajo]]:
    """Selecciona y bloquea la orden cuyo responsable se modificará."""

    return (
        select(OrdenTrabajo)
        .where(OrdenTrabajo.orden_id == orden_id)
        # OrdenTrabajo carga EstadoOrden con un LEFT JOIN. Limitar el lock a la
        # tabla de órdenes evita que PostgreSQL intente bloquear el lado nullable
        # del join y expresa exactamente la fila que protege esta operación.
        .with_for_update(of=OrdenTrabajo)
    )
