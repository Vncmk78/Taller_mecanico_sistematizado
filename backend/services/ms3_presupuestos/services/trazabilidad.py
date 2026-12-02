"""Trazabilidad Repuesto–Proveedor/Distribuidor (MS3, migración 0007_ms3).

Responde, para un repuesto:
- quién lo abastece hoy (y si es distribuidor oficial o genérico);
- qué proveedores lo abastecieron antes y desde cuándo (historial);
- cuántas unidades entregó cada proveedor (ingresos de stock);
- en qué órdenes se reservó o se usó.

Y para un proveedor: qué repuestos abastece o abasteció y cuántas unidades
entregó de cada uno.
"""
from __future__ import annotations

from services.ms3_presupuestos.adapters.outbound.persistence.models import Proveedor
from services.ms3_presupuestos.adapters.outbound.persistence.trazabilidad_sql import consultar_proveedor, consultar_repuesto
from services.ms3_presupuestos.application.use_cases.repuestos.consultar_trazabilidad import resumir_uso
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.inbound.http.schemas.catalogo import (
    CambioProveedor,
    IngresosPorProveedor,
    ProveedorBreve,
    RepuestoAbastecido,
    TrazabilidadProveedor,
    TrazabilidadRepuesto,
    UsoPorOrden,
)
from services.ms3_presupuestos.services import catalogo


def _breve(proveedor: Proveedor) -> ProveedorBreve:
    return ProveedorBreve(proveedor_id=proveedor.proveedor_id, nombre=proveedor.nombre,
                          tipo_distribuidor=proveedor.tipo_distribuidor)


def trazabilidad_repuesto(uow: UnidadDeTrabajo, repuesto_id: int) -> TrazabilidadRepuesto:
    datos = consultar_repuesto(uow, repuesto_id)
    repuesto = datos.repuesto
    return TrazabilidadRepuesto(
        repuesto=catalogo.a_repuesto(repuesto, catalogo.umbral_general(uow)),
        proveedor_actual=_breve(repuesto.proveedor),
        historial_proveedores=[
            CambioProveedor(
                proveedor_anterior=_breve(h.proveedor_anterior) if h.proveedor_anterior else None,
                proveedor_nuevo=_breve(h.proveedor_nuevo), fecha_hora=h.fecha_hora,
                registrado_por_id=h.registrado_por_id, observacion=h.observacion)
            for h in datos.historial
        ],
        ingresos_por_proveedor=sorted(
            (IngresosPorProveedor(proveedor=_breve(datos.proveedores[pid]), ingresos=n, unidades=int(u),
                                  primer_ingreso=primero, ultimo_ingreso=ultimo)
             for pid, n, u, primero, ultimo in datos.ingresos),
            key=lambda i: i.primer_ingreso,
        ),
        uso_por_orden=[
            UsoPorOrden.model_validate(uso, from_attributes=True)
            for uso in resumir_uso(datos.consumido, datos.reservado)
        ],
    )


def trazabilidad_proveedor(uow: UnidadDeTrabajo, proveedor_id: int) -> TrazabilidadProveedor:
    datos = consultar_proveedor(uow, proveedor_id)
    return TrazabilidadProveedor(
        proveedor=_breve(datos.proveedor),
        unidades_ingresadas=int(sum(datos.unidades.values())),
        repuestos=[RepuestoAbastecido(repuesto_id=r.repuesto_id, nombre=r.nombre,
                                      actual=r.proveedor_id == proveedor_id,
                                      unidades_ingresadas=int(datos.unidades.get(r.repuesto_id, 0)))
                   for r in datos.repuestos],
    )
