"""Solicitud y confirmación de cancelaciones."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual, obtener_token_bearer
from services.ms2_taller.adapters.outbound.integrations.cliente_ms3 import (
    DecisionNoVisibleError,
    ServicioPresupuestosNoDisponibleError,
    VerificadorAprobacionInicial,
    obtener_verificador_aprobacion_inicial,
)
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.inbound.http.schemas.orden import (
    SolicitudCancelacionRespuesta,
    CancelacionClienteSolicitud,
    OrdenRespuesta,
)
from shared.auth import NombreRol, PrincipalAutenticado
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
    OrdenObservacionInvalidaError,
    OrdenTransicionNoPermitidaError,
    PersistenciaOrdenError,
)
from services.ms2_taller.adapters.outbound.persistence.cancelaciones_orden import (
    listar_solicitudes_cancelacion_pendientes,
)
from services.ms2_taller.infrastructure.composicion import (
    confirmar_cancelacion_orden,
    solicitar_cancelacion_orden,
)


router = APIRouter()


@router.post(
    "/{orden_id}/cancelacion",
    response_model=SolicitudCancelacionRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Solicitar la cancelación administrativa de una orden",
    description=(
        "Solo el Cliente propietario. Registra motivo, actor y fecha sin cambiar "
        "el estado; el Administrador debe revisar y confirmar por la operación "
        "específica. MS3 se consulta para rechazar órdenes con aprobación inicial."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Cliente"},
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada o ajena"},
        status.HTTP_409_CONFLICT: {
            "description": "La orden avanzó, ya tiene solicitud o existe aprobación inicial"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Motivo de cancelación vacío"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "No fue posible verificar la aprobación inicial en MS3"
        },
    },
)
def solicitar_cancelacion(
    orden_id: int,
    body: CancelacionClienteSolicitud,
    response: Response,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorAprobacionInicial = Depends(obtener_verificador_aprobacion_inicial),
) -> SolicitudCancelacionRespuesta:
    try:
        solicitud, creada = solicitar_cancelacion_orden(
            db,
            orden_id=orden_id,
            principal=principal,
            token=token,
            motivo=body.motivo,
            verificador=verificador,
        )
        response.status_code = status.HTTP_201_CREATED if creada else status.HTTP_200_OK
        return SolicitudCancelacionRespuesta.model_validate(solicitud)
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
    except OrdenObservacionInvalidaError as exc:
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
            detail="No fue posible registrar la solicitud de cancelación",
        ) from exc
    except ServicioPresupuestosNoDisponibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No fue posible verificar la aprobación inicial en MS3",
        ) from exc
    except DecisionNoVisibleError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Orden no encontrada") from exc


@router.get(
    "/cancelaciones/pendientes",
    response_model=list[SolicitudCancelacionRespuesta],
    summary="Listar solicitudes de cancelación pendientes de revisión",
    responses={401: {"description": "JWT ausente o inválido"},
               403: {"description": "Se requiere rol Administrador"}},
)
def listar_cancelaciones_pendientes(
    response: Response,
    limite: int = Query(default=50, ge=1, le=100),
    desde: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> list[SolicitudCancelacionRespuesta]:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(status_code=403, detail="Se requiere rol Administrador")
    solicitudes, total = listar_solicitudes_cancelacion_pendientes(
        db, limite=limite, desde=desde
    )
    response.headers["X-Total-Count"] = str(total)
    return [SolicitudCancelacionRespuesta.model_validate(solicitud)
            for solicitud in solicitudes]


@router.post(
    "/{orden_id}/cancelacion/confirmacion",
    response_model=OrdenRespuesta,
    summary="Confirmar administrativamente una solicitud de cancelación",
    description=(
        "Solo Administrador. Comprueba que la solicitud esté pendiente, que la "
        "orden siga en estado cancelable y vuelve a consultar a MS3 antes de "
        "registrar Cancelado e historial en una sola transacción."
    ),
    responses={401: {"description": "JWT ausente o inválido"},
               403: {"description": "Se requiere rol Administrador"},
               404: {"description": "Orden no encontrada"},
               409: {"description": "Solicitud no pendiente o aprobación inicial existente"},
               500: {"description": "No fue posible confirmar la cancelación"},
               503: {"description": "No fue posible verificar MS3"}},
)
def confirmar_cancelacion(
    orden_id: int,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorAprobacionInicial = Depends(obtener_verificador_aprobacion_inicial),
) -> OrdenTrabajo:
    try:
        return confirmar_cancelacion_orden(
            db, orden_id=orden_id, principal=principal, token=token,
            verificador=verificador,
        )
    except OrdenNoEncontradaError as exc:
        raise HTTPException(status_code=404, detail="Orden no encontrada") from exc
    except OrdenEstadoNoAutorizadoError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except OrdenTransicionNoPermitidaError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DecisionNoVisibleError as exc:
        raise HTTPException(status_code=404, detail="Orden no encontrada") from exc
    except ServicioPresupuestosNoDisponibleError as exc:
        raise HTTPException(status_code=503, detail="No fue posible verificar MS3") from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(status_code=500,
                            detail="No fue posible confirmar la cancelación") from exc
