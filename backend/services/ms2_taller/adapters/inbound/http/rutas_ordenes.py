"""Monta los adaptadores HTTP de órdenes en el orden de rutas publicado."""
from fastapi import APIRouter

from services.ms2_taller.adapters.inbound.http.ordenes import (
    capacidad,
    confirmaciones_ms3,
    registro,
    consultas,
    bitacora,
    estado,
    salidas,
    asignacion,
    cancelaciones,
)

router_ordenes = APIRouter(tags=["órdenes"])
router_ordenes.include_router(capacidad.router, prefix="/ordenes")
router_ordenes.include_router(confirmaciones_ms3.router, prefix="/ordenes")
router_ordenes.include_router(registro.router, prefix="/ordenes")
router_ordenes.include_router(consultas.router, prefix="/ordenes")
router_ordenes.include_router(bitacora.router, prefix="/ordenes")
router_ordenes.include_router(estado.router, prefix="/ordenes")
router_ordenes.include_router(salidas.router, prefix="/ordenes")
router_ordenes.include_router(asignacion.router, prefix="/ordenes")
router_ordenes.include_router(cancelaciones.router, prefix="/ordenes")
