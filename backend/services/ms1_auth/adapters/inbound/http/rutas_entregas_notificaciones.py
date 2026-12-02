"""Registro propio de dispositivos y seguimiento/reintento de canales."""

from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response, Path
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from services.ms1_auth.infrastructure.database import get_db
from services.ms1_auth.infrastructure.dependencies import obtener_principal_actual
from services.ms1_auth.adapters.outbound.persistence.entregas_sql import (
    EntregaLeida, PersistenciaEntregaError, RecursoDeNotificacionNoEncontrado,
    consultar_entregas, desactivar_dispositivo, listar_dispositivos, reintentar_entregas,
)
from services.ms1_auth.adapters.inbound.http.schemas.entrega_notificacion import (
    DispositivoRegistrar,
    DispositivoRespuesta,
    EntregaRespuesta,
    IntentoEntregaRespuesta,
)
from services.ms1_auth.services.entregas_notificaciones import (
    registrar_dispositivo,
)
from shared.auth import PrincipalAutenticado

router = APIRouter(prefix="/notificaciones", tags=["notificaciones"])


@router.post(
    "/dispositivos",
    response_model=DispositivoRespuesta,
    status_code=201,
    responses={
        200: {"description": "Registro existente actualizado", "model": DispositivoRespuesta},
        401: {"description": "JWT requerido"},
        409: {"description": "Registro concurrente; reintentar"},
    },
)
def registrar(
    body: DispositivoRegistrar,
    response: Response,
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    db: Session = Depends(get_db),
):
    try:
        d, creado = registrar_dispositivo(
            db, principal.usuario_id, body.token.get_secret_value(), body.plataforma
        )
        if not creado:
            response.status_code = 200
        return d
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="El dispositivo se registró simultáneamente; vuelva a consultar o registrar",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500, detail="No fue posible registrar el dispositivo"
        ) from exc


@router.get("/dispositivos", response_model=list[DispositivoRespuesta])
def listar(
    response: Response,
    limite: int = Query(default=50, ge=1, le=100),
    desde: int = Query(default=0, ge=0),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    db: Session = Depends(get_db),
):
    filas, total = listar_dispositivos(db, principal.usuario_id, limite=limite, desde=desde)
    response.headers["X-Total-Count"] = str(total)
    return filas


@router.delete(
    "/dispositivos/{dispositivo_id}",
    status_code=204,
    responses={404: {"description": "Dispositivo inexistente o ajeno"}},
)
def desactivar(
    dispositivo_id: UUID,
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    db: Session = Depends(get_db),
) -> None:
    try:
        desactivar_dispositivo(db, principal.usuario_id, dispositivo_id)
    except RecursoDeNotificacionNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PersistenciaEntregaError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc




@router.get(
    "/{notificacion_id}/entregas",
    response_model=list[EntregaRespuesta],
    responses={404: {"description": "Aviso inexistente o ajeno"}},
)
def consultar(
    response: Response,
    notificacion_id: int = Path(gt=0),
    limite: int = Query(default=50, ge=1, le=100),
    desde: int = Query(default=0, ge=0),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    db: Session = Depends(get_db),
):
    try:
        entregas, total = consultar_entregas(
            db, principal.usuario_id, notificacion_id, limite=limite, desde=desde,
        )
    except RecursoDeNotificacionNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    response.headers["X-Total-Count"] = str(total)
    return [_a_respuesta(entrega) for entrega in entregas]


@router.post(
    "/{notificacion_id}/reintentos",
    response_model=list[EntregaRespuesta],
    responses={404: {"description": "Aviso inexistente o ajeno"}},
)
def reintentar(
    notificacion_id: int = Path(gt=0),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    db: Session = Depends(get_db),
):
    try:
        entregas = reintentar_entregas(db, principal.usuario_id, notificacion_id)
    except RecursoDeNotificacionNoEncontrado as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PersistenciaEntregaError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return [_a_respuesta(entrega) for entrega in entregas]


def _a_respuesta(entrega: EntregaLeida) -> EntregaRespuesta:
    return EntregaRespuesta(
        entrega_id=entrega.entrega_id,
        canal=entrega.canal,
        estado=entrega.estado,
        intentos=entrega.intentos,
        aceptada_en=entrega.aceptada_en,
        ultimo_error=entrega.ultimo_error,
        intentos_registrados=[
            IntentoEntregaRespuesta.model_validate(intento) for intento in entrega.intentos_registrados
        ],
    )
