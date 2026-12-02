"""Lógica de aplicación del microservicio MS2."""

from services.ms2_taller.services.clientes import (
    ClienteDuplicadoError,
    PerfilClienteConflictoError,
    PersistenciaClienteError,
    asegurar_cliente,
    buscar_cliente_por_usuario_id,
    crear_cliente,
    preparar_perfil_cliente,
)
from services.ms2_taller.services.vehiculos import (
    PatenteDuplicadaError,
    PersistenciaVehiculoError,
    VehiculoNoEncontradoError,
    actualizar_vehiculo_propio,
    crear_vehiculo,
    listar_vehiculos,
    obtener_vehiculo_propio,
)

__all__ = [
    "ClienteDuplicadoError",
    "OrdenNoEncontradaError",
    "OrdenTerminalError",
    "PatenteDuplicadaError",
    "PersistenciaClienteError",
    "PersistenciaOrdenError",
    "PersistenciaVehiculoError",
    "VehiculoNoEncontradoError",
    "VehiculoOrdenNoEncontradoError",
    "actualizar_vehiculo_propio",
    "asignar_mecanico",
    "PerfilClienteConflictoError",
    "asegurar_cliente",
    "buscar_cliente_por_usuario_id",
    "crear_cliente",
    "preparar_perfil_cliente",
    "crear_orden",
    "crear_vehiculo",
    "listar_vehiculos",
    "listar_ordenes",
    "obtener_orden_visible",
    "obtener_vehiculo_propio",
]


# Conserva los imports públicos sin cargar la composición al importar cupos.
_EXPORTACIONES_ORDENES = {
    "OrdenNoEncontradaError": "OrdenNoEncontradaError",
    "OrdenTerminalError": "OrdenTerminalError",
    "PersistenciaOrdenError": "PersistenciaOrdenError",
    "VehiculoOrdenNoEncontradoError": "VehiculoNoEncontradoError",
    "asignar_mecanico": "asignar_mecanico",
    "crear_orden": "crear_orden",
    "listar_ordenes": "listar_ordenes",
    "obtener_orden_visible": "obtener_orden_visible",
}


def __getattr__(nombre: str):
    if nombre in _EXPORTACIONES_ORDENES:
        from services.ms2_taller.services import ordenes

        return getattr(ordenes, _EXPORTACIONES_ORDENES[nombre])
    raise AttributeError(f"El módulo {__name__!r} no tiene el atributo {nombre!r}")
