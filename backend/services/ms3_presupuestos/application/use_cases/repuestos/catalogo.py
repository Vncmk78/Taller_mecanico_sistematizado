"""Administra repuestos y aplica las reglas de nombre, umbral y baja."""

from services.ms3_presupuestos.application.ports.repositorio_repuestos import (
    AltaRepuesto, CambiosRepuesto, RegistroRepuestos,
)
from services.ms3_presupuestos.application.ports.errores import ConflictoDeDatos
from services.ms3_presupuestos.domain.rules.inventario import esta_bajo_umbral, resolver_umbral


def crear[Repuesto](
    registro: RegistroRepuestos[Repuesto], datos: AltaRepuesto, administrador_id: int,
) -> Repuesto:
    with registro.transaccion():
        registro.verificar_proveedor(datos.proveedor_id)
        _nombre_libre(registro, datos.proveedor_id, datos.nombre)
        repuesto = registro.crear(datos, administrador_id)
        umbral = resolver_umbral(datos.umbral_particular, registro.umbral_general())
        if umbral is not None and esta_bajo_umbral(datos.stock_inicial, umbral):
            registro.alertar(umbral)
        return repuesto


def actualizar[Repuesto](
    registro: RegistroRepuestos[Repuesto], repuesto_id: int, cambios: CambiosRepuesto,
    administrador_id: int,
) -> Repuesto:
    with registro.transaccion():
        anterior = registro.bloquear(repuesto_id)
        general = registro.umbral_general()
        estaba_bajo = esta_bajo_umbral(anterior.stock, resolver_umbral(anterior.umbral_particular, general))
        proveedor_id = anterior.proveedor_id
        if cambios.proveedor_id is not None:
            registro.verificar_proveedor(cambios.proveedor_id)
            proveedor_id = cambios.proveedor_id
        nombre = anterior.nombre if cambios.nombre is None else cambios.nombre
        if proveedor_id != anterior.proveedor_id or nombre != anterior.nombre:
            _nombre_libre(registro, proveedor_id, nombre, repuesto_id)
            registro.cambiar_identidad(proveedor_id, nombre, administrador_id, cambios.observacion)
        particular = anterior.umbral_particular
        if cambios.cambia_umbral and particular != cambios.umbral_particular:
            particular = cambios.umbral_particular
            registro.cambiar_umbral(particular, administrador_id, cambios.observacion)
        repuesto = registro.confirmar_cambios()
        umbral = resolver_umbral(particular, general)
        if umbral is not None and esta_bajo_umbral(anterior.stock, umbral) and not estaba_bajo:
            registro.alertar(umbral)
        return repuesto


def eliminar(registro: RegistroRepuestos[object], repuesto_id: int) -> None:
    with registro.transaccion():
        anterior = registro.bloquear(repuesto_id)
        if registro.tiene_historial(repuesto_id):
            raise ConflictoDeDatos(
                f"El repuesto {anterior.nombre!r} tiene movimientos, presupuestos o cambios "
                "de umbral registrados; no se elimina para conservar la trazabilidad"
            )
        registro.eliminar()


def _nombre_libre(
    registro: RegistroRepuestos[object], proveedor_id: int, nombre: str, excepto: int | None = None,
) -> None:
    existente = registro.nombre_existente(proveedor_id, nombre, excepto)
    if existente is not None:
        nombre_existente, repuesto_id = existente
        raise ConflictoDeDatos(f"El proveedor ya tiene el repuesto {nombre_existente!r} (id {repuesto_id})")
