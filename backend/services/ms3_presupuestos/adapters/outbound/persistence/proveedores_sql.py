"""Persistencia de proveedores y referencias de abastecimiento."""

from sqlalchemy import exists, select

from services.ms3_presupuestos.adapters.outbound.persistence import UnidadDeTrabajo
from services.ms3_presupuestos.adapters.outbound.persistence.models import (
    HistorialProveedorRepuesto, MovimientoInventario, Proveedor,
)
from services.ms3_presupuestos.application.ports.repositorio_proveedores import CambiosProveedor
from services.ms3_presupuestos.domain.entities.proveedor import FichaProveedor


class RegistroProveedoresSQL:
    def __init__(self, uow: UnidadDeTrabajo):
        self.uow = uow

    def transaccion(self):
        return self.uow.transaccion()

    def nombre_existente(self, nombre: str, excepto: int | None = None) -> str | None:
        existente = self.uow.proveedores.con_nombre_similar(nombre, excepto=excepto)
        return existente.nombre if existente is not None else None

    def crear(self, nombre: str, contacto: str, tipo_distribuidor: str) -> Proveedor:
        return self.uow.proveedores.agregar(
            Proveedor(nombre=nombre, contacto=contacto, tipo_distribuidor=tipo_distribuidor)
        )

    def cargar(self, proveedor_id: int) -> None:
        self.proveedor = self.uow.proveedores.obtener_o_error(proveedor_id)

    def ficha(self) -> FichaProveedor:
        return FichaProveedor(self.proveedor.nombre, len(self.proveedor.repuestos))

    def actualizar(self, cambios: CambiosProveedor) -> Proveedor:
        for campo in ("nombre", "contacto", "tipo_distribuidor"):
            valor = getattr(cambios, campo)
            if valor is not None:
                setattr(self.proveedor, campo, valor)
        self.uow.sesion.flush()
        return self.proveedor

    def tiene_trazabilidad(self, proveedor_id: int) -> bool:
        return _abastecio_repuestos(self.uow, proveedor_id)

    def eliminar(self) -> None:
        self.uow.sesion.delete(self.proveedor)
        self.uow.sesion.flush()


def _abastecio_repuestos(uow: UnidadDeTrabajo, proveedor_id: int) -> bool:
    en_historial = select(HistorialProveedorRepuesto.historial_id).where(
        (HistorialProveedorRepuesto.proveedor_nuevo_id == proveedor_id)
        | (HistorialProveedorRepuesto.proveedor_anterior_id == proveedor_id))
    en_ingresos = select(MovimientoInventario.movimiento_id).where(
        MovimientoInventario.proveedor_id == proveedor_id)
    return uow.sesion.scalar(select(exists(en_historial) | exists(en_ingresos))) or False
