"""Disponibilidad de unidades para una orden bajo las reservas vigentes."""
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from math import ceil


def unidades(cantidad: Decimal | int) -> int:
    return ceil(Decimal(cantidad))


@dataclass(frozen=True)
class Existencia:
    repuesto_id: int
    nombre: str
    proveedor_nombre: str
    stock: int


@dataclass(frozen=True)
class Disponibilidad:
    repuesto_id: int
    nombre: str
    proveedor_nombre: str
    requerido: int
    stock: int
    reservado_para_orden: int
    comprometido_otras_ordenes: int
    disponible: int
    alcanza: bool
    faltan: int


def evaluar_existencia(
    existencia: Existencia, requerido: int, orden_id: int | None, compromisos: Mapping[int, int],
) -> Disponibilidad:
    propio = compromisos.get(orden_id, 0) if orden_id is not None else 0
    de_otras = sum(compromisos.values()) - propio
    disponible = existencia.stock - de_otras
    return Disponibilidad(
        repuesto_id=existencia.repuesto_id, nombre=existencia.nombre,
        proveedor_nombre=existencia.proveedor_nombre, stock=existencia.stock,
        requerido=requerido, reservado_para_orden=propio, comprometido_otras_ordenes=de_otras,
        disponible=disponible, alcanza=requerido <= disponible, faltan=max(0, requerido-disponible),
    )


def cantidades_por_repuesto(partidas: Iterable[tuple[int, Decimal]]) -> dict[int, Decimal]:
    cantidades: dict[int, Decimal] = defaultdict(Decimal)
    for repuesto_id, cantidad in partidas:
        cantidades[repuesto_id] += cantidad
    return dict(cantidades)


def acumular_requeridos(partidas: Iterable[tuple[int, int]]) -> dict[int, int]:
    cantidades: dict[int, int] = defaultdict(int)
    for repuesto_id, cantidad in partidas:
        cantidades[repuesto_id] += cantidad
    return dict(cantidades)
