"""Solicitud, revisión y creación vinculada; transacciones locales de MS2."""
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
from services.ms2_taller.services.ordenes import (
    registrar_orden_sin_confirmar, VehiculoConOrdenActivaError, VehiculoNoEncontradoError,
)
from services.ms2_taller.services.cupo_ingresos import (
    CupoDiarioNoConfiguradoError, CupoDiarioExcedidoError,
    PersistenciaCupoIngresosError, registrar_rechazo_cupo,
)
from services.ms2_taller.domain.rules.nuevas_atenciones import (
    NuevaAtencionConflictoError, NuevaAtencionInvalidaError, NuevaAtencionNoAutorizadaError,
    NuevaAtencionNoEncontradaError, exigir_administrador, exigir_orden_cancelada,
    normalizar_solicitud, validar_generacion,
)
from services.ms2_taller.application.use_cases.nuevas_atenciones.aprobar import revisar
from shared.domain.identidad import NombreRol, PrincipalAutenticado


class PersistenciaNuevaAtencionError(Exception):
    """La operación no pudo completarse contra la base propia de MS2."""


def solicitar_nueva_atencion(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, descripcion: str,
) -> tuple[SolicitudNuevaAtencion, bool]:
    descripcion = normalizar_solicitud(principal, descripcion)
    try:
        # La salida/alta bloquean vehículo antes que orden. Mantener ese orden
        # evita un ciclo entre el lock de la orden y la FK al vehículo al insertar.
        vehiculo_id = db.scalar(
            select(Vehiculo.vehiculo_id)
            .join(OrdenTrabajo, OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id)
            .join(Cliente, Cliente.cliente_id == Vehiculo.cliente_id)
            .where(OrdenTrabajo.orden_id == orden_id, Cliente.usuario_id == principal.usuario_id)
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
            .where(OrdenTrabajo.orden_id == orden_id, Cliente.usuario_id == principal.usuario_id)
            .with_for_update(of=OrdenTrabajo)
            .execution_options(populate_existing=True)
        )
        if orden is None:
            raise NuevaAtencionNoEncontradaError("Orden no encontrada")
        exigir_orden_cancelada(orden.estado_codigo)
        existente = db.scalar(select(SolicitudNuevaAtencion).where(
            SolicitudNuevaAtencion.orden_cancelada_id == orden_id,
            SolicitudNuevaAtencion.situacion != "rechazada",
        ).with_for_update().execution_options(populate_existing=True))
        if existente is not None:
            if existente.situacion == "pendiente" and existente.descripcion == descripcion:
                db.commit()
                return existente, False
            raise NuevaAtencionConflictoError("La orden ya tiene una solicitud de nueva atención pendiente o aceptada")
        solicitud = SolicitudNuevaAtencion(
            orden_cancelada_id=orden.orden_id, vehiculo_id=orden.vehiculo_id,
            cliente_usuario_id=principal.usuario_id, descripcion=descripcion,
        )
        db.add(solicitud)
        db.flush()
        db.refresh(solicitud)
        evento_id = uuid4()
        db.add(EventoOutbox(evento_id=evento_id, tipo="nueva_atencion.solicitada", payload={
            "evento_id": str(evento_id), "tipo": "nueva_atencion.solicitada",
            "ocurrido_en": (solicitud.solicitada_en if solicitud.solicitada_en.tzinfo else solicitud.solicitada_en.replace(tzinfo=timezone.utc)).isoformat(),
            "solicitud_id": solicitud.solicitud_id, "orden_cancelada_id": solicitud.orden_cancelada_id,
            "vehiculo_id": solicitud.vehiculo_id, "cliente_usuario_id": principal.usuario_id,
        }))
        db.commit()
        return solicitud, True
    except (NuevaAtencionNoEncontradaError, NuevaAtencionConflictoError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaNuevaAtencionError("No fue posible registrar la solicitud de nueva atención") from exc


def _consulta_visible(principal: PrincipalAutenticado):
    consulta = select(SolicitudNuevaAtencion)
    if NombreRol.ADMINISTRADOR in principal.roles:
        return consulta
    if NombreRol.CLIENTE in principal.roles:
        return consulta.where(SolicitudNuevaAtencion.cliente_usuario_id == principal.usuario_id)
    raise NuevaAtencionNoAutorizadaError("Se requiere rol Cliente o Administrador")


def listar_nuevas_atenciones(
    db: Session, *, principal: PrincipalAutenticado, situacion: str | None = None,
    orden_cancelada_id: int | None = None, orden_generada_id: int | None = None,
    limit: int = 20, offset: int = 0,
) -> tuple[list[SolicitudNuevaAtencion], int]:
    consulta = _consulta_visible(principal)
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
    db: Session, *, solicitud_id: int, principal: PrincipalAutenticado,
) -> SolicitudNuevaAtencion:
    consulta = _consulta_visible(principal).where(SolicitudNuevaAtencion.solicitud_id == solicitud_id)
    try:
        solicitud = db.scalar(consulta)
        if solicitud is None:
            raise NuevaAtencionNoEncontradaError("Solicitud de nueva atención no encontrada")
        return solicitud
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaNuevaAtencionError("No fue posible consultar la solicitud de nueva atención") from exc


