"""Confirmación REST de hechos de presupuestos e inventario."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.infrastructure.dependencies import obtener_principal_actual, obtener_token_bearer
from services.ms2_taller.adapters.outbound.integrations.cliente_ms3 import (
    DecisionNoAplicableError,
    DecisionNoVisibleError,
    ServicioPresupuestosNoDisponibleError,
    EnvioPresupuestoNoAplicableError,
    EnvioPresupuestoNoVisibleError,
    DisponibilidadRepuestosNoAplicableError,
    DisponibilidadRepuestosNoVisibleError,
    VerificadorDecisiones,
    VerificadorEnviosPresupuesto,
    VerificadorDisponibilidadRepuestos,
    obtener_verificador_decisiones,
    obtener_verificador_envios_presupuesto,
    obtener_verificador_disponibilidad_repuestos,
)
from shared.auth import PrincipalAutenticado
from shared.contratos_decisiones import (
    AplicacionDecisionRespuesta,
    AplicacionDisponibilidadRepuestosRespuesta,
    AplicacionEnvioPresupuestoRespuesta,
    DisponibilidadRepuestosSolicitud,
    DecisionOrdenSolicitud,
    EnvioPresupuestoSolicitud,
)
from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenEstadoNoAutorizadoError,
    OrdenNoEncontradaError,
    OrdenObservacionInvalidaError,
    OrdenTransicionNoPermitidaError,
    PersistenciaOrdenError,
)
from services.ms2_taller.infrastructure.composicion import (
    aplicar_decision_presupuesto,
    aplicar_disponibilidad_repuestos,
    aplicar_envio_inicial_presupuesto,
)


router = APIRouter()


@router.post(
    "/{orden_id}/envios-presupuesto",
    response_model=AplicacionEnvioPresupuestoRespuesta,
    summary="Aplicar el envío inicial de presupuesto verificado en MS3",
    description=(
        "Solo Administrador. Recibe únicamente presupuesto_id, consulta el envío "
        "inicial a MS3 y deriva 2 â†’ 3; no acepta actor ni estado destino. La "
        "referencia única en HistorialEstado hace idempotente el reintento. "
        "409 indica orden incompatible y 503 que no se pudo verificar el envío; "
        "los rechazos no cambian estado ni historial."
    ),
    responses={
        401: {"description": "JWT ausente o inválido"},
        403: {"description": "Se requiere rol Administrador"},
        404: {"description": "Orden o envío inicial inexistente"},
        409: {"description": "Estado incompatible con el envío inicial"},
        500: {"description": "Error de persistencia local"},
        503: {"description": "No fue posible verificar el envío en MS3"},
    },
)
def aplicar_envio_presupuesto(
    body: EnvioPresupuestoSolicitud,
    orden_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorEnviosPresupuesto = Depends(obtener_verificador_envios_presupuesto),
) -> AplicacionEnvioPresupuestoRespuesta:
    try:
        return aplicar_envio_inicial_presupuesto(
            db, orden_id=orden_id, presupuesto_id=body.presupuesto_id,
            principal=principal, token=token, verificador=verificador,
        )
    except (OrdenNoEncontradaError, EnvioPresupuestoNoVisibleError) as exc:
        raise HTTPException(404, "Orden o envío inicial no encontrado") from exc
    except OrdenEstadoNoAutorizadoError as exc:
        raise HTTPException(403, str(exc)) from exc
    except EnvioPresupuestoNoAplicableError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OrdenTransicionNoPermitidaError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ServicioPresupuestosNoDisponibleError as exc:
        raise HTTPException(503, "No fue posible verificar el envío en MS3") from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(500, "No fue posible aplicar el envío del presupuesto") from exc


@router.post(
    "/{orden_id}/decisiones-presupuesto", response_model=AplicacionDecisionRespuesta,
    summary="Aplicar una decisión inicial de presupuesto verificada en MS3",
    responses={
        401: {"description": "JWT ausente o inválido"},
        403: {"description": "Se requiere rol Cliente"},
        404: {"description": "Orden o decisión inexistente o ajena"},
        409: {"description": "Estado/evento incompatible o decisión no aplicable"},
        422: {"description": "Referencia inválida o cancelación sin motivo"},
        500: {"description": "Error de persistencia local"},
        503: {"description": "No fue posible verificar la decisión en MS3"},
    },
)
def aplicar_decision(
    body: DecisionOrdenSolicitud, orden_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorDecisiones = Depends(obtener_verificador_decisiones),
) -> AplicacionDecisionRespuesta:
    try:
        return aplicar_decision_presupuesto(
            db, orden_id=orden_id, decision_id=body.decision_id,
            principal=principal, token=token, verificador=verificador,
        )
    except (OrdenNoEncontradaError, DecisionNoVisibleError) as exc:
        raise HTTPException(404, "Orden o decisión no encontrada") from exc
    except OrdenEstadoNoAutorizadoError as exc:
        raise HTTPException(403, str(exc)) from exc
    except (OrdenTransicionNoPermitidaError, DecisionNoAplicableError) as exc:
        raise HTTPException(409, str(exc)) from exc
    except OrdenObservacionInvalidaError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ServicioPresupuestosNoDisponibleError as exc:
        raise HTTPException(503, "No fue posible verificar la decisión en MS3") from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(500, "No fue posible aplicar la decisión") from exc


@router.post(
    "/{orden_id}/disponibilidad-repuestos",
    response_model=AplicacionDisponibilidadRepuestosRespuesta,
    include_in_schema=False,
    summary="Iniciar reparación tras verificar una reserva de repuestos",
    description=(
        "Solo Administrador. MS2 valida la reserva persistida en MS3 antes de "
        "derivar Esperando repuestos â†’ En reparación. La clave de operación "
        "hace idempotente el reintento y queda registrada en el historial."
    ),
    responses={
        401: {"description": "JWT ausente o inválido"},
        403: {"description": "Se requiere rol Administrador"},
        404: {"description": "Orden o reserva de repuestos no encontrada"},
        409: {"description": "Orden en estado incompatible o reserva no confirmada"},
        422: {"description": "Clave de operación inválida"},
        500: {"description": "Error de persistencia local"},
        503: {"description": "No fue posible verificar la reserva en MS3"},
    },
)
def aplicar_disponibilidad(
    body: DisponibilidadRepuestosSolicitud,
    orden_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    principal: PrincipalAutenticado = Depends(obtener_principal_actual),
    token: str = Depends(obtener_token_bearer),
    verificador: VerificadorDisponibilidadRepuestos = Depends(
        obtener_verificador_disponibilidad_repuestos
    ),
) -> AplicacionDisponibilidadRepuestosRespuesta:
    try:
        return aplicar_disponibilidad_repuestos(
            db,
            orden_id=orden_id,
            clave_operacion=body.clave_operacion,
            principal=principal,
            token=token,
            verificador=verificador,
        )
    except (OrdenNoEncontradaError, DisponibilidadRepuestosNoVisibleError) as exc:
        raise HTTPException(404, "Orden o reserva de repuestos no encontrada") from exc
    except OrdenEstadoNoAutorizadoError as exc:
        raise HTTPException(403, str(exc)) from exc
    except (
        OrdenTransicionNoPermitidaError,
        DisponibilidadRepuestosNoAplicableError,
    ) as exc:
        raise HTTPException(409, str(exc)) from exc
    except ServicioPresupuestosNoDisponibleError as exc:
        raise HTTPException(503, "No fue posible verificar la reserva en MS3") from exc
    except PersistenciaOrdenError as exc:
        raise HTTPException(500, "No fue posible iniciar la reparación") from exc
