"""Bloqueos, consultas y outbox de nuevas atenciones en MS2."""

from contextlib import contextmanager
from datetime import timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_nueva_atencion import SolicitudNuevaAtencion
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo
from services.ms2_taller.adapters.outbound.persistence.models.evento_outbox import EventoOutbox
from services.ms2_taller.application.ports.repositorio_nuevas_atenciones import (
    OrdenDeSolicitud, PersistenciaNuevaAtencionError, SolicitudExistente,
)
from services.ms2_taller.domain.rules.nuevas_atenciones import (
    NuevaAtencionConflictoError, NuevaAtencionNoEncontradaError,
)


class RegistroSolicitudSQL:
    def __init__(self, db: Session):
        self.db = db

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except (NuevaAtencionNoEncontradaError, NuevaAtencionConflictoError):
            self.db.rollback()
            raise
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaNuevaAtencionError(
                "No fue posible registrar la solicitud de nueva atención"
            ) from exc

    def bloquear_orden_propia(self, orden_id: int, usuario_id: int) -> OrdenDeSolicitud:
        db = self.db
        # La salida/alta bloquean vehículo antes que orden. Mantener ese orden
        # evita un ciclo entre el lock de la orden y la FK al vehículo al insertar.
        vehiculo_id = db.scalar(
            select(Vehiculo.vehiculo_id)
            .join(OrdenTrabajo, OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id)
            .join(Cliente, Cliente.cliente_id == Vehiculo.cliente_id)
            .where(OrdenTrabajo.orden_id == orden_id, Cliente.usuario_id == usuario_id)
            .with_for_update(of=Vehiculo)
        )
        if vehiculo_id is None:
            raise NuevaAtencionNoEncontradaError("Orden no encontrada")
        # El padre siempre existe: su lock serializa incluso el primer INSERT;
        # no hay un hueco entre «no existe solicitud» y crearla en PostgreSQL.
        orden = db.scalar(
            select(OrdenTrabajo)
            .join(Vehiculo, Vehiculo.vehiculo_id == OrdenTrabajo.vehiculo_id)
            .join(Cliente, Cliente.cliente_id == Vehiculo.cliente_id)
            .where(OrdenTrabajo.orden_id == orden_id, Cliente.usuario_id == usuario_id)
            .with_for_update(of=OrdenTrabajo)
            .execution_options(populate_existing=True)
        )
        if orden is None:
            raise NuevaAtencionNoEncontradaError("Orden no encontrada")
        return OrdenDeSolicitud(orden.orden_id, orden.vehiculo_id, orden.estado_codigo)

    def buscar_solicitud_activa(self, orden_id: int) -> SolicitudExistente[SolicitudNuevaAtencion] | None:
        db = self.db
        existente = db.scalar(select(SolicitudNuevaAtencion).where(
            SolicitudNuevaAtencion.orden_cancelada_id == orden_id,
            SolicitudNuevaAtencion.situacion != "rechazada",
        ).with_for_update().execution_options(populate_existing=True))
        if existente is None:
            return None
        return SolicitudExistente(existente, existente.situacion, existente.descripcion)

    def guardar_solicitud(
        self, orden: OrdenDeSolicitud, usuario_id: int, descripcion: str,
    ) -> SolicitudNuevaAtencion:
        db = self.db
        solicitud = SolicitudNuevaAtencion(
            orden_cancelada_id=orden.orden_id, vehiculo_id=orden.vehiculo_id,
            cliente_usuario_id=usuario_id, descripcion=descripcion,
        )
        db.add(solicitud)
        db.flush()
        db.refresh(solicitud)
        evento_id = uuid4()
        db.add(EventoOutbox(evento_id=evento_id, tipo="nueva_atencion.solicitada", payload={
            "evento_id": str(evento_id), "tipo": "nueva_atencion.solicitada",
            "ocurrido_en": (solicitud.solicitada_en if solicitud.solicitada_en.tzinfo else solicitud.solicitada_en.replace(tzinfo=timezone.utc)).isoformat(),
            "solicitud_id": solicitud.solicitud_id, "orden_cancelada_id": solicitud.orden_cancelada_id,
            "vehiculo_id": solicitud.vehiculo_id, "cliente_usuario_id": usuario_id,
        }))
        return solicitud


def _consulta_visible(cliente_usuario_id: int | None):
    consulta = select(SolicitudNuevaAtencion)
    if cliente_usuario_id is not None:
        return consulta.where(SolicitudNuevaAtencion.cliente_usuario_id == cliente_usuario_id)
    return consulta


