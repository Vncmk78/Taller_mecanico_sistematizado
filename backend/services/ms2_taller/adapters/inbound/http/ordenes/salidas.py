"""Confirmación de la entrega y devolución de vehículos."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual
from services.ms2_taller.adapters.inbound.http.schemas.orden import (
    EntregaOrdenRespuesta,
    DevolucionOrdenRespuesta,
    DevolucionSolicitud,
    EntregaSolicitud,
    OrdenRespuesta,
)
from shared.auth import NombreRol, PrincipalAutenticado
from services.ms2_taller.application.use_cases.ordenes.errores import (
    EntregaOrdenInconsistenteError,
    SalidaVehiculoNoPermitidaError,
    OrdenNoEncontradaError,
    OrdenTransicionNoPermitidaError,
    PersistenciaOrdenError,
)
from services.ms2_taller.infrastructure.composicion import (
    registrar_entrega_fisica,
    registrar_devolucion_fisica,
)


router = APIRouter()


@router.post(
    "/{orden_id}/entrega",
    response_model=EntregaOrdenRespuesta,
    summary="Registrar la entrega física de una orden",
    description=(
        "Solo un Administrador puede confirmar la entrega de una orden en "
        "estado Listo. El responsable y la fecha/hora se obtienen del JWT y "
        "del servidor. Repetir una entrega ya registrada devuelve el mismo "
        "registro, sin duplicar el historial. La primera entrega cierra el "
        "ingreso físico en la misma transacción; no corrige salidas históricas."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada"},
        status.HTTP_409_CONFLICT: {
            "description": "La orden debe estar en Listo para registrar su entrega"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible registrar la entrega física"
        },
    },
)
def confirmar_entrega_orden(
    orden_id: int,
    body: EntregaSolicitud | None = None,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> EntregaOrdenRespuesta:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Se requiere rol Administrador",
        )
    try:
        orden, historial = registrar_entrega_fisica(
            db,
            orden_id=orden_id,
            administrador_id=principal.usuario_id,
            observacion=body.observacion if body is not None else None,
        )
        return EntregaOrdenRespuesta(
            **OrdenRespuesta.model_validate(orden).model_dump(),
            entregado_en=orden.entregado_en,
            entregado_por_id=orden.entregado_por_id,
            historial_id=historial.historial_id,
        )
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except (OrdenTransicionNoPermitidaError, SalidaVehiculoNoPermitidaError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except EntregaOrdenInconsistenteError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="La orden no conserva un registro de entrega completo",
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible registrar la entrega física",
        ) from exc


@router.post(
    "/{orden_id}/devolucion",
    response_model=DevolucionOrdenRespuesta,
    summary="Registrar la devolución física de una orden cancelada",
    description=(
        "Solo Administrador. Conserva Cancelado, registra fecha del servidor y "
        "responsable del JWT, y cierra el ingreso en una sola transacción. "
        "Un reintento conserva la auditoría original. No crea un cambio de "
        "estado ni permite salir mientras otra orden del ingreso siga activa."
    ),
    responses={
        401: {"description": "JWT ausente o inválido"},
        403: {"description": "Se requiere rol Administrador"},
        404: {"description": "Orden no encontrada"},
        409: {"description": "Estado o ingreso incompatible con la devolución"},
        500: {"description": "No fue posible registrar la devolución física"},
    },
)
def confirmar_devolucion_orden(
    body: DevolucionSolicitud,
    orden_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> DevolucionOrdenRespuesta:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(status_code=403, detail="Se requiere rol Administrador")
    try:
        orden = registrar_devolucion_fisica(
            db, orden_id=orden_id, administrador_id=principal.usuario_id,
        )
        return DevolucionOrdenRespuesta.model_validate(orden)
    except OrdenNoEncontradaError as exc:
        raise HTTPException(status_code=404, detail="Orden no encontrada") from exc
    except SalidaVehiculoNoPermitidaError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=500, detail="No fue posible registrar la devolución física",
        ) from exc
