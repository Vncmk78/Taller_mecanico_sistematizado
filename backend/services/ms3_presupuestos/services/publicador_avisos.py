"""Compone el publicador de avisos de MS3 y ejecuta su ciclo."""

import asyncio
import logging

import httpx

from services.ms3_presupuestos.adapters.outbound.integrations.publicacion_avisos_http import entregar
from services.ms3_presupuestos.adapters.outbound.persistence import publicacion_avisos_sql as sql
from services.ms3_presupuestos.application.use_cases.notificaciones.publicar_aviso import publicar
from services.ms3_presupuestos.infrastructure.config import settings
from services.ms3_presupuestos.infrastructure.database import SessionLocal

logger = logging.getLogger(__name__)


async def publicar_siguiente(cliente: httpx.AsyncClient) -> bool:
    if settings.EVENT_SHARED_SECRET is None:
        return False
    return await publicar(
        lambda: asyncio.to_thread(sql.reclamar, SessionLocal),
        lambda evento: entregar(cliente, evento),
        lambda evento, fallo, espera: asyncio.to_thread(sql.confirmar, SessionLocal, evento, fallo, espera),
    )


async def ejecutar_worker():
    if settings.EVENT_SHARED_SECRET is None:
        return
    async with httpx.AsyncClient(timeout=settings.EVENT_TIMEOUT_SECONDS) as cliente:
        while True:
            try:
                hubo = await publicar_siguiente(cliente)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.error("No se pudo procesar la outbox de avisos de MS3")
                hubo = False
            if not hubo:
                await asyncio.sleep(settings.EVENT_POLL_SECONDS)