def listar_nuevas_atenciones(
    db: Session, *, cliente_usuario_id: int | None, situacion: str | None = None,
    orden_cancelada_id: int | None = None, orden_generada_id: int | None = None,
    limit: int = 20, offset: int = 0,
) -> tuple[list[SolicitudNuevaAtencion], int]:
    consulta = _consulta_visible(cliente_usuario_id)
    for campo, valor in ((SolicitudNuevaAtencion.situacion, situacion),
                         (SolicitudNuevaAtencion.orden_cancelada_id, orden_cancelada_id),
                         (SolicitudNuevaAtencion.orden_generada_id, orden_generada_id)):
        if valor is not None:
            consulta = consulta.where(campo == valor)
    try:
        total = db.scalar(select(func.count()).select_from(consulta.subquery()))
        items = list(db.scalars(consulta.order_by(
            SolicitudNuevaAtencion.solicitada_en.desc(), SolicitudNuevaAtencion.solicitud_id.desc(),
        ).limit(limit).offset(offset)))
        return items, total
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaNuevaAtencionError("No fue posible consultar las solicitudes de nueva atención") from exc


def obtener_nueva_atencion(
    db: Session, *, solicitud_id: int, cliente_usuario_id: int | None,
) -> SolicitudNuevaAtencion:
    consulta = _consulta_visible(cliente_usuario_id).where(SolicitudNuevaAtencion.solicitud_id == solicitud_id)
    try:
        solicitud = db.scalar(consulta)
        if solicitud is None:
            raise NuevaAtencionNoEncontradaError("Solicitud de nueva atención no encontrada")
        return solicitud
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaNuevaAtencionError("No fue posible consultar la solicitud de nueva atención") from exc


def bloquear_solicitud_y_antecedente(db: Session, solicitud_id: int):
    referencias = db.execute(select(
        SolicitudNuevaAtencion.vehiculo_id, SolicitudNuevaAtencion.orden_cancelada_id,
    ).where(SolicitudNuevaAtencion.solicitud_id == solicitud_id)).one_or_none()
    if referencias is None:
        raise NuevaAtencionNoEncontradaError("Solicitud de nueva atención no encontrada")
    # Mismo protocolo que alta, solicitud y salida: vehículo → orden → solicitud.
    db.scalar(select(Vehiculo.vehiculo_id).where(
        Vehiculo.vehiculo_id == referencias.vehiculo_id,
    ).with_for_update())
    antecedente = db.scalar(select(OrdenTrabajo).where(
        OrdenTrabajo.orden_id == referencias.orden_cancelada_id,
    ).with_for_update(of=OrdenTrabajo).execution_options(populate_existing=True))
    solicitud = db.scalar(select(SolicitudNuevaAtencion).where(
        SolicitudNuevaAtencion.solicitud_id == solicitud_id,
    ).with_for_update().execution_options(populate_existing=True))
    if solicitud is None:
        raise NuevaAtencionNoEncontradaError("Solicitud de nueva atención no encontrada")
    if antecedente is None or antecedente.vehiculo_id != solicitud.vehiculo_id:
        raise NuevaAtencionConflictoError("El antecedente no corresponde al vehículo de la solicitud")
    return solicitud, antecedente


class RegistroRevisionSQL:
    def __init__(self, db: Session, solicitud_id: int):
        self.db = db
        self.solicitud_id = solicitud_id

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except (NuevaAtencionNoEncontradaError, NuevaAtencionConflictoError):
            self.db.rollback()
            raise
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaNuevaAtencionError(
                "No fue posible registrar la revisión de nueva atención"
            ) from exc

    def bloquear_solicitud(self) -> tuple[str, str | None]:
        self.solicitud, _ = bloquear_solicitud_y_antecedente(self.db, self.solicitud_id)
        return self.solicitud.situacion, self.solicitud.respuesta

    def conservar_revision(self) -> SolicitudNuevaAtencion:
        return self.solicitud

    def guardar_revision(
        self, decision: str, respuesta: str, administrador_id: int,
    ) -> SolicitudNuevaAtencion:
        db, solicitud = self.db, self.solicitud
        fecha = db.scalar(select(func.now()))
        solicitud.situacion = decision
        solicitud.respuesta = respuesta
        solicitud.revisor_id = administrador_id
        solicitud.revisada_en = fecha
        evento_id = uuid4()
        db.add(EventoOutbox(
            evento_id=evento_id, tipo="nueva_atencion.revisada",
            payload={
                "evento_id": str(evento_id), "tipo": "nueva_atencion.revisada",
                "ocurrido_en": (fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)).isoformat(),
                "solicitud_id": solicitud.solicitud_id,
                "orden_cancelada_id": solicitud.orden_cancelada_id,
                "vehiculo_id": solicitud.vehiculo_id, "cliente_usuario_id": solicitud.cliente_usuario_id,
                "decision": decision, "revisor_id": administrador_id,
            },
        ))
        db.flush()
        db.refresh(solicitud)
        return solicitud
