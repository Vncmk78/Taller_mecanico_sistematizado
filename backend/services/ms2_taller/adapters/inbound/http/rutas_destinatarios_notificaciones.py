"""Consulta interna mínima de MS1: resuelve una referencia lógica, sin PII."""

import hmac
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session
from services.ms2_taller.infrastructure.config import settings
from services.ms2_taller.infrastructure.database import get_db
from services.ms2_taller.adapters.outbound.persistence.destinatarios_sql import consultar_destinatario
from shared.contratos_avisos import DestinatarioOrden

router = APIRouter(prefix="/interno/notificaciones", tags=["interno"])


@router.get("/ordenes/{orden_id}/destinatario", response_model=DestinatarioOrden)
def destinatario(
    orden_id: int = Path(gt=0),
    x_service_token: str | None = Header(default=None, alias="X-Service-Token"),
    db: Session = Depends(get_db),
):
    secreto = settings.NOTIFICATION_LOOKUP_SECRET
    if secreto is None:
        raise HTTPException(status_code=503, detail="Consulta interna no configurada")
    if x_service_token is None or not hmac.compare_digest(
        x_service_token, secreto.get_secret_value()
    ):
        raise HTTPException(status_code=401, detail="Credencial de servicio inválida")
    fila = consultar_destinatario(db, orden_id)
    if fila is None:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    return fila
