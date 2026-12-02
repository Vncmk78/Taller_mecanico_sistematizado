"""Valida el ingreso y conserva el tratamiento uniforme de cuentas desconocidas."""
from collections.abc import Callable
from datetime import datetime

from services.ms1_auth.application.ports.intentos_acceso import RegistroIntentos
from services.ms1_auth.domain.entities.cuenta import CredencialesCuenta
from services.ms1_auth.domain.rules.autenticacion import (
    CredencialesInvalidasError, CuentaBloqueadaError, segundos_de_bloqueo,
)


def validar_ingreso(
    cuenta: CredencialesCuenta | None, contrasena: str, *, ahora: datetime,
    verificar: Callable[[str, str], bool], hash_alternativo: str,
    intentos: RegistroIntentos,
) -> None:
    if cuenta is None:
        verificar(contrasena, hash_alternativo)
    else:
        restante = segundos_de_bloqueo(cuenta.bloqueada_hasta, ahora)
        if restante:
            raise CuentaBloqueadaError(restante)
        if cuenta.activa and verificar(contrasena, cuenta.contrasena_hash):
            intentos.reiniciar()
            return

    intentos.registrar_fallo()
    raise CredencialesInvalidasError("Correo o contraseña incorrectos")
