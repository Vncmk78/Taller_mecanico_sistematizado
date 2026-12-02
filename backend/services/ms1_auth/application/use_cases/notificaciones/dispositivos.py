"""Alta idempotente, reasignación y baja de un dispositivo de notificaciones."""

import hashlib
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from services.ms1_auth.application.ports.canales_notificacion import (
    RecursoDeNotificacionNoEncontrado, RegistroDispositivo,
)


def registrar[Dispositivo](
    registro: RegistroDispositivo[Dispositivo], usuario_id: int, token: str, plataforma: str,
    ahora: Callable[[], datetime],
) -> tuple[Dispositivo, bool]:
    huella = hashlib.sha256(token.encode()).hexdigest()
    dispositivo = registro.bloquear_por_huella(huella)
    creado = dispositivo is None
    if dispositivo is None:
        dispositivo = registro.insertar(usuario_id, token, huella, plataforma)
    else:
        registro.reasignar(dispositivo, usuario_id, token, plataforma, ahora())
    registro.confirmar(dispositivo)
    return dispositivo, creado


def desactivar(registro: RegistroDispositivo, usuario_id: int, dispositivo_id: UUID) -> None:
    if not registro.desactivar_propio(usuario_id, dispositivo_id):
        raise RecursoDeNotificacionNoEncontrado("Dispositivo no encontrado")
