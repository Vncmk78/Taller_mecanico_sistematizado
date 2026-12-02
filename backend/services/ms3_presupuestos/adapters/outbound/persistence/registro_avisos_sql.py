"""Guarda hechos validados para el publicador de avisos de MS3."""

from datetime import timezone
from uuid import uuid4
from pydantic import TypeAdapter
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from sqlalchemy import func, select
from shared.contratos_avisos import AvisoMS3
from services.ms3_presupuestos.adapters.outbound.persistence.models.evento_aviso_outbox import EventoAvisoOutbox

_ADAPTADOR = TypeAdapter(AvisoMS3)


def registrar_hecho(uow: UnidadDeTrabajo, tipo: str, **datos) -> None:
    ahora = uow.sesion.scalar(select(func.now()))
    if ahora.tzinfo is None:
        ahora = ahora.replace(tzinfo=timezone.utc)
    evento = _ADAPTADOR.validate_python(
        dict(evento_id=uuid4(), tipo=tipo, ocurrido_en=ahora, **datos)
    )
    uow.sesion.add(
        EventoAvisoOutbox(
            evento_id=evento.evento_id, tipo=tipo, payload=evento.model_dump(mode="json")
        )
    )

