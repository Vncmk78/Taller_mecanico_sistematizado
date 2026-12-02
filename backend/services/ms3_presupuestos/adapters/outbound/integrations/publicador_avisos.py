"""Entrega y validación del recibo de avisos de MS3 en MS1."""

import httpx

from services.ms3_presupuestos.application.ports.publicacion_avisos import AvisoReclamado, FalloPublicacionAviso
from services.ms3_presupuestos.infrastructure.config import settings
from shared.direccion_notificaciones import cabeceras_notificaciones


async def entregar(cliente: httpx.AsyncClient, evento: AvisoReclamado) -> None:
    try:
        r = await cliente.post(
            settings.MS1_URL.rstrip("/") + "/interno/eventos/ms3/aviso",
            json=evento.payload,
            headers=cabeceras_notificaciones(
                settings.MS1_URL, 1, settings.EVENT_SHARED_SECRET.get_secret_value()
            ),
        )
        r.raise_for_status()
        recibo = r.json()
        if not isinstance(recibo, dict) or recibo.get("evento_id") != evento.evento_id:
            raise ValueError("Recibo de otro evento")
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise FalloPublicacionAviso(type(exc).__name__) from exc
