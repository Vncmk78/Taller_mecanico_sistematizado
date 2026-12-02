"""Cambio directo de estado de una orden."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.inbound.http.schemas.orden import CambioEstadoSolicitud, OrdenRespuesta
from shared.auth import PrincipalAutenticado
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenEstadoInvalidoError,
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
    OrdenObservacionInvalidaError,
    OrdenTransicionNoPermitidaError,
    PersistenciaOrdenError,
)
from services.ms2_taller.infrastructure.composicion import cambiar_estado_orden


router = APIRouter()


@router.patch(
    "/{orden_id}/estado",
    response_model=OrdenRespuesta,
    summary="Cambiar el estado de una orden",
    description=(
        "El PATCH genérico solo permite finalizar el trabajo (5 â†’ 6) al Mecánico "
        "asignado. La asignación (1 â†’ 2), el envío de presupuesto (2 â†’ 3) y la "
        "decisión inicial (3 â†’ 4/5/8) requieren sus operaciones específicas; "
        "3 â†’ 8 está disponible solo por el rechazo inicial verificado, no por "
        "cancelación genérica. La "
        "disponibilidad de repuestos (4 â†’ 5), entrega (6 â†’ 7) y cancelación "
        "genérica están bloqueadas hasta contar con operaciones que verifiquen "
        "sus hechos de negocio."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {
            "description": "Se requiere rol Administrador o Mecánico asignado; solo este último finaliza el trabajo"
        },
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada"},
        status.HTTP_409_CONFLICT: {
            "description": "Transición no permitida, terminal o reservada a una operación específica"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Estado de destino desconocido, cancelación sin motivo o datos inválidos"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
    },
)
def cambiar_estado(
    orden_id: int,
    body: CambioEstadoSolicitud,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> OrdenTrabajo:
    try:
        return cambiar_estado_orden(
            db,
            orden_id=orden_id,
            estado_destino=body.estado_destino,
            principal=principal,
            observacion=body.observacion,
        )
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except OrdenEstadoNoAutorizadoError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except (OrdenEstadoInvalidoError, OrdenObservacionInvalidaError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except OrdenTransicionNoPermitidaError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible cambiar el estado de la orden",
        ) from exc
