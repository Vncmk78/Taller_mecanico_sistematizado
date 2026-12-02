"""Crea una cuenta cliente y la bienvenida en la misma unidad de trabajo."""
from collections.abc import Callable
from typing import TypeVar

from services.ms1_auth.application.ports.repositorio_usuarios import (
    AltaUsuarios, ConfiguracionRolesError, CorreoRegistradoError,
)

Usuario = TypeVar("Usuario")


def registrar_usuario(
    repositorio: AltaUsuarios[Usuario], proteger_contrasena: Callable[[str], str],
    *, correo: str, contrasena: str, nombre: str,
) -> Usuario:
    correo = correo.strip().lower()
    with repositorio.transaccion():
        if repositorio.existe_correo(correo):
            raise CorreoRegistradoError("El correo ya está registrado")
        rol = repositorio.rol_cliente()
        if rol is None:
            raise ConfiguracionRolesError("El rol cliente no está configurado")
        return repositorio.crear_cliente(correo, nombre, proteger_contrasena(contrasena), rol)
