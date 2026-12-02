"""Contrato del alta pública, incluida la cola transaccional de bienvenida."""
from contextlib import AbstractContextManager
from typing import Protocol, TypeVar

Usuario = TypeVar("Usuario", covariant=True)


class CorreoRegistradoError(Exception):
    """El correo ya pertenece a una cuenta."""


class ConfiguracionRolesError(Exception):
    """Los roles oficiales todavía no están disponibles en la base de MS1."""


class AltaUsuarios(Protocol[Usuario]):
    def transaccion(self) -> AbstractContextManager[None]: ...
    def existe_correo(self, correo: str) -> bool: ...
    def rol_cliente(self) -> int | None: ...
    def crear_cliente(
        self, correo: str, nombre: str, contrasena_hash: str, rol_id: int,
    ) -> Usuario: ...
