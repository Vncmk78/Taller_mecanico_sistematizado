"""Operaciones sobre dispositivos y entregas propias de un destinatario."""
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models import (
    DispositivoPush, EntregaNotificacion, IntentoEntrega, Notificacion,
)
from services.ms1_auth.domain.rules.notificaciones import canal_reintentable
from services.ms1_auth.services.entregas_notificaciones import encolar_canales


class RecursoDeNotificacionNoEncontrado(Exception):
    pass


class PersistenciaEntregaError(Exception):
    pass


@dataclass
class EntregaLeida:
    entrega_id: int
    canal: str
    estado: str
    intentos: int
    aceptada_en: datetime | None
    ultimo_error: str | None
    intentos_registrados: list[IntentoEntrega]


def listar_dispositivos(
    db: Session, usuario_id: int, *, limite: int, desde: int,
) -> tuple[list[DispositivoPush], int]:
    propios = select(DispositivoPush).where(
        DispositivoPush.usuario_id == usuario_id
    )
    total = db.scalar(select(func.count()).select_from(propios.subquery())) or 0
    return list(
        db.scalars(
            propios.order_by(DispositivoPush.creado_en)
            .limit(limite)
            .offset(desde)
        )
    ), total


def desactivar_dispositivo(db: Session, usuario_id: int, dispositivo_id: UUID) -> None:
    d = db.scalar(
        select(DispositivoPush)
        .where(
            DispositivoPush.dispositivo_id == dispositivo_id,
            DispositivoPush.usuario_id == usuario_id,
        )
        .with_for_update()
    )
    if d is None:
        raise RecursoDeNotificacionNoEncontrado("Dispositivo no encontrado")
    d.activo = False
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaEntregaError("No fue posible desactivar el dispositivo") from exc


def _propia(db: Session, usuario_id: int, notificacion_id: int) -> Notificacion:
    n = db.scalar(
        select(Notificacion).where(
            Notificacion.notificacion_id == notificacion_id, Notificacion.destinatario_id == usuario_id
        )
    )
    if n is None:
        raise RecursoDeNotificacionNoEncontrado("Notificación no encontrada")
    return n


def _entregas(db: Session, notificacion_id: int, *, limite: int | None = None, desde: int = 0) -> list[EntregaLeida]:
    consulta = (
        select(EntregaNotificacion)
        .where(EntregaNotificacion.notificacion_id == notificacion_id)
        .order_by(EntregaNotificacion.entrega_id)
    )
    if limite is not None:
        consulta = consulta.limit(limite).offset(desde)
    entregas = db.scalars(consulta)
    return [
        EntregaLeida(
            entrega_id=e.entrega_id,
            canal=e.canal,
            estado=e.estado,
            intentos=e.intentos,
            aceptada_en=e.aceptada_en,
            ultimo_error=e.ultimo_error,
            intentos_registrados=[
                i
                for i in db.scalars(
                    select(IntentoEntrega)
                    .where(IntentoEntrega.entrega_id == e.entrega_id)
                    .order_by(IntentoEntrega.numero)
                )
            ],
        )
        for e in entregas
    ]


def consultar_entregas(
    db: Session, usuario_id: int, notificacion_id: int, *, limite: int, desde: int,
) -> tuple[list[EntregaLeida], int]:
    _propia(db, usuario_id, notificacion_id)
    total = (
        db.scalar(
            select(func.count(EntregaNotificacion.entrega_id)).where(
                EntregaNotificacion.notificacion_id == notificacion_id
            )
        )
        or 0
    )
    return _entregas(db, notificacion_id, limite=limite, desde=desde), total


def reintentar_entregas(db: Session, usuario_id: int, notificacion_id: int) -> list[EntregaLeida]:
    n = _propia(db, usuario_id, notificacion_id)
    try:
        encolar_canales(db, n)
        for e in db.scalars(
            select(EntregaNotificacion)
            .where(EntregaNotificacion.notificacion_id == notificacion_id)
            .with_for_update()
        ):
            if canal_reintentable(e.estado):
                e.estado = "pendiente"
                e.proxima_tentativa_en = datetime.now(timezone.utc)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaEntregaError("No fue posible registrar el reintento") from exc
    return _entregas(db, notificacion_id)
