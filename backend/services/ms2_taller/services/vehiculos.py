"""Composición de vehículos para las rutas que resuelven un perfil de cliente."""
from collections.abc import Mapping

from sqlalchemy.orm import Session

from services.ms2_taller.application.ports.repositorio_vehiculos import (
    Campo, PatenteDuplicadaError, PersistenciaVehiculoError, VehiculoNoEncontradoError,
)
from services.ms2_taller.application.use_cases.vehiculos.registrar import registrar_vehiculo
from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo
from services.ms2_taller.adapters.outbound.persistence.vehiculos_sql import (
    RegistroVehiculosSQL, actualizar_vehiculo_propio as actualizar_sql, listar_vehiculos,
    listar_vehiculos_para_mecanico, listar_vehiculos_taller, obtener_vehiculo_para_mecanico,
    obtener_vehiculo_por_id, obtener_vehiculo_propio,
)


def crear_vehiculo(
    db: Session, cliente: Cliente, patente: str, datos: Mapping[str, Campo],
) -> Vehiculo:
    return registrar_vehiculo(RegistroVehiculosSQL(db), cliente.cliente_id, patente, datos)


def actualizar_vehiculo_propio(
    db: Session, cliente: Cliente, vehiculo_id: int, datos: Mapping[str, Campo],
) -> Vehiculo:
    return actualizar_sql(db, cliente, vehiculo_id, datos)