def _bloquear_solicitud_y_antecedente(db: Session, solicitud_id: int):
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


def revisar_nueva_atencion(
    db: Session, *, solicitud_id: int, principal: PrincipalAutenticado,
    decision: str, respuesta: str,
) -> SolicitudNuevaAtencion:
    return revisar(RegistroRevisionSQL(db, solicitud_id), principal, decision, respuesta)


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
        self.solicitud, _ = _bloquear_solicitud_y_antecedente(self.db, self.solicitud_id)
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


def generar_orden_nueva_atencion(
    db: Session, *, solicitud_id: int, principal: PrincipalAutenticado,
) -> tuple[SolicitudNuevaAtencion, OrdenTrabajo, bool]:
    exigir_administrador(principal)
    try:
        solicitud, antecedente = _bloquear_solicitud_y_antecedente(db, solicitud_id)
        if solicitud.orden_generada_id is not None:
            orden = db.get(OrdenTrabajo, solicitud.orden_generada_id, populate_existing=True)
            if orden is None or orden.vehiculo_id != solicitud.vehiculo_id:
                raise NuevaAtencionConflictoError("La asociación histórica de la solicitud requiere revisión")
            db.commit()
            return solicitud, orden, False
        validar_generacion(solicitud.situacion, antecedente.estado_codigo)
        orden = registrar_orden_sin_confirmar(db, solicitud.vehiculo_id, principal.usuario_id)
        solicitud.orden_generada_id = orden.orden_id
        db.flush()
        db.commit()
        return solicitud, orden, True
    except (NuevaAtencionNoEncontradaError, NuevaAtencionConflictoError):
        db.rollback()
        raise
    except (VehiculoConOrdenActivaError, VehiculoNoEncontradoError) as exc:
        db.rollback()
        raise NuevaAtencionConflictoError(str(exc)) from exc
    except (CupoDiarioNoConfiguradoError, CupoDiarioExcedidoError) as exc:
        db.rollback()
        if exc.rechazo is not None:
            try:
                registrar_rechazo_cupo(db, exc.rechazo)
            except PersistenciaCupoIngresosError as auditoria:
                raise PersistenciaNuevaAtencionError("No fue posible guardar la auditoría del rechazo de cupo") from auditoria
        raise NuevaAtencionConflictoError(str(exc)) from exc
    except PersistenciaCupoIngresosError as exc:
        db.rollback()
        raise PersistenciaNuevaAtencionError("No fue posible validar el cupo diario") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaNuevaAtencionError("No fue posible generar la orden de nueva atención") from exc
