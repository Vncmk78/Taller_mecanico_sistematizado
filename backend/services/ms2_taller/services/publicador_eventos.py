"""Compone los adaptadores del publicador y ejecuta el ciclo de MS2."""

import asyncio
import logging

import httpx

from services.ms2_taller.adapters.outbound.integrations.publicacion_eventos_http import entregar
from services.ms2_taller.adapters.outbound.persistence import publicacion_eventos_sql as sql
from services.ms2_taller.application.ports.publicacion_eventos import EventoReclamado
from services.ms2_taller.application.use_cases.ordenes.publicar_evento import publicar, segundos_espera_reintento
from services.ms2_taller.infrastructure.config import settings
from services.ms2_taller.infrastructure.database import SessionLocal

logger = logging.getLogger(__name__)


def _reclamar_evento() -> EventoReclamado | None:
    return sql.reclamar_evento(SessionLocal, settings.EVENT_TIMEOUT_SECONDS + 30)


def _marcar_publicado(outbox_id: int) -> None:
    sql.marcar_publicado(SessionLocal, outbox_id)


def _programar_reintento(evento: EventoReclamado, error: str) -> None:
    espera = segundos_espera_reintento(evento.intentos, settings.EVENT_RETRY_MAX_SECONDS)
    sql.programar_reintento(SessionLocal, evento, error, espera)


async def publicar_siguiente_evento(cliente_http: httpx.AsyncClient) -> bool:
    if settings.EVENT_SHARED_SECRET is None:
        return False

    async def reintentar(evento: EventoReclamado, error: str) -> None:
        await asyncio.to_thread(_programar_reintento, evento, error)
        logger.warning(
            "No se pudo publicar evento MS2 %s; reintento %s programado",
            evento.evento_id,
            evento.intentos,
        )

    return await publicar(
        lambda: asyncio.to_thread(_reclamar_evento),
        lambda evento: entregar(cliente_http, evento),
        lambda outbox_id: asyncio.to_thread(_marcar_publicado, outbox_id),
        reintentar,
    )


async def ejecutar_worker_eventos() -> None:
    """Consulta la outbox periódicamente hasta que se detenga MS2."""

    if settings.EVENT_SHARED_SECRET is None:
        logger.warning("Worker de eventos detenido: falta MS2_EVENT_SHARED_SECRET")
        return
    async with httpx.AsyncClient(timeout=settings.EVENT_TIMEOUT_SECONDS) as cliente:
        while True:
            try:
                encontro_evento = await publicar_siguiente_evento(cliente)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error al procesar la outbox de eventos de MS2")
                encontro_evento = False
            if not encontro_evento:
                await asyncio.sleep(settings.EVENT_POLL_SECONDS)
