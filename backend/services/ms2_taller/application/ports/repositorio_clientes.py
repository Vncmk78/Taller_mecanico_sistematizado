"""Acceso al perfil local asociado con una identidad verificada."""

from contextlib import AbstractContextManager
from typing import Protocol


class ClienteDuplicadoError(Exception):
    """Ya existe un perfil local para el usuario."""


class PersistenciaClienteError(Exception):
    """La operación de persistencia del perfil no pudo completarse."""


class PerfilClienteConflictoError(Exception):
    """El perfil ya existe con un teléfono distinto al recibido."""


class PerfilCliente(Protocol):
    @property
    def telefono(self) -> str | None: ...


class RepositorioClientes[Cliente: PerfilCliente](Protocol):
    def buscar(self, usuario_id: int) -> Cliente | None: ...
    def alta(self) -> AbstractContextManager: ...
    def agregar(self, usuario_id: int, telefono: str | None) -> Cliente: ...
