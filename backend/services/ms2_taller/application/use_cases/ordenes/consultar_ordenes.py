"""Consulta de órdenes e historial con alcance por rol y titularidad."""
from dataclasses import dataclass
from typing import Protocol, TypeVar

from services.ms2_taller.application.use_cases.ordenes.errores import (
    OrdenNoEncontradaError,
    VehiculoNoEncontradoError,
)
from shared.domain.identidad import NombreRol, PrincipalAutenticado


@dataclass(frozen=True)
class AlcanceOrdenes:
    administrador: bool
    cliente_usuario_id: int | None
    mecanico_usuario_id: int | None


OrdenLeida = TypeVar("OrdenLeida")
HistorialLeido = TypeVar("HistorialLeido")


class ConsultasOrdenes(Protocol[OrdenLeida, HistorialLeido]):
    def listar(
        self, alcance: AlcanceOrdenes, *, limite: int | None, desde: int,
    ) -> tuple[list[OrdenLeida], int]: ...

    def vehiculo_visible(self, alcance: AlcanceOrdenes, vehiculo_id: int) -> bool: ...

    def listar_por_vehiculo(
        self, alcance: AlcanceOrdenes, vehiculo_id: int, *, limit: int, offset: int,
    ) -> tuple[list[OrdenLeida], int]: ...

    def buscar(self, alcance: AlcanceOrdenes, orden_id: int) -> OrdenLeida | None: ...

    def listar_historial(
        self, orden_id: int, *, limite: int | None, desde: int,
    ) -> tuple[list[HistorialLeido], int]: ...


def _alcance(principal: PrincipalAutenticado) -> AlcanceOrdenes:
    return AlcanceOrdenes(
        administrador=NombreRol.ADMINISTRADOR in principal.roles,
        cliente_usuario_id=principal.usuario_id if NombreRol.CLIENTE in principal.roles else None,
        mecanico_usuario_id=principal.usuario_id if NombreRol.MECANICO in principal.roles else None,
    )


def listar_ordenes(
    consultas: ConsultasOrdenes[OrdenLeida, HistorialLeido],
    principal: PrincipalAutenticado,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[OrdenLeida], int]:
    return consultas.listar(_alcance(principal), limite=limite, desde=desde)


def listar_historial_ordenes_vehiculo(
    consultas: ConsultasOrdenes[OrdenLeida, HistorialLeido],
    principal: PrincipalAutenticado,
    vehiculo_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[OrdenLeida], int]:
    alcance = _alcance(principal)
    if not consultas.vehiculo_visible(alcance, vehiculo_id):
        raise VehiculoNoEncontradoError("Vehículo no encontrado")
    return consultas.listar_por_vehiculo(alcance, vehiculo_id, limit=limit, offset=offset)


def obtener_orden_visible(
    consultas: ConsultasOrdenes[OrdenLeida, HistorialLeido],
    principal: PrincipalAutenticado,
    orden_id: int,
) -> OrdenLeida:
    orden = consultas.buscar(_alcance(principal), orden_id)
    if orden is None:
        raise OrdenNoEncontradaError("Orden no encontrada")
    return orden


def obtener_historial_orden(
    consultas: ConsultasOrdenes[OrdenLeida, HistorialLeido],
    principal: PrincipalAutenticado,
    orden_id: int,
    *,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[HistorialLeido], int]:
    obtener_orden_visible(consultas, principal, orden_id)
    return consultas.listar_historial(orden_id, limite=limite, desde=desde)
