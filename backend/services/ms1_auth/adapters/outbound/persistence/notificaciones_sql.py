"""Persistencia de un evento del taller junto con su cola de entregas."""
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models import Notificacion, Usuario, UsuarioRol, Rol
from services.ms1_auth.application.ports.repositorio_notificaciones import (
    DestinatarioNotificacionInvalidoError, EventoYaRegistrado, PersistenciaNotificacionError,
)
from services.ms1_auth.application.use_cases.notificaciones.avisar_administradores import AvisoPersonal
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


def listar_notificaciones(
    db: Session, *, destinatario_id: int, limite: int, offset: int, solo_no_leidas: bool = False
) -> list[Notificacion]:
    try:
        return list(
            db.scalars(
                select(Notificacion)
                .where(Notificacion.destinatario_id == destinatario_id,
                       *([Notificacion.leida.is_(False)] if solo_no_leidas else []))
                .order_by(Notificacion.creado_en.desc(), Notificacion.notificacion_id.desc())
                .limit(limite)
                .offset(offset)
            )
        )
    except SQLAlchemyError as exc:
        raise PersistenciaNotificacionError from exc


def marcar_leida(db: Session, *, destinatario_id: int, notificacion_id: int | None = None) -> bool:
    """Actualización propia e idempotente: conserva la fecha del primer marcado."""
    try:
        condiciones = [Notificacion.destinatario_id == destinatario_id]
        if notificacion_id is not None:
            condiciones.append(Notificacion.notificacion_id == notificacion_id)
            if db.scalar(select(Notificacion.notificacion_id).where(*condiciones)) is None:
                return False
        db.execute(update(Notificacion).where(*condiciones, Notificacion.leida.is_(False))
                   .values(leida=True, leida_en=func.now()))
        db.commit()
        return True
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaNotificacionError from exc


def contar_notificaciones(db: Session, *, destinatario_id: int) -> tuple[int, int]:
    try:
        total, no_leidas = db.execute(select(
            func.count(Notificacion.notificacion_id),
            func.count(Notificacion.notificacion_id).filter(Notificacion.leida.is_(False)),
        ).where(Notificacion.destinatario_id == destinatario_id)).one()
        return total, no_leidas
    except SQLAlchemyError as exc:
        raise PersistenciaNotificacionError from exc


class BandejaSQL:
    def __init__(self, db: Session):
        self.db = db

    def contar(self, destinatario_id: int) -> tuple[int, int]:
        return contar_notificaciones(self.db, destinatario_id=destinatario_id)

    def listar(
        self, destinatario_id: int, limite: int, offset: int, solo_no_leidas: bool,
    ) -> list[Notificacion]:
        return listar_notificaciones(
            self.db, destinatario_id=destinatario_id, limite=limite, offset=offset, solo_no_leidas=solo_no_leidas,
        )

    def marcar_leidas(self, destinatario_id: int, notificacion_id: int | None) -> bool:
        return marcar_leida(self.db, destinatario_id=destinatario_id, notificacion_id=notificacion_id)


class AvisosAdministrativosSQL:
    def __init__(self, db: Session, encolar_canales: Callable[[Session, Notificacion], None]):
        self.db = db
        self.encolar_canales = encolar_canales

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaNotificacionError from exc

    def administradores_activos(self) -> list[int]:
        return list(self.db.scalars(
            select(Usuario.usuario_id)
            .join(UsuarioRol, UsuarioRol.usuario_id == Usuario.usuario_id)
            .join(Rol, Rol.rol_id == UsuarioRol.rol_id)
            .where(Usuario.activo.is_(True), Rol.nombre == "administrador")
            .order_by(Usuario.usuario_id)
        ))

    def existe(self, clave: UUID) -> bool:
        return self.db.scalar(
            select(Notificacion.notificacion_id).where(Notificacion.evento_id == clave)
        ) is not None

    def encolar(self, aviso: AvisoPersonal, destinatario_id: int, clave: UUID) -> None:
        notificacion = Notificacion(
            evento_id=clave, destinatario_id=destinatario_id, tipo=aviso.tipo,
            orden_id=aviso.orden_id, vehiculo_id=aviso.vehiculo_id, solicitud_id=aviso.solicitud_id,
            presupuesto_id=aviso.presupuesto_id, repuesto_id=aviso.repuesto_id,
            titulo=aviso.titulo, mensaje=aviso.mensaje, ocurrido_en=aviso.ocurrido_en,
        )
        self.db.add(notificacion)
        self.encolar_canales(self.db, notificacion)


def encolar_bienvenida(
    db: Session, encolar_canales: Callable, *, usuario_id: int, evento_id: UUID,
    ocurrido_en: datetime, titulo: str, mensaje: str,
) -> None:
    aviso = Notificacion(
        evento_id=evento_id, destinatario_id=usuario_id, tipo="cliente.registrado",
        titulo=titulo, mensaje=mensaje, ocurrido_en=ocurrido_en,
    )
    db.add(aviso)
    encolar_canales(db, aviso, solo_correo=True)
