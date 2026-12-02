"""Casos de uso de proveedores y repuestos (MS3, §4.6, RF-13/14/15).

Reglas:
- Proveedor: nombre único sin distinguir mayúsculas (409). No se borra si
  todavía tiene repuestos (409): primero se reasignan o se eliminan.
- Repuesto: nombre único dentro de su proveedor (409; la base lo asegura con
  `uq_repuesto_proveedor_nombre`). El stock NO se edita a mano: el alta con
  stock inicial deja un movimiento de "ingreso" y los cambios posteriores
  van por movimientos de inventario.
- Cambiar el umbral particular deja una fila en historial_umbral con el valor
  anterior, el nuevo, el administrador y la observación.
- Un repuesto con historial (movimientos, ítems de presupuesto o cambios de
  umbral) no se borra (409): es auditoría.
- Trazabilidad Repuesto–Proveedor (0007_ms3): el alta y cada cambio de
  proveedor quedan en historial_proveedor_repuesto con el administrador y la
  observación; un proveedor que ya abasteció repuestos (historial o ingresos)
  no se borra (409).

Cada escritura es una transacción (`with uow.transaccion()`).
"""
from __future__ import annotations

from collections.abc import Sequence
from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.proveedores_sql import RegistroProveedoresSQL
from services.ms3_presupuestos.adapters.outbound.persistence.repuestos_sql import RegistroRepuestosSQL
from services.ms3_presupuestos.adapters.outbound.persistence.models import Proveedor, Repuesto
from services.ms3_presupuestos.application.ports.repositorio_proveedores import CambiosProveedor
from services.ms3_presupuestos.application.ports.repositorio_repuestos import AltaRepuesto, CambiosRepuesto
from services.ms3_presupuestos.application.use_cases.proveedores import catalogo as proveedores
from services.ms3_presupuestos.application.use_cases.repuestos import catalogo as repuestos
from services.ms3_presupuestos.services.inventario import umbral_efectivo, esta_bajo_umbral
from services.ms3_presupuestos.adapters.outbound.persistence.repositorios import FiltroRepuestos, OrdenRepuestos
from services.ms3_presupuestos.adapters.inbound.http.schemas.catalogo import (
    ProveedorActualizar,
    ProveedorDetalle,
    ProveedorSalida,
    RepuestoActualizar,
    RepuestoCrear,
    RepuestoSalida,
)

# ---------------------------------------------------------------- proveedores --


def crear_proveedor(
    uow: UnidadDeTrabajo, *, nombre: str, contacto: str, tipo_distribuidor: str = "generico",
) -> Proveedor:
    return proveedores.crear(RegistroProveedoresSQL(uow), nombre, contacto, tipo_distribuidor)


def actualizar_proveedor(
    uow: UnidadDeTrabajo, proveedor_id: int, cambios: ProveedorActualizar,
) -> Proveedor:
    datos = CambiosProveedor(cambios.nombre, cambios.contacto, cambios.tipo_distribuidor)
    return proveedores.actualizar(RegistroProveedoresSQL(uow), proveedor_id, datos)


def eliminar_proveedor(uow: UnidadDeTrabajo, proveedor_id: int) -> None:
    proveedores.eliminar(RegistroProveedoresSQL(uow), proveedor_id)


def listar_proveedores(
    uow: UnidadDeTrabajo, *, texto: str | None, con_repuestos: bool | None = None,
    desde: int, limite: int, tipo_distribuidor: str | None = None,
) -> tuple[int, Sequence[Proveedor]]:
    filtros = dict(texto=texto, con_repuestos=con_repuestos, tipo_distribuidor=tipo_distribuidor)
    return (uow.proveedores.contar_busqueda(**filtros),
            uow.proveedores.buscar(**filtros, desde=desde, limite=limite))


def crear_repuesto(uow: UnidadDeTrabajo, datos: RepuestoCrear, *, administrador_id: int) -> Repuesto:
    alta = AltaRepuesto(datos.proveedor_id, datos.nombre, datos.stock_inicial, datos.umbral_particular)
    return repuestos.crear(RegistroRepuestosSQL(uow), alta, administrador_id)


def actualizar_repuesto(
    uow: UnidadDeTrabajo, repuesto_id: int, cambios: RepuestoActualizar, *, administrador_id: int,
) -> Repuesto:
    datos = CambiosRepuesto(
        cambios.proveedor_id if "proveedor_id" in cambios.model_fields_set else None,
        cambios.nombre, cambios.umbral_particular,
        "umbral_particular" in cambios.model_fields_set, cambios.observacion,
    )
    return repuestos.actualizar(RegistroRepuestosSQL(uow), repuesto_id, datos, administrador_id)


def eliminar_repuesto(uow: UnidadDeTrabajo, repuesto_id: int) -> None:
    repuestos.eliminar(RegistroRepuestosSQL(uow), repuesto_id)


def umbral_general(uow: UnidadDeTrabajo) -> int | None:
    vigente = uow.parametros.vigente()
    return vigente.umbral_general if vigente else None


def listar_repuestos(
    uow: UnidadDeTrabajo, *, proveedor_id: int | None, texto: str | None,
    solo_bajo_umbral: bool, desde: int, limite: int,
    con_stock: bool | None = None, orden: OrdenRepuestos = "nombre",
) -> tuple[int, int | None, Sequence[Repuesto]]:
    general = umbral_general(uow)
    filtro = FiltroRepuestos(proveedor_id=proveedor_id, texto=texto,
                             solo_bajo_umbral=solo_bajo_umbral, umbral_general=general,
                             con_stock=con_stock, orden=orden)
    return (uow.repuestos.contar_busqueda(filtro), general,
            uow.repuestos.buscar(filtro, desde=desde, limite=limite))


# ------------------------------------------------------ ORM → contrato HTTP --


def a_repuesto(repuesto: Repuesto, general: int | None) -> RepuestoSalida:
    efectivo = umbral_efectivo(repuesto,general)
    return RepuestoSalida(
        repuesto_id=repuesto.repuesto_id, nombre=repuesto.nombre,
        proveedor_id=repuesto.proveedor_id, proveedor_nombre=repuesto.proveedor.nombre,
        proveedor_tipo_distribuidor=repuesto.proveedor.tipo_distribuidor,
        stock=repuesto.stock, umbral_particular=repuesto.umbral_particular,
        umbral_efectivo=efectivo,
        bajo_umbral=efectivo is not None and repuesto.stock < efectivo,
    )


def a_proveedor(proveedor: Proveedor) -> ProveedorSalida:
    return ProveedorSalida(proveedor_id=proveedor.proveedor_id, nombre=proveedor.nombre,
                           contacto=proveedor.contacto,
                           tipo_distribuidor=proveedor.tipo_distribuidor,
                           cantidad_repuestos=len(proveedor.repuestos))


def a_proveedor_detalle(proveedor: Proveedor, general: int | None) -> ProveedorDetalle:
    repuestos = sorted(proveedor.repuestos, key=lambda r: (r.nombre.lower(), r.repuesto_id))
    return ProveedorDetalle(**a_proveedor(proveedor).model_dump(),
                            repuestos=[a_repuesto(r, general) for r in repuestos])
