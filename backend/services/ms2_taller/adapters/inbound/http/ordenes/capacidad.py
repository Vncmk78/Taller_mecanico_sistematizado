"""Configuración de cupos diarios y carga por mecánico."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual
from services.ms2_taller.adapters.inbound.http.schemas.orden import (
    CapacidadMecanicoActualizar,
    CapacidadMecanicoRespuesta,
    CupoDiarioIngresosActualizar,
    CupoDiarioIngresosRespuesta,
)
from services.ms2_taller.services.capacidad_mecanicos import (
    PersistenciaCapacidadError,
    configurar_capacidad_mecanicos,
    obtener_configuracion_capacidad_mecanicos,
)
from services.ms2_taller.services.cupo_ingresos import (
    PersistenciaCupoIngresosError,
    configurar_cupo_diario_ingresos,
    obtener_cupo_diario_ingresos,
)
from shared.auth import NombreRol, PrincipalAutenticado


router = APIRouter()


@router.get(
    "/configuracion/capacidad/ingresos-diarios",
    response_model=CupoDiarioIngresosRespuesta,
    summary="Consultar el cupo diario de ingresos físicos",
)
def consultar_cupo_diario_ingresos(
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> dict[str, object]:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para realizar esta operación",
        )
    try:
        configuracion, jornada, cantidad, excedido = obtener_cupo_diario_ingresos(db)
        return {
            "max_ingresos_diarios": configuracion.max_ingresos_diarios,
            "actualizado_por_id": configuracion.actualizado_por_id,
            "actualizado_en": configuracion.actualizado_en,
            "jornada_local": jornada,
            "ingresos_registrados": cantidad,
            "sobre_limite": excedido,
        }
    except PersistenciaCupoIngresosError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar el cupo diario de ingresos",
        ) from exc


@router.put(
    "/configuracion/capacidad/ingresos-diarios",
    response_model=CupoDiarioIngresosRespuesta,
    summary="Configurar el máximo diario de ingresos físicos",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "El máximo debe ser un entero positivo"
        },
    },
)
def actualizar_cupo_diario_ingresos(
    body: CupoDiarioIngresosActualizar,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> dict[str, object]:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para realizar esta operación",
        )
    try:
        configuracion, jornada, cantidad, excedido = configurar_cupo_diario_ingresos(
            db,
            max_ingresos_diarios=body.max_ingresos_diarios,
            administrador_id=principal.usuario_id,
        )
        return {
            "max_ingresos_diarios": configuracion.max_ingresos_diarios,
            "actualizado_por_id": configuracion.actualizado_por_id,
            "actualizado_en": configuracion.actualizado_en,
            "jornada_local": jornada,
            "ingresos_registrados": cantidad,
            "sobre_limite": excedido,
        }
    except PersistenciaCupoIngresosError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible guardar el cupo diario de ingresos",
        ) from exc


@router.get(
    "/configuracion/capacidad/mecanicos",
    response_model=CapacidadMecanicoRespuesta,
    summary="Consultar el límite de órdenes activas por mecánico",
)
def consultar_capacidad_mecanicos(
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> dict[str, object]:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para realizar esta operación",
        )
    try:
        configuracion, sobre_limite = obtener_configuracion_capacidad_mecanicos(db)
        return {
            "max_ordenes_activas": configuracion.max_ordenes_activas,
            "actualizado_por_id": configuracion.actualizado_por_id,
            "actualizado_en": configuracion.actualizado_en,
            "mecanicos_sobre_limite": sobre_limite,
        }
    except PersistenciaCapacidadError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible consultar la capacidad de los mecánicos",
        ) from exc


@router.put(
    "/configuracion/capacidad/mecanicos",
    response_model=CapacidadMecanicoRespuesta,
    summary="Configurar el máximo de órdenes activas por mecánico",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "JWT ausente o inválido"},
        status.HTTP_403_FORBIDDEN: {"description": "Se requiere rol Administrador"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "El máximo debe ser un entero positivo"
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "description": "No fue posible guardar la configuración"
        },
    },
)
def actualizar_capacidad_mecanicos(
    body: CapacidadMecanicoActualizar,
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
) -> dict[str, object]:
    if NombreRol.ADMINISTRADOR not in principal.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para realizar esta operación",
        )
    try:
        configuracion, sobre_limite = configurar_capacidad_mecanicos(
            db,
            max_ordenes_activas=body.max_ordenes_activas,
            administrador_id=principal.usuario_id,
        )
        return {
            "max_ordenes_activas": configuracion.max_ordenes_activas,
            "actualizado_por_id": configuracion.actualizado_por_id,
            "actualizado_en": configuracion.actualizado_en,
            "mecanicos_sobre_limite": sobre_limite,
        }
    except PersistenciaCapacidadError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="No fue posible guardar la capacidad de los mecánicos",
        ) from exc
