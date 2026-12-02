"""Contrato del alta pública, incluida la cola transaccional de bienvenida."""
from contextlib import AbstractContextManager
from typing import Protocol, TypeVar

from shared.domain.identidad import NombreRol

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


class UsuarioNoEncontradoError(Exception):
    """El usuario objetivo no existe en MS1."""


class UsuarioSinRolesError(Exception):
    """La cuenta es correcta, pero no tiene ningún rol asignado."""


class AdministracionRoles[Cuenta](Protocol):
    def operacion(self, accion: str) -> AbstractContextManager: ...
    def cargar(self, usuario_id: int) -> None: ...
    def rol_configurado(self, rol: NombreRol) -> int | None: ...
    def roles_asignados(self) -> set[int]: ...
    def rol_asignado(self, rol: NombreRol) -> int | None: ...
    def asignar(self, rol_id: int, administrador_id: int) -> None: ...
    def retirar(self, rol_id: int, administrador_id: int) -> None: ...
    def confirmar(self) -> None: ...
    def recargar(self, usuario_id: int) -> Cuenta: ...
