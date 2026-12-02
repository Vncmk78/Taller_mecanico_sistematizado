"""Persistencia de un evento del taller junto con su cola de entregas."""
from collections.abc import Callable
from contextlib import contextmanager
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models import Notificacion, Usuario, UsuarioRol, Rol
from services.ms1_auth.application.ports.repositorio_notificaciones import (
    DestinatarioNotificacionInvalidoError, EventoYaRegistrado, PersistenciaNotificacionError,
)
from services.ms1_auth.domain.entities.notificacion import AvisoOrden


class RegistroAvisosSQL:
    def __init__(self, db: Session, encolar_canales: Callable[[Session, Notificacion], None]):
        self.db = db
        self.encolar_canales = encolar_canales
        self.escritura = False

    @contextmanager
    def transaccion(self):
        try:
            yield
            if self.escritura:
                self.db.commit()
        except DestinatarioNotificacionInvalidoError:
            self.db.rollback()
            raise
        except IntegrityError as exc:
            self.db.rollback()
            raise EventoYaRegistrado from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaNotificacionError from exc

    def buscar(self, evento_id: UUID) -> Notificacion | None:
        return self.db.scalar(select(Notificacion).where(Notificacion.evento_id == evento_id))

    def cliente_activo(self, usuario_id: int) -> bool:
        destinatario = self.db.scalar(
            select(Usuario.usuario_id)
            .join(UsuarioRol, UsuarioRol.usuario_id == Usuario.usuario_id)
            .join(Rol, Rol.rol_id == UsuarioRol.rol_id)
            .where(Usuario.usuario_id == usuario_id, Usuario.activo.is_(True), Rol.nombre == "cliente")
        )
        return destinatario is not None

    def encolar(self, aviso: AvisoOrden) -> Notificacion:
        notificacion = Notificacion(
            evento_id=aviso.evento_id, destinatario_id=aviso.cliente_usuario_id, tipo=aviso.tipo,
            orden_id=aviso.orden_id, vehiculo_id=aviso.vehiculo_id, titulo=aviso.titulo,
            mensaje=aviso.mensaje, ocurrido_en=aviso.ocurrido_en, solicitud_id=aviso.solicitud_id,
            presupuesto_id=aviso.presupuesto_id,
        )
        self.db.add(notificacion)
        self.encolar_canales(self.db, notificacion)
        self.escritura = True
        return notificacion

    def refrescar(self, notificacion: Notificacion) -> None:
        try:
            self.db.refresh(notificacion)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaNotificacionError from exc
