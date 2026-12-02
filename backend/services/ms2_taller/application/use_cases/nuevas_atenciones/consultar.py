"""Alcance de las consultas de nuevas atenciones."""

from services.ms2_taller.domain.rules.nuevas_atenciones import NuevaAtencionNoAutorizadaError
from shared.domain.identidad import NombreRol, PrincipalAutenticado


def filtro_cliente(principal: PrincipalAutenticado) -> int | None:
    if NombreRol.ADMINISTRADOR in principal.roles:
        return None
    if NombreRol.CLIENTE in principal.roles:
        return principal.usuario_id
    raise NuevaAtencionNoAutorizadaError("Se requiere rol Cliente o Administrador")
