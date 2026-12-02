"""Modifica roles existentes y conserva la lectura posterior al commit."""

from collections.abc import Iterable

from services.ms1_auth.application.ports.repositorio_usuarios import (
    AdministracionRoles, ConfiguracionRolesError, UsuarioSinRolesError,
)
from shared.domain.identidad import NombreRol


def asignar[Usuario](
    registro: AdministracionRoles[Usuario], usuario_id: int, rol: NombreRol, administrador_id: int,
) -> Usuario:
    with registro.operacion("asignar"):
        registro.cargar(usuario_id)
        rol_id = registro.rol_configurado(rol)
        if rol_id is None:
            raise ConfiguracionRolesError("El rol no está configurado")
        if rol_id not in registro.roles_asignados():
            registro.asignar(rol_id, administrador_id)
            registro.confirmar()
        return registro.recargar(usuario_id)


def retirar[Usuario](
    registro: AdministracionRoles[Usuario], usuario_id: int, rol: NombreRol, administrador_id: int,
) -> Usuario:
    with registro.operacion("retirar"):
        registro.cargar(usuario_id)
        rol_id = registro.rol_asignado(rol)
        if rol_id is not None:
            registro.retirar(rol_id, administrador_id)
            registro.confirmar()
        return registro.recargar(usuario_id)


def roles_validos(nombres: Iterable[str]) -> frozenset[NombreRol]:
    try:
        roles = frozenset(NombreRol(nombre) for nombre in nombres)
    except ValueError as exc:
        raise ConfiguracionRolesError("El usuario posee un rol desconocido") from exc
    if not roles:
        raise UsuarioSinRolesError("El usuario no posee roles")
    return roles
