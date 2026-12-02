"""Selecciona el alcance de consulta sobre los vehículos según la identidad."""

from collections.abc import Callable

from shared.domain.identidad import NombreRol, PrincipalAutenticado


class ConsultaVehiculosNoAutorizada(Exception):
    """El rol no tiene acceso al listado solicitado."""


def listar[Vehiculo](
    principal: PrincipalAutenticado, taller: Callable[[], tuple[list[Vehiculo], int]],
    propios: Callable[[], tuple[list[Vehiculo], int]],
) -> tuple[list[Vehiculo], int]:
    if NombreRol.ADMINISTRADOR in principal.roles:
        return taller()
    if NombreRol.CLIENTE in principal.roles:
        return propios()
    raise ConsultaVehiculosNoAutorizada("Se requiere rol Cliente o Administrador")


def listar_asignados[Vehiculo](
    principal: PrincipalAutenticado, asignados: Callable[[int], tuple[list[Vehiculo], int]],
) -> tuple[list[Vehiculo], int]:
    if NombreRol.MECANICO not in principal.roles:
        raise ConsultaVehiculosNoAutorizada("Se requiere rol Mecánico")
    return asignados(principal.usuario_id)


def detalle[Vehiculo](
    principal: PrincipalAutenticado, taller: Callable[[], Vehiculo],
    propio: Callable[[], Vehiculo], asignado: Callable[[int], Vehiculo],
) -> Vehiculo:
    if NombreRol.ADMINISTRADOR in principal.roles:
        return taller()
    if NombreRol.CLIENTE in principal.roles:
        return propio()
    return asignado(principal.usuario_id)
