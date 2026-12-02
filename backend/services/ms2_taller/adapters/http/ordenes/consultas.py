"""Listado de órdenes e historial por recurso."""
from __future__ import annotations

import logging
import re
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from sqlalchemy.orm import Session
from services.ms2_taller.db import get_db
from services.ms2_taller.dependencies import obtener_principal_actual
from services.ms2_taller.models.historial_estado import HistorialEstado
from services.ms2_taller.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.schemas.orden import (
    HistorialOrdenesVehiculoRespuesta,
    HistorialEstadoRespuesta,
    OrdenRespuesta,
)
from services.ms2_taller.application.ordenes.errores import (
    OrdenNoEncontradaError,
    PersistenciaOrdenError,
    VehiculoNoEncontradoError,
)
from services.ms2_taller.composicion_ordenes import (
    listar_ordenes,
    listar_historial_ordenes_vehiculo,
    obtener_historial_orden,
    obtener_orden_visible,
)
from shared.auth import NombreRol, PrincipalAutenticado


router = APIRouter()

logger = logging.getLogger("services.ms2_taller.routers.ordenes")
_REQUEST_ID_VALIDO = re.compile(r"[A-Za-z0-9-]{1,128}")
_SQLSTATE_VALIDO = re.compile(r"[A-Z0-9]{5}")


@router.get(
    "",
    response_model=list[OrdenRespuesta],
    summary="Listar órdenes visibles",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la consulta"
        },
    },
)
def consultar_ordenes(
    request: Request,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> list[OrdenTrabajo]:
    try:
        return listar_ordenes(db, principal)
    except PersistenciaOrdenError as exc:
        request_id = request.headers.get("x-request-id", "")
        if not _REQUEST_ID_VALIDO.fullmatch(request_id):
            request_id = "no-disponible"
        causa = exc.__cause__
        sqlstate = getattr(getattr(causa, "orig", None), "sqlstate", None)
        if not isinstance(sqlstate, str) or not _SQLSTATE_VALIDO.fullmatch(sqlstate):
            sqlstate = "no-disponible"
        # No registrar la excepción completa: puede contener SQL, parámetros o DSN.
        logger.error(
            "ms2_consulta_ordenes_fallida request_id=%s tipo=%s sqlstate=%s",
            request_id,
            type(causa).__name__ if causa is not None else "no-disponible",
            sqlstate,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar las órdenes",
        ) from exc


@router.get(
    "/vehiculo/{vehiculo_id}/historial",
    response_model=HistorialOrdenesVehiculoRespuesta,
    summary="Consultar el historial paginado de órdenes de un vehículo",
    description=(
        "Ordena por fecha de creación descendente y desempata por ID. "
        "Cliente ve un vehículo propio, Mecánico solo órdenes actualmente "
        "asignadas a él y Administrador ve todas."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_404_NOT_FOUND: {"description": "Vehículo no encontrado"},
        status.HTTP_422_UNPROCESSABLE_ENTITY: {
            "description": "Identificador o parámetros de página inválidos"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible consultar el historial"
        },
    },
)
def consultar_historial_ordenes_vehiculo(
    vehiculo_id: int = Path(gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> dict[str, object]:
    try:
        items, total = listar_historial_ordenes_vehiculo(
            db, principal, vehiculo_id, limit=limit, offset=offset
        )
        return {"items": items, "total": total, "limit": limit, "offset": offset}
    except VehiculoNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehículo no encontrado",
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar el historial del vehículo",
        ) from exc


@router.get(
    "/{orden_id}",
    response_model=OrdenRespuesta,
    summary="Consultar una orden visible",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la consulta"
        },
    },
)
def consultar_orden(
    orden_id: int,
    response: Response,
    solo_propietario: bool = Query(
        default=False, description="Verificar propiedad del cliente, incluso con otros roles.",
    ),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> OrdenTrabajo:
    try:
        if solo_propietario:
            if NombreRol.CLIENTE not in principal.roles:
                raise OrdenNoEncontradaError("Orden no encontrada")
            # La visibilidad como personal no autoriza a decidir como cliente.
            principal = PrincipalAutenticado(
                principal.usuario_id, frozenset({NombreRol.CLIENTE}),
            )
        orden = obtener_orden_visible(db, principal, orden_id)
        if solo_propietario:
            response.headers["X-Orden-Propiedad-Verificada"] = "true"
        return orden
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar la orden",
        ) from exc


@router.get(
    "/{orden_id}/historial",
    response_model=list[HistorialEstadoRespuesta],
    summary="Consultar el historial de estados de una orden",
    description=(
        "Devuelve todos los registros por fecha/hora e identificador ascendente. "
        "Aplica la misma visibilidad del detalle; sin registros devuelve []."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la consulta"
        },
    },
)
def consultar_historial_orden(
    orden_id: int,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> list[HistorialEstado]:
    try:
        return obtener_historial_orden(db, principal, orden_id)
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar el historial de la orden",
        ) from exc
