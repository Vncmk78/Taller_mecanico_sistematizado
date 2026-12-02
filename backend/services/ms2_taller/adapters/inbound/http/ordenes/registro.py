"""Alta de una orden de trabajo."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.inbound.http.schemas.orden import OrdenCrear, OrdenRespuesta
from services.ms2_taller.services.cupo_ingresos import (
    CupoDiarioExcedidoError,
    CupoDiarioNoConfiguradoError,
)
from shared.auth import NombreRol, PrincipalAutenticado
from shared.errores_auth import error_sin_permiso
from services.ms2_taller.application.use_cases.ordenes.errores import (
    PersistenciaOrdenError,
    VehiculoNoEncontradoError,
    VehiculoConOrdenActivaError,
)
from services.ms2_taller.infrastructure.composicion import crear_orden


router = APIRouter()


@router.post(
    "",
    response_model=OrdenRespuesta,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una orden de trabajo",
    description=(
        "Solo Administrador. Si el vehículo no tiene un ingreso físico abierto, "
        "se valida el cupo de la jornada local antes de registrar el nuevo ingreso. "
        "Una orden nueva que reutiliza un ingreso abierto no consume otro cupo. "
        "Solo se permite una orden activa por vehículo: cualquier estado salvo "
        "Entregado o Cancelado. Si existe otra, responde 409 sin crear registros."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_404_NOT_FOUND: {"description": "Vehículo no encontrado"},
        status.HTTP_409_CONFLICT: {
            "description": "Vehículo con orden activa, cupo diario agotado o aún no configurado"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible completar la persistencia"
        },
    },
)
def registrar_orden(
    body: OrdenCrear,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> OrdenTrabajo:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise error_sin_permiso()
    try:
        return crear_orden(db, body.vehiculo_id, principal.usuario_id)
    except VehiculoConOrdenActivaError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CupoDiarioNoConfiguradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Configura el máximo diario de ingresos físicos antes de recibir vehículos",
        ) from exc
    except CupoDiarioExcedidoError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El taller ya alcanzó el máximo diario de ingresos físicos",
        ) from exc
    except VehiculoNoEncontradoError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehículo no encontrado",
        ) from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible crear la orden",
        ) from exc
