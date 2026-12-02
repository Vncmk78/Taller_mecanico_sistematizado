"""Operaciones sobre dispositivos y entregas propias de un destinatario."""
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models import (
    DispositivoPush, EntregaNotificacion, IntentoEntrega, Notificacion,
)
from services.ms1_auth.application.ports.canales_notificacion import (
    EstadoParaReintentar, RecursoDeNotificacionNoEncontrado as RecursoDeNotificacionNoEncontrado,
)
from services.ms1_auth.adapters.outbound.persistence.canales_sql import PersistenciaEntregaError as PersistenciaEntregaError
from services.ms1_auth.application.use_cases.notificaciones.reintentar_entregas import reintentar
from services.ms1_auth.services.entregas_notificaciones import encolar_canales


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


class RegistroReintentosSQL:
    def __init__(self, db: Session):
        self.db = db
        self._entregas: dict[int, EntregaNotificacion] = {}

    def obtener_aviso_propio(self, usuario_id: int, notificacion_id: int) -> Notificacion:
        return _propia(self.db, usuario_id, notificacion_id)

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaEntregaError("No fue posible registrar el reintento") from exc

    def preparar_canales(self, aviso: Notificacion) -> None:
        encolar_canales(self.db, aviso)

    def bloquear_entregas(self, notificacion_id: int) -> Iterator[EstadoParaReintentar]:
        for entrega in self.db.scalars(
            select(EntregaNotificacion)
            .where(EntregaNotificacion.notificacion_id == notificacion_id)
            .with_for_update()
        ):
            self._entregas[entrega.entrega_id] = entrega
            yield EstadoParaReintentar(entrega.entrega_id, entrega.estado)

    def reprogramar(self, entrega_id: int) -> None:
        entrega = self._entregas[entrega_id]
        entrega.estado = "pendiente"
        entrega.proxima_tentativa_en = datetime.now(timezone.utc)

    def leer_entregas(self, notificacion_id: int) -> list[EntregaLeida]:
        return _entregas(self.db, notificacion_id)


def reintentar_entregas(db: Session, usuario_id: int, notificacion_id: int) -> list[EntregaLeida]:
    return reintentar(RegistroReintentosSQL(db), usuario_id, notificacion_id)
