"""Asignación y reasignación del mecánico responsable."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual, obtener_token_bearer
from services.ms2_taller.adapters.outbound.integrations.cliente_ms1 import (
    MecanicoNoValidoError,
    ServicioUsuariosNoDisponibleError,
    VerificadorMecanicos,
    obtener_verificador_mecanicos,
)
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.inbound.http.schemas.orden import AsignacionMecanicoActualizar, OrdenRespuesta
from services.ms2_taller.services.capacidad_mecanicos import (
    CapacidadMecanicoExcedidaError,
    CapacidadMecanicoNoConfiguradaError,
)
from shared.domain.identidad import PrincipalAutenticado
from shared.errores_auth import error_sin_permiso
from services.ms2_taller.application.use_cases.ordenes.errores import (
    AutoasignacionMecanicoError,
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
    OrdenTerminalError,
    PersistenciaOrdenError,
)
from services.ms2_taller.infrastructure.composicion import verificar_y_asignar_mecanico


router = APIRouter()


@router.put(
    "/{orden_id}/mecanico",
    response_model=OrdenRespuesta,
    summary="Asignar o reasignar el mecánico responsable",
    responses={
        422: {"description": "Destino inexistente, inactivo, sin rol Mecánico o datos inválidos"},
        503: {"description": "MS1 no disponible para validar el destino; no se guarda el cambio"},
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_404_NOT_FOUND: {"description": "Orden no encontrada"},
        status.HTTP_409_CONFLICT: {
            "description": (
                "Un administrador-mecánico no puede autoasignarse o la orden "
                "está en estado terminal, no se configuró capacidad o el "
                "mecánico alcanzó el límite"
            )
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
    },
)
def actualizar_mecanico_responsable(
    orden_id: int,
    body: AsignacionMecanicoActualizar,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorMecanicos = Depends(obtener_verificador_mecanicos),
) -> OrdenTrabajo:
    try:
        return verificar_y_asignar_mecanico(
            db,
            orden_id=orden_id,
            mecanico_id=body.mecanico_id,
            principal=principal,
            token=token,
            verificador=verificador,
            observacion=body.observacion,
        )
    except OrdenEstadoNoAutorizadoError as exc:
        raise error_sin_permiso() from exc
    except AutoasignacionMecanicoError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except MecanicoNoValidoError as exc:
        raise HTTPException(
            status_code=422,
            detail="El usuario de destino debe existir, estar activo y tener rol Mecánico",
        ) from exc
    except ServicioUsuariosNoDisponibleError as exc:
        raise HTTPException(
            status_code=503,
            detail="No fue posible validar el mecánico con el servicio de usuarios",
        ) from exc
    except OrdenNoEncontradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada",
        ) from exc
    except OrdenTerminalError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except CapacidadMecanicoNoConfiguradaError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except CapacidadMecanicoExcedidaError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible asignar el mecánico",
        ) from exc
