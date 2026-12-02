"""Mantiene la unicidad por nombre y protege la trazabilidad del proveedor."""

from services.ms3_presupuestos.application.ports.repositorio_proveedores import CambiosProveedor, RegistroProveedores
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos


def crear[Proveedor](
    registro: RegistroProveedores[Proveedor], nombre: str, contacto: str, tipo_distribuidor: str,
) -> Proveedor:
    with registro.transaccion():
        _nombre_libre(registro, nombre)
        return registro.crear(nombre, contacto, tipo_distribuidor)


def actualizar[Proveedor](
    registro: RegistroProveedores[Proveedor], proveedor_id: int, cambios: CambiosProveedor,
) -> Proveedor:
    with registro.transaccion():
        registro.cargar(proveedor_id)
        if cambios.nombre is not None:
            _nombre_libre(registro, cambios.nombre, proveedor_id)
        return registro.actualizar(cambios)


def eliminar(registro: RegistroProveedores[object], proveedor_id: int) -> None:
    with registro.transaccion():
        registro.cargar(proveedor_id)
        ficha = registro.ficha()
        if ficha.repuestos:
            raise ConflictoDeDatos(
                f"El proveedor {ficha.nombre!r} tiene {ficha.repuestos} "
                "repuesto(s); reasígnelos a otro proveedor antes de eliminarlo"
            )
        if registro.tiene_trazabilidad(proveedor_id):
            raise ConflictoDeDatos(
                f"El proveedor {ficha.nombre!r} figura en la trazabilidad de repuestos "
                "(historial de proveedores o ingresos de stock); no se elimina para conservarla"
            )
        registro.eliminar()


def _nombre_libre(registro: RegistroProveedores[object], nombre: str, excepto: int | None = None) -> None:
    existente = registro.nombre_existente(nombre, excepto)
    if existente is not None:
        raise ConflictoDeDatos(f"Ya existe el proveedor {existente!r}")
