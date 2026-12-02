"""Compone el registro transaccional de avisos de MS3."""

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import Repuesto
from services.ms3_presupuestos.adapters.outbound.persistence.registro_avisos_sql import (
    registrar_hecho as registrar_hecho,
)


def registrar_alerta(uow: UnidadDeTrabajo, repuesto: Repuesto, umbral: int) -> None:
    registrar_hecho(
        uow,
        "stock.alerta",
        repuesto_id=repuesto.repuesto_id,
        nombre=repuesto.nombre,
        stock=repuesto.stock,
        umbral=umbral,
    )
