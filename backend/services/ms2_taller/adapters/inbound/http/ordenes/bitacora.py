"""Consulta y registro de avances de trabajo."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual
from services.ms2_taller.adapters.outbound.persistence.models.bitacora_orden import BitacoraOrden
from services.ms2_taller.adapters.inbound.http.schemas.bitacora import BitacoraCrear, BitacoraRespuesta
from services.ms2_taller.services.bitacora import (
    BitacoraEntradaInvalidaError,
    BitacoraNoAutorizadaError,
    BitacoraRepuestoInvalidoError,
    listar_bitacora_orden,
    registrar_entrada_bitacora,
)
from shared.auth import PrincipalAutenticado
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenNoEncontradaError,
    PersistenciaOrdenError,
)


router = APIRouter()


@router.get(
    "/{orden_id}/bitacora",
    response_model=list[BitacoraRespuesta],
    summary="Consultar la bitácora de trabajo de una orden",
    description=(
        "Devuelve todos los registros por fecha/hora e identificador ascendente, "
        "con el autor, el tipo (observación o acción), el texto y los repuestos "
        "utilizados. Aplica la misma visibilidad del detalle: Administrador ve "
        "todas; Cliente sus vehículos; Mecánico sus órdenes asignadas; multirol "
        "combina los alcances. Una orden inexistente o ajena responde 404; una "
        "visible sin registros devuelve []."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la consulta"
        },
    },
)
def consultar_bitacora_orden(
    orden_id: int,
    response: Response,
    limite: int = Query(default=50, ge=1, le=100),
    desde: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> list[BitacoraOrden]:
    try:
        entradas, total = listar_bitacora_orden(
            db, principal, orden_id, limite=limite, desde=desde
        )
        response.headers["X-Total-Count"] = str(total)
        return entradas
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar la bitácora de la orden",
        ) from exc


@router.post(
    "/{orden_id}/bitacora",
    response_model=BitacoraRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar una observación o acción en la bitácora",
    description=(
        "Registra lo que el mecánico observa o ejecuta sobre una orden sin "
        "cambiar su estado. Una observación es una nota libre; una acción puede "
        "declarar los repuestos utilizados (texto libre y cantidad). Solo el "
        "mecánico asignado o un administrador pueden registrarla. No acepta "
        "estado, actor ni fecha en el cuerpo."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {
            "description": "Se requiere ser el mecánico asignado o Administrador"
        },
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada o ajena"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Tipo, descripción o repuestos inválidos"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
    },
)
def registrar_bitacora_orden(
    orden_id: int,
    body: BitacoraCrear,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> BitacoraOrden:
    try:
        return registrar_entrada_bitacora(
            db,
            orden_id=orden_id,
            principal=principal,
            tipo=body.tipo,
            descripcion=body.descripcion,
            repuestos=[repuesto.model_dump() for repuesto in body.repuestos],
        )
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except BitacoraNoAutorizadaError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except (BitacoraEntradaInvalidaError, BitacoraRepuestoInvalidoError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible registrar la entrada de la bitácora",
        ) from exc
