"""Reclamación y cambios de estado de la outbox de MS2."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.evento_outbox import EventoOutbox
from services.ms2_taller.application.ports.publicacion_eventos import EventoReclamado


def reclamar_evento(abrir_sesion: Callable[[], Session], lease: float) -> EventoReclamado | None:
    """Reclama una fila con lock y lease antes de salir a la red."""

    ahora = datetime.now(timezone.utc)
    with abrir_sesion() as db:
        evento = db.scalar(
            select(EventoOutbox)
            .where(
                EventoOutbox.publicado_en.is_(None),
                EventoOutbox.proxima_tentativa_en <= ahora,
            )
            .order_by(EventoOutbox.proxima_tentativa_en, EventoOutbox.outbox_id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if evento is None:
            db.rollback()
            return None
        evento.intentos += 1
        # Lease superior al timeout HTTP para tolerar la caída del worker en vuelo.
        evento.proxima_tentativa_en = ahora + timedelta(
            seconds=lease
        )
        reclamado = EventoReclamado(
            outbox_id=evento.outbox_id,
            evento_id=str(evento.evento_id),
            payload=dict(evento.payload),
            intentos=evento.intentos,
        )
        db.commit()
        return reclamado


def marcar_publicado(abrir_sesion: Callable[[], Session], outbox_id: int) -> None:
    with abrir_sesion() as db:
        evento = db.get(EventoOutbox, outbox_id)
        if evento is None or evento.publicado_en is not None:
            return
        evento.publicado_en = datetime.now(timezone.utc)
        evento.ultimo_error = None
        db.commit()


def programar_reintento(abrir_sesion: Callable[[], Session], evento: EventoReclamado, error: str, espera: int) -> None:
    with abrir_sesion() as db:
        fila = db.get(EventoOutbox, evento.outbox_id)
        if fila is None or fila.publicado_en is not None:
            return
        fila.ultimo_error = error[:300]
        fila.proxima_tentativa_en = datetime.now(timezone.utc) + timedelta(
            seconds=espera
        )
        db.commit()
