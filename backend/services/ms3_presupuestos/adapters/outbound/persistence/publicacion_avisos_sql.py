"""Lease y confirmación condicionada al intento vigente en MS3."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.ms3_presupuestos.adapters.outbound.persistence.models.evento_aviso_outbox import EventoAvisoOutbox
from services.ms3_presupuestos.application.ports.publicacion_avisos import AvisoReclamado


def reclamar(abrir_sesion: Callable[[], Session]) -> AvisoReclamado | None:
    ahora = datetime.now(timezone.utc)
    with abrir_sesion() as db:
        e = db.scalar(
            select(EventoAvisoOutbox)
            .where(
                EventoAvisoOutbox.publicado_en.is_(None),
                EventoAvisoOutbox.proxima_tentativa_en <= ahora,
            )
            .order_by(EventoAvisoOutbox.outbox_id)
            .with_for_update(skip_locked=True)
        )
        if e is None:
            return None
        e.intentos += 1
        e.proxima_tentativa_en = ahora + timedelta(seconds=90)
        aviso = AvisoReclamado(e.outbox_id, str(e.evento_id), e.payload, e.intentos)
        db.commit()
        return aviso


def confirmar(
    abrir_sesion: Callable[[], Session], aviso: AvisoReclamado, fallo: str | None, espera: int | None,
) -> None:
    with abrir_sesion() as db:
        e = db.scalar(
            select(EventoAvisoOutbox)
            .where(EventoAvisoOutbox.outbox_id == aviso.outbox_id)
            .with_for_update()
        )
        if e is None or e.publicado_en is not None or e.intentos != aviso.intentos:
            return
        if fallo is not None:
            assert espera is not None
            e.ultimo_error = fallo
            e.proxima_tentativa_en = datetime.now(timezone.utc) + timedelta(seconds=espera)
        else:
            e.publicado_en = datetime.now(timezone.utc)
            e.ultimo_error = None
        db.commit()
