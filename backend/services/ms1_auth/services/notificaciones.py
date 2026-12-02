"""Creación idempotente y consulta de notificaciones en MS1."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models.notificacion import Notificacion
from services.ms1_auth.services.entregas_notificaciones import encolar_canales
from services.ms1_auth.adapters.inbound.http.schemas.notificacion import EventoEstadoOrden, EventoRevisionNuevaAtencion, EventoSolicitudNuevaAtencion
from services.ms1_auth.application.ports.repositorio_notificaciones import (
    DestinatarioNotificacionInvalidoError, PersistenciaNotificacionError,
)
from services.ms1_auth.application.use_cases.notificaciones.crear_notificacion import recibir_aviso
from services.ms1_auth.domain.entities.notificacion import AvisoOrden
from services.ms1_auth.adapters.outbound.persistence.notificaciones_sql import (
    AvisosAdministrativosSQL, RegistroAvisosSQL, contar_notificaciones, listar_notificaciones, marcar_leida,
)
from services.ms1_auth.application.use_cases.notificaciones.avisar_administradores import (
    AvisoPersonal, recibir as recibir_para_administradores,
)
from services.ms1_auth.domain.rules.notificaciones import texto_estado_orden


def recibir_evento_estado_orden(
    db: Session, evento: EventoEstadoOrden
) -> tuple[Notificacion, bool]:
    """Persiste un aviso una vez; reintentos con el mismo evento son inocuos."""
    titulo, mensaje = texto_estado_orden(evento.orden_id, evento.estado_nuevo)
    return _recibir_aviso(
        db,
        evento,
        orden_id=evento.orden_id,
        titulo=titulo,
        mensaje=mensaje,
    )


def recibir_evento_revision_nueva_atencion(
    db: Session, evento: EventoRevisionNuevaAtencion,
) -> tuple[Notificacion, bool]:
    return _recibir_aviso(
        db, evento, orden_id=evento.orden_cancelada_id,
        titulo=f"Solicitud de nueva atención {evento.decision}",
        mensaje=(f"El taller revisó la solicitud n° {evento.solicitud_id}: {evento.decision}. "
                 f"Consulta la respuesta en Nuevas Atenciones o desde la orden cancelada n° {evento.orden_cancelada_id}."),
    )


def _recibir_aviso(
    db: Session, evento: EventoEstadoOrden | EventoRevisionNuevaAtencion,
    *, orden_id: int, titulo: str, mensaje: str,
) -> tuple[Notificacion, bool]:
    aviso = AvisoOrden(
        evento_id=evento.evento_id, cliente_usuario_id=evento.cliente_usuario_id,
        tipo=evento.tipo, orden_id=orden_id, vehiculo_id=evento.vehiculo_id,
        ocurrido_en=evento.ocurrido_en, titulo=titulo, mensaje=mensaje,
        solicitud_id=getattr(evento, "solicitud_id", None),
        presupuesto_id=getattr(evento, "presupuesto_id", None),
    )
    registro = RegistroAvisosSQL(db, encolar_canales)
    notificacion, repetido = recibir_aviso(registro, aviso)
    if not repetido:
        registro.refrescar(notificacion)
    return notificacion, repetido


def encolar_bienvenida_cliente(db: Session, *, usuario_id: int) -> None:
    """Registra el correo de bienvenida en la transacción del alta del cliente."""
    aviso = Notificacion(
        evento_id=uuid4(),
        destinatario_id=usuario_id,
        tipo="cliente.registrado",
        titulo="Te damos la bienvenida a TallerConnect",
        mensaje=(
            "Tu cuenta de cliente se creó correctamente. "
            "Para comenzar, abre TallerConnect y elige Iniciar sesión con el correo "
            "que usaste al registrarte. Desde tu cuenta puedes registrar tu vehículo "
            "y consultar el avance de tus órdenes."
        ),
        ocurrido_en=datetime.now(timezone.utc),
    )
    db.add(aviso)
    encolar_canales(db, aviso, solo_correo=True)


def recibir_solicitud_nueva_atencion(db: Session, evento: EventoSolicitudNuevaAtencion) -> tuple[int,int]:
    return recibir_aviso_personal(db, evento, orden_id=evento.orden_cancelada_id, vehiculo_id=evento.vehiculo_id,
        solicitud_id=evento.solicitud_id, titulo="Solicitud de nueva atención pendiente",
        mensaje=f"El Cliente solicitó una nueva atención (solicitud n° {evento.solicitud_id}, orden cancelada n° {evento.orden_cancelada_id}). Revísela en Nuevas atenciones.")


def recibir_aviso_personal(
    db: Session, evento, *, orden_id=None, vehiculo_id=None, solicitud_id=None,
    presupuesto_id=None, repuesto_id=None, titulo: str, mensaje: str,
) -> tuple[int, int]:
    aviso = AvisoPersonal(
        evento.evento_id, evento.tipo, evento.ocurrido_en, titulo, mensaje,
        orden_id, vehiculo_id, solicitud_id, presupuesto_id, repuesto_id,
    )
    return recibir_para_administradores(AvisosAdministrativosSQL(db, encolar_canales), aviso)
