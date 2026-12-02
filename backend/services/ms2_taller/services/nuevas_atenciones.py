"""Compone los casos de nuevas atenciones para las entradas HTTP existentes."""

from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence import nuevas_atenciones_sql as sql
from services.ms2_taller.adapters.outbound.persistence.generacion_atencion_sql import GeneracionAtencionSQL
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.solicitud_nueva_atencion import SolicitudNuevaAtencion
from services.ms2_taller.adapters.outbound.persistence.nuevas_atenciones_sql import (
    RegistroRevisionSQL, RegistroSolicitudSQL, bloquear_solicitud_y_antecedente,
)
from services.ms2_taller.application.ports.repositorio_nuevas_atenciones import (
    PersistenciaNuevaAtencionError as PersistenciaNuevaAtencionError,
)
from services.ms2_taller.application.use_cases.nuevas_atenciones.aprobar import revisar
from services.ms2_taller.application.use_cases.nuevas_atenciones.consultar import filtro_cliente
from services.ms2_taller.application.use_cases.nuevas_atenciones.generar_orden import generar
from services.ms2_taller.application.use_cases.nuevas_atenciones.solicitar import solicitar
from services.ms2_taller.domain.rules.nuevas_atenciones import (
    NuevaAtencionConflictoError as NuevaAtencionConflictoError,
    NuevaAtencionInvalidaError as NuevaAtencionInvalidaError,
    NuevaAtencionNoAutorizadaError as NuevaAtencionNoAutorizadaError,
    NuevaAtencionNoEncontradaError as NuevaAtencionNoEncontradaError,
)
from services.ms2_taller.services.cupo_ingresos import registrar_rechazo_cupo
from services.ms2_taller.services.ordenes import registrar_orden_sin_confirmar
from shared.domain.identidad import PrincipalAutenticado


def solicitar_nueva_atencion(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, descripcion: str,
) -> tuple[SolicitudNuevaAtencion, bool]:
    return solicitar(
        RegistroSolicitudSQL(db), orden_id=orden_id, principal=principal, descripcion=descripcion,
    )


def listar_nuevas_atenciones(
    db: Session, *, principal: PrincipalAutenticado, situacion: str | None = None,
    orden_cancelada_id: int | None = None, orden_generada_id: int | None = None,
    limit: int = 20, offset: int = 0,
) -> tuple[list[SolicitudNuevaAtencion], int]:
    return sql.listar_nuevas_atenciones(
        db, cliente_usuario_id=filtro_cliente(principal), situacion=situacion,
        orden_cancelada_id=orden_cancelada_id, orden_generada_id=orden_generada_id,
        limit=limit, offset=offset,
    )


def obtener_nueva_atencion(
    db: Session, *, solicitud_id: int, principal: PrincipalAutenticado,
) -> SolicitudNuevaAtencion:
    return sql.obtener_nueva_atencion(db, solicitud_id=solicitud_id, cliente_usuario_id=filtro_cliente(principal))


def revisar_nueva_atencion(
    db: Session, *, solicitud_id: int, principal: PrincipalAutenticado,
    decision: str, respuesta: str,
) -> SolicitudNuevaAtencion:
    return revisar(RegistroRevisionSQL(db, solicitud_id), principal, decision, respuesta)


def generar_orden_nueva_atencion(
    db: Session, *, solicitud_id: int, principal: PrincipalAutenticado,
) -> tuple[SolicitudNuevaAtencion, OrdenTrabajo, bool]:
    registro = GeneracionAtencionSQL(
        db, bloquear_solicitud_y_antecedente, registrar_orden_sin_confirmar, registrar_rechazo_cupo,
    )
    return generar(registro, solicitud_id, principal)
