"""Cola persistente de canales: cada aviso lógico conserva sus propios intentos."""

from __future__ import annotations
import hashlib
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from services.ms1_auth.infrastructure.database import SessionLocal
from services.ms1_auth.adapters.outbound.persistence.models.entrega_notificacion import (
    DispositivoPush,
    EntregaNotificacion,
)
from services.ms1_auth.adapters.outbound.persistence.models.notificacion import Notificacion


def encolar_canales(db: Session, aviso: Notificacion, *, solo_correo: bool = False) -> None:
    """Sin commit: se confirma o revierte junto con el aviso en MS1."""
    db.flush()
    claves = {
        x
        for x in db.scalars(
            select(EntregaNotificacion.clave).where(
                EntregaNotificacion.notificacion_id == aviso.notificacion_id
            )
        )
    }

    def agregar(canal, dispositivo=None, estado="pendiente"):
        clave = f'{canal}:{aviso.evento_id}:{dispositivo or "ninguno"}'
        if clave not in claves:
            db.add(
                EntregaNotificacion(
                    notificacion_id=aviso.notificacion_id,
                    canal=canal,
                    dispositivo_id=dispositivo,
                    clave=clave,
                    estado=estado,
                )
            )

    agregar("correo")
    if solo_correo or aviso.tipo == "stock.alerta":
        return  # Las alertas de stock se dirigen por web y correo (§4.5).
    dispositivos = list(
        db.scalars(
            select(DispositivoPush).where(
                DispositivoPush.usuario_id == aviso.destinatario_id,
                DispositivoPush.activo.is_(True),
            )
        )
    )
    for d in dispositivos:
        agregar("push", d.dispositivo_id)
    if not dispositivos:
        agregar("push", estado="sin_dispositivo")


def registrar_dispositivo(
    db: Session, usuario_id: int, token: str, plataforma: str
) -> tuple[DispositivoPush, bool]:
    clave = hashlib.sha256(token.encode()).hexdigest()
    d = db.scalar(
        select(DispositivoPush).where(DispositivoPush.token_hash == clave).with_for_update()
    )
    creado = d is None
    if d is None:
        d = DispositivoPush(
            usuario_id=usuario_id, token=token, token_hash=clave, plataforma=plataforma
        )
        db.add(d)
    else:
        d.usuario_id = usuario_id
        d.token = token
        d.plataforma = plataforma
        d.activo = True
        d.actualizado_en = datetime.now(timezone.utc)
    db.commit()
    db.refresh(d)
    return d, creado


def procesar_siguiente() -> bool:
    from services.ms1_auth.adapters.outbound.integrations.proveedores_notificaciones import ProveedorCanales
    from services.ms1_auth.adapters.outbound.persistence.cola_notificaciones_sql import ColaEntregasSQL
    from services.ms1_auth.application.use_cases.notificaciones.procesar_entregas import (
        procesar_siguiente as procesar_entrega,
    )

    return procesar_entrega(ColaEntregasSQL(SessionLocal), ProveedorCanales())
