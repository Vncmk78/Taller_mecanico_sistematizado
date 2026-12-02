"""Registro de vehículo con verificación explícita de patente."""
from collections.abc import Mapping
from typing import TypeVar

from services.ms2_taller.application.ports.repositorio_vehiculos import (
    Campo, EscrituraVehiculos, PatenteDuplicadaError,
)

VehiculoLeido = TypeVar("VehiculoLeido")


def registrar_vehiculo(
    repositorio: EscrituraVehiculos[VehiculoLeido], cliente_id: int, patente: str,
    datos: Mapping[str, Campo],
) -> VehiculoLeido:
    with repositorio.transaccion_alta():
        if repositorio.patente_existe(patente):
            raise PatenteDuplicadaError("La patente ya está registrada")
        return repositorio.guardar(cliente_id, datos)
