"""Persistencia de los intentos de acceso asociados a una sesión SQL."""
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models.usuario import Usuario
from services.ms1_auth.domain.rules.autenticacion import segundos_de_bloqueo
from services.ms1_auth.infrastructure.config import settings
from services.ms1_auth.application.ports.intentos_acceso import PersistenciaAutenticacionError


class IntentosAccesoSQL:
    def __init__(self, db: Session, usuario: Usuario | None):
        self.db = db
        self.usuario = usuario

    def registrar_fallo(self) -> None:
        _registrar_intento_fallido(self.db, self.usuario)

    def reiniciar(self) -> None:
        assert self.usuario is not None
        _reiniciar_intentos(self.db, self.usuario)


def _registrar_intento_fallido(db: Session, usuario: Usuario | None) -> None:
    """Suma un fallo a la cuenta y la bloquea al superar el umbral.

    Se persiste de inmediato: el router responde 401 y la sesión se cierra, así
    que el contador debe quedar guardado antes de propagar el error. Cuando un
    bloqueo anterior ya venció, el contador arranca de nuevo para que el usuario
    vuelva a disponer de todos sus intentos.

    Si el correo no existe, no se crea ni modifica ninguna cuenta, pero la
    operación persiste para mantener el comportamiento del camino de error.
    """

    if usuario is None:
        # El correo no existe: no hay cuenta a la que contar el fallo.
        # Asegurar transacción limpia sin escrituras.
        try:
            db.rollback()
        except SQLAlchemyError:
            pass
        return

    if usuario.bloqueado_hasta is not None and segundos_de_bloqueo(usuario.bloqueado_hasta, datetime.now(timezone.utc)) == 0:
        usuario.bloqueado_hasta = None
        usuario.intentos_fallidos = 0

    usuario.intentos_fallidos += 1
    if usuario.intentos_fallidos >= settings.LOGIN_MAX_INTENTOS:
        usuario.bloqueado_hasta = datetime.now(timezone.utc) + timedelta(
            minutes=settings.LOGIN_BLOQUEO_MINUTOS
        )

    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaAutenticacionError(
            "No fue posible registrar el intento fallido"
        ) from exc


def _reiniciar_intentos(db: Session, usuario: Usuario) -> None:
    """Limpia el contador y el bloqueo tras un ingreso correcto."""

    if usuario.intentos_fallidos == 0 and usuario.bloqueado_hasta is None:
        return

    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaAutenticacionError(
            "No fue posible reiniciar los intentos fallidos"
        ) from exc
