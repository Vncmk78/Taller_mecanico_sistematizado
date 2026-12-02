"""Entrega HTTP de los eventos de orden y nueva atención de MS2."""

import httpx

from services.ms2_taller.application.ports.publicacion_eventos import EventoReclamado, FalloPublicacion
from services.ms2_taller.infrastructure.config import settings


async def entregar(cliente_http: httpx.AsyncClient, evento: EventoReclamado) -> None:
    try:
        tipo = evento.payload.get("tipo")
        if tipo == "orden.cancelada":
            base = settings.MS3_URL
            ruta = "/interno/eventos/ordenes/cancelacion"
            secreto = settings.MS3_CANCELACION_SECRET
        else:
            base = settings.MS1_URL
            ruta = {
                "orden.estado_cambiado": "/interno/eventos/ordenes/estado",
                "nueva_atencion.revisada": "/interno/eventos/nuevas-atenciones/revision",
                "nueva_atencion.solicitada": "/interno/eventos/nuevas-atenciones/solicitud",
            }.get(tipo)
            secreto = settings.EVENT_SHARED_SECRET
        if ruta is None:
            raise ValueError("Tipo de evento MS2 sin receptor configurado")
        if secreto is None:
            raise ValueError("Falta MS2_MS3_CANCELACION_SECRET")
        respuesta = await cliente_http.post(
            f"{base.rstrip('/')}{ruta}",
            json=evento.payload,
            headers={"X-Service-Token": secreto.get_secret_value()},
        )
        respuesta.raise_for_status()
        recibo = respuesta.json()
        if not isinstance(recibo, dict) or recibo.get("evento_id") != evento.evento_id:
            raise ValueError("El receptor no confirmó la misma clave de evento")
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        error = f"{type(exc).__name__}: {str(exc)[:240]}"
        raise FalloPublicacion(error) from exc
