"""Composición de la bitácora y las consultas de visibilidad de una orden."""

from collections.abc import Iterable, Mapping

from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.bitacora_sql import BitacoraSQL
from services.ms2_taller.adapters.outbound.persistence.models.bitacora_orden import BitacoraOrden
from services.ms2_taller.application.ports.repositorio_bitacora import (
    BitacoraEntradaInvalidaError, BitacoraNoAutorizadaError, BitacoraRepuestoInvalidoError,
)
from services.ms2_taller.application.use_cases.ordenes import bitacora
from services.ms2_taller.services.ordenes import obtener_orden_visible
from shared.domain.identidad import PrincipalAutenticado


def listar_bitacora_orden(
    db: Session, principal: PrincipalAutenticado, orden_id: int,
    *, limite: int | None = None, desde: int = 0,
) -> tuple[list[BitacoraOrden], int]:
    return bitacora.consultar(BitacoraSQL(db, obtener_orden_visible), principal, orden_id, limite, desde)


def registrar_entrada_bitacora(
    db: Session, *, orden_id: int, principal: PrincipalAutenticado, tipo: str, descripcion: str,
    repuestos: Iterable[Mapping[str, object]] | None = None,
) -> BitacoraOrden:
    return bitacora.registrar(
        BitacoraSQL(db, obtener_orden_visible), orden_id, principal, tipo, descripcion, repuestos,
    )
