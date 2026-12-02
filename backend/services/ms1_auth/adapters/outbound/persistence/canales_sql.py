"""Dispositivos y entregas pendientes guardados junto con el aviso."""

from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models import DispositivoPush, EntregaNotificacion, Notificacion


class PersistenciaEntregaError(Exception):
    """Falló el guardado de un dispositivo o una entrega."""


class EncoladoCanalesSQL:
    def __init__(self, db: Session, aviso: Notificacion):
        self.db = db
        self.aviso = aviso

    def claves_existentes(self) -> set[str]:
        self.db.flush()
        return set(self.db.scalars(
            select(EntregaNotificacion.clave).where(
                EntregaNotificacion.notificacion_id == self.aviso.notificacion_id,
            )
        ))

    def dispositivos_activos(self) -> Iterable[UUID]:
        return self.db.scalars(
            select(DispositivoPush.dispositivo_id).where(
                DispositivoPush.usuario_id == self.aviso.destinatario_id,
                DispositivoPush.activo.is_(True),
            )
        )

    def agregar(self, canal: str, clave: str, dispositivo: UUID | None, estado: str) -> None:
        self.db.add(EntregaNotificacion(
            notificacion_id=self.aviso.notificacion_id, canal=canal, dispositivo_id=dispositivo,
            clave=clave, estado=estado,
        ))


class RegistroDispositivoSQL:
    def __init__(self, db: Session):
        self.db = db

    def bloquear_por_huella(self, huella: str) -> DispositivoPush | None:
        return self.db.scalar(
            select(DispositivoPush).where(DispositivoPush.token_hash == huella).with_for_update()
        )

    def insertar(self, usuario_id: int, token: str, huella: str, plataforma: str) -> DispositivoPush:
        dispositivo = DispositivoPush(
            usuario_id=usuario_id, token=token, token_hash=huella, plataforma=plataforma,
        )
        self.db.add(dispositivo)
        return dispositivo

    def reasignar(
        self, dispositivo: DispositivoPush, usuario_id: int, token: str, plataforma: str, ahora: datetime,
    ) -> None:
        dispositivo.usuario_id = usuario_id
        dispositivo.token = token
        dispositivo.plataforma = plataforma
        dispositivo.activo = True
        dispositivo.actualizado_en = ahora

    def confirmar(self, dispositivo: DispositivoPush) -> None:
        self.db.commit()
        self.db.refresh(dispositivo)

    def desactivar_propio(self, usuario_id: int, dispositivo_id: UUID) -> bool:
        dispositivo = self.db.scalar(
            select(DispositivoPush).where(
                DispositivoPush.dispositivo_id == dispositivo_id, DispositivoPush.usuario_id == usuario_id,
            ).with_for_update()
        )
        if dispositivo is None:
            return False
        dispositivo.activo = False
        try:
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaEntregaError("No fue posible desactivar el dispositivo") from exc
        return True
