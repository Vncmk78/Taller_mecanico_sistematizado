"""API del microservicio MS3: Presupuestos, Repuestos y Proveedores.

Estructura del servicio (Semana 4):

    main.py          app FastAPI, healthchecks y registro de routers
    config.py        variables MS3_* (base de datos y JWT)
    db.py            Base, engine, SessionLocal y get_db propios de MS3
    dependencies.py  autenticación JWT, guard por roles y unidad de trabajo
    persistencia/    repositorios, unidad de trabajo y errores de la base
    routers/         endpoints HTTP (uno por recurso)
    schemas/         contratos Pydantic de entrada/salida
    services/        reglas de negocio y transacciones
    models/          modelos ORM (MER, recuadro "BD MS3")
    alembic/         migraciones propias (0001 → 0004)

Los endpoints de negocio se agregan en routers/ y se registran en ROUTERS.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from services.ms3_presupuestos.infrastructure.config import settings
from services.ms3_presupuestos.infrastructure.database import get_db
from services.ms3_presupuestos.adapters.outbound.integrations.cliente_ms2 import (
    DecisionAplicacionPendienteError,
    EnvioPresupuestoAplicacionPendienteError,
    ServicioOrdenesNoDisponible,
)
from shared.traza_cancelacion import TrazaCancelacionMiddleware, configurar_logs
from shared.contratos_decisiones import (
    DecisionAplicacionPendiente,
    EnvioPresupuestoAplicacionPendiente,
)
from services.ms3_presupuestos.adapters.outbound.persistence import ErrorDePersistencia
from services.ms3_presupuestos.adapters.inbound.http.rutas import ROUTERS

from services.ms3_presupuestos.services.publicador_avisos import ejecutar_worker
from shared.correlacion import MiddlewareCorrelacion
from shared.correlacion import configurar_logs as configurar_logs_correlacion

@asynccontextmanager
async def lifespan(_app):
    tarea=asyncio.create_task(ejecutar_worker()) if settings.EVENT_WORKER_ENABLED else None
    try:yield
    finally:
        if tarea is not None:
            tarea.cancel()
            try:await tarea
            except asyncio.CancelledError:pass

configurar_logs()

app = FastAPI(
    lifespan=lifespan,
    title="SGTM — MS3: Presupuestos, Repuestos y Proveedores",
    version="0.1.0",
    # Swagger y ReDoc se sirven abajo con URL RELATIVA al openapi.json: una URL
    # absoluta cargaría la especificación de la Gateway en vez de la de MS3.
    docs_url=None,
    redoc_url=None,
    # Servidores para "Try it out": "." = mismo prefijo donde se sirve la
    # especificación; "/api" = vía Gateway.
    servers=[
        {"url": ".", "description": "Directo al MS3 (mismo prefijo de la especificación)"},
        {"url": "/api", "description": "A través de la API Gateway (como lo usan web y móvil)"},
    ],
    openapi_tags=[
        {"name": "health", "description": "Healthchecks del servicio (proceso y base)."},
        {"name": "presupuestos", "description": "Presupuesto único por orden: versiones, ítems, envío y decisión del cliente."},
        {"name": "repuestos", "description": "Catálogo de repuestos, stock y alerta de stock bajo."},
        {"name": "proveedores", "description": "Proveedores (distribuidores) de repuestos."},
        {"name": "inventario", "description": "Movimientos de stock (idempotentes), disponibilidad, alertas y umbral general."},
    ],
)

app.add_middleware(TrazaCancelacionMiddleware, servicio="ms3")

# Semana 10 (SCRUM-582): toma el X-Request-ID que reenvía la Gateway, lo
# devuelve en toda respuesta y deja una línea de log por petición con ese ID.
configurar_logs_correlacion()
app.add_middleware(MiddlewareCorrelacion, servicio="ms3_presupuestos")

for router in ROUTERS:
    app.include_router(router)


@app.get("/docs", include_in_schema=False)
def _swagger() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="openapi.json", title=f"{app.title} — Swagger")


@app.get("/redoc", include_in_schema=False)
def _redoc() -> HTMLResponse:
    return get_redoc_html(openapi_url="openapi.json", title=f"{app.title} — ReDoc")


@app.exception_handler(ErrorDePersistencia)
def _error_de_persistencia(_: Request, exc: ErrorDePersistencia) -> JSONResponse:
    """Traduce los errores de la capa de datos a HTTP (404 / 409 / 422 / 500).

    Nunca devuelve SQL ni parámetros: solo el mensaje pensado para el cliente.
    """
    contenido: dict = {"detail": exc.mensaje}
    # Rechazo por stock insuficiente: detalle de lo que falta por repuesto.
    faltantes = getattr(exc, "faltantes", None)
    if faltantes:
        contenido["faltantes"] = [f.model_dump() for f in faltantes]
    return JSONResponse(status_code=exc.codigo_http, content=contenido)


@app.exception_handler(ServicioOrdenesNoDisponible)
def _ms2_no_disponible(_: Request, __: ServicioOrdenesNoDisponible) -> JSONResponse:
    """MS2 no respondió: no se puede confirmar que la orden sea del usuario."""
    return JSONResponse(
        status_code=503,
        content={"detail": "No fue posible validar la orden con el servicio de órdenes"},
    )


@app.exception_handler(DecisionAplicacionPendienteError)
def _decision_aplicacion_pendiente(_: Request, exc: DecisionAplicacionPendienteError) -> JSONResponse:
    respuesta = DecisionAplicacionPendiente(
        detail="La decisión quedó registrada; no se pudo confirmar su aplicación en MS2. "
               "Reintente la misma decisión, sin volver a aprobar ni rechazar.",
        decision_id=exc.decision_id, orden_id=exc.orden_id,
        reintento=f"/api/presupuestos/decisiones/{exc.decision_id}/aplicacion",
        estado_ms2=exc.estado_ms2, detalle_ms2=exc.detalle_ms2,
    )
    return JSONResponse(status_code=503, content=respuesta.model_dump())


@app.exception_handler(EnvioPresupuestoAplicacionPendienteError)
def _envio_aplicacion_pendiente(
    _: Request, exc: EnvioPresupuestoAplicacionPendienteError,
) -> JSONResponse:
    respuesta = EnvioPresupuestoAplicacionPendiente(
        detail="El presupuesto quedó enviado; no se pudo confirmar su aplicación en MS2. "
               "Reintente la aplicación del envío inicial.",
        presupuesto_id=exc.presupuesto_id,
        orden_id=exc.orden_id,
        reintento=f"/api/presupuestos/{exc.presupuesto_id}/envio-inicial/aplicacion",
        estado_ms2=exc.estado_ms2,
        detalle_ms2=exc.detalle_ms2,
    )
    return JSONResponse(status_code=503, content=respuesta.model_dump())


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """El proceso está vivo."""
    return {"status": "ok", "servicio": settings.SERVICE_NAME}


@app.get("/health/db", tags=["health"])
def health_db(db: Session = Depends(get_db)) -> dict[str, str]:
    """La conexión a la base propia del servicio responde."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "servicio": settings.SERVICE_NAME, "database": "ok"}
