"""Compone los casos de canales y el worker con sus adaptadores."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.canales_sql import EncoladoCanalesSQL, RegistroDispositivoSQL
from services.ms1_auth.adapters.outbound.persistence.models.entrega_notificacion import DispositivoPush
from services.ms1_auth.adapters.outbound.persistence.models.notificacion import Notificacion
from services.ms1_auth.application.use_cases.notificaciones.dispositivos import desactivar, registrar
from services.ms1_auth.application.use_cases.notificaciones.encolar_canales import encolar
from services.ms1_auth.infrastructure.database import SessionLocal


def encolar_canales(db: Session, aviso: Notificacion, *, solo_correo: bool = False) -> None:
    """Las entregas se guardan junto con el aviso en la transacción del consumidor."""
    registro = EncoladoCanalesSQL(db, aviso)
    encolar(registro, aviso.evento_id, aviso.tipo, solo_correo=solo_correo)


def registrar_dispositivo(
    db: Session, usuario_id: int, token: str, plataforma: str,
) -> tuple[DispositivoPush, bool]:
    return registrar(
        RegistroDispositivoSQL(db), usuario_id, token, plataforma,
        lambda: datetime.now(timezone.utc),
    )


def desactivar_dispositivo(db: Session, usuario_id: int, dispositivo_id: UUID) -> None:
    desactivar(RegistroDispositivoSQL(db), usuario_id, dispositivo_id)


def procesar_siguiente() -> bool:
    from services.ms1_auth.adapters.outbound.integrations.proveedores_notificaciones import ProveedorCanales
    from services.ms1_auth.adapters.outbound.persistence.cola_notificaciones_sql import ColaEntregasSQL
    from services.ms1_auth.application.use_cases.notificaciones.procesar_entregas import (
        procesar_siguiente as procesar_entrega,
    )

    return procesar_entrega(ColaEntregasSQL(SessionLocal), ProveedorCanales())
