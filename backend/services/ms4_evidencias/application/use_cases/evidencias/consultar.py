"""Consulta evidencias aplicando el alcance de la orden y la visibilidad del archivo."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from services.ms4_evidencias.domain.entities.evidencia import EstadoEvidencia
from services.ms4_evidencias.domain.rules.permisos import es_administrador, es_vista_cliente
from shared.domain.identidad import PrincipalAutenticado


class EvidenciaNoEncontrada(Exception):
    """No existe o queda fuera del alcance de la sesión."""


class MetadatoEvidencia(Protocol):
    @property
    def evidencia_id(self) -> UUID: ...
    @property
    def orden_id(self) -> int: ...
    @property
    def eliminada_en(self) -> datetime | None: ...
    @property
    def estado(self) -> str: ...
    @property
    def visible_cliente(self) -> bool: ...
    @property
    def clave_objeto(self) -> str: ...
    @property
    def content_type(self) -> str: ...
    @property
    def nombre_original(self) -> str: ...


def es_visible_para(evidencia: MetadatoEvidencia, *, vista_cliente: bool, es_admin: bool) -> bool:
    if es_admin:
        return True
    if evidencia.eliminada_en is not None:
        return False
    return not vista_cliente or (
        evidencia.visible_cliente and evidencia.estado == EstadoEvidencia.CONFIRMADA
    )


def listar[Metadato](
    orden_id: int, principal: PrincipalAutenticado, exigir_visibilidad: Callable[[int], object],
    consultar: Callable[[bool, bool], tuple[list[Metadato], int]],
) -> tuple[list[Metadato], int]:
    exigir_visibilidad(orden_id)
    return consultar(es_vista_cliente(principal), es_administrador(principal))


def detalle[Metadato: MetadatoEvidencia](
    evidencia_id: UUID, principal: PrincipalAutenticado,
    buscar: Callable[[UUID], Metadato | None], exigir_visibilidad: Callable[[int], object],
) -> Metadato:
    evidencia = buscar(evidencia_id)
    if evidencia is None:
        raise EvidenciaNoEncontrada("Evidencia no encontrada")
    admin = es_administrador(principal)
    if not admin:
        exigir_visibilidad(evidencia.orden_id)
    if not es_visible_para(evidencia, vista_cliente=es_vista_cliente(principal), es_admin=admin):
        raise EvidenciaNoEncontrada("Evidencia no encontrada")
    return evidencia


def descarga[Metadato: MetadatoEvidencia](
    evidencia_id: UUID, principal: PrincipalAutenticado,
    buscar: Callable[[UUID], Metadato | None], exigir_visibilidad: Callable[[int], object],
    firmar: Callable[[str, str, str], str],
) -> tuple[Metadato, str]:
    evidencia = detalle(evidencia_id, principal, buscar, exigir_visibilidad)
    return evidencia, firmar(evidencia.clave_objeto, evidencia.content_type, evidencia.nombre_original)
