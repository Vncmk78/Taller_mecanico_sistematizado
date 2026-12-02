"""Recepción interna de cancelaciones confirmadas por MS2."""
from hmac import compare_digest
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, PositiveInt

from services.ms3_presupuestos.infrastructure.config import settings
from services.ms3_presupuestos.infrastructure.dependencies import obtener_unidad_de_trabajo
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.services.reservas import aplicar_cancelacion

router = APIRouter(include_in_schema=False)


class EventoCancelacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: Literal["orden.cancelada"]
    evento_id: UUID
    orden_id: PositiveInt
    actor_usuario_id: PositiveInt


@router.post("/interno/eventos/ordenes/cancelacion")
def recibir_cancelacion(
    evento: EventoCancelacion,
    token: str | None = Header(default=None, alias="X-Service-Token"),
    uow: UnidadDeTrabajo = Depends(obtener_unidad_de_trabajo),
) -> dict[str, UUID]:
    secreto = settings.MS2_CANCELACION_SECRET
    if secreto is None:
        raise HTTPException(status_code=503, detail="Recepción de cancelaciones sin configurar")
    if token is None or not compare_digest(token.encode(), secreto.get_secret_value().encode()):
        raise HTTPException(status_code=401, detail="Credencial de servicio inválida")

    aplicar_cancelacion(
        uow, evento.orden_id, evento_id=evento.evento_id, usuario_id=evento.actor_usuario_id,
    )
    return {"evento_id": evento.evento_id}
