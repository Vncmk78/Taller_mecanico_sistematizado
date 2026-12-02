"""Lecturas agregadas de historial, abastecimiento, consumo y reservas."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    HistorialProveedorRepuesto, MovimientoInventario, Proveedor, Repuesto,
)


@dataclass(frozen=True)
class DatosTrazabilidadRepuesto:
    repuesto: Repuesto
    historial: list[HistorialProveedorRepuesto]
    ingresos: list[tuple[int, int, int, datetime, datetime]]
    proveedores: dict[int, Proveedor]
    consumido: dict[int, int]
    reservado: dict[int, int]


@dataclass(frozen=True)
class DatosTrazabilidadProveedor:
    proveedor: Proveedor
    unidades: dict[int, int]
    repuestos: list[Repuesto]


def consultar_repuesto(uow: UnidadDeTrabajo, repuesto_id: int) -> DatosTrazabilidadRepuesto:
    repuesto = uow.repuestos.obtener_o_error(repuesto_id)
    sesion = uow.sesion

    historial = sesion.scalars(
        select(HistorialProveedorRepuesto)
        .where(HistorialProveedorRepuesto.repuesto_id == repuesto_id)
        .order_by(HistorialProveedorRepuesto.fecha_hora, HistorialProveedorRepuesto.historial_id)
    ).all()

    ingresos = sesion.execute(
        select(MovimientoInventario.proveedor_id, func.count(), func.sum(MovimientoInventario.cantidad),
               func.min(MovimientoInventario.fecha_hora), func.max(MovimientoInventario.fecha_hora))
        .where(MovimientoInventario.repuesto_id == repuesto_id,
               MovimientoInventario.tipo == "ingreso")
        .group_by(MovimientoInventario.proveedor_id)
    ).all()
    proveedores = {p.proveedor_id: p for p in sesion.scalars(
        select(Proveedor).where(Proveedor.proveedor_id.in_([f[0] for f in ingresos])))}

    consumido = dict(sesion.execute(
        select(MovimientoInventario.orden_id, func.sum(MovimientoInventario.cantidad))
        .where(MovimientoInventario.repuesto_id == repuesto_id,
               MovimientoInventario.tipo == "consumo")
        .group_by(MovimientoInventario.orden_id)
    ).all())
    reservado = uow.movimientos.comprometido_por_orden(repuesto_id)
    return DatosTrazabilidadRepuesto(repuesto, historial, ingresos, proveedores, consumido, reservado)


def consultar_proveedor(uow: UnidadDeTrabajo, proveedor_id: int) -> DatosTrazabilidadProveedor:
    proveedor = uow.proveedores.obtener_o_error(proveedor_id)
    sesion = uow.sesion

    unidades = dict(sesion.execute(
        select(MovimientoInventario.repuesto_id, func.sum(MovimientoInventario.cantidad))
        .where(MovimientoInventario.proveedor_id == proveedor_id)
        .group_by(MovimientoInventario.repuesto_id)
    ).all())
    en_historial = select(HistorialProveedorRepuesto.repuesto_id).where(or_(
        HistorialProveedorRepuesto.proveedor_nuevo_id == proveedor_id,
        HistorialProveedorRepuesto.proveedor_anterior_id == proveedor_id))
    repuestos = sesion.scalars(
        select(Repuesto).where(or_(Repuesto.proveedor_id == proveedor_id,
                                   Repuesto.repuesto_id.in_(en_historial),
                                   Repuesto.repuesto_id.in_(list(unidades))))
        .order_by(func.lower(Repuesto.nombre), Repuesto.repuesto_id)
    ).all()

    return DatosTrazabilidadProveedor(proveedor, unidades, repuestos)
