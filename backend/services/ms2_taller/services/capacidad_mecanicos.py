"""Compone la configuración y la validación de capacidad de MS2."""

from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.capacidad_mecanicos_sql import (
    CapacidadSQL, ValidacionCapacidadSQL,
    PersistenciaCapacidadError as PersistenciaCapacidadError,
    obtener_configuracion_capacidad_mecanicos as obtener_configuracion_capacidad_mecanicos,
)
from services.ms2_taller.adapters.outbound.persistence.models.configuracion_capacidad_mecanico import (
    ConfiguracionCapacidadMecanico,
)
from services.ms2_taller.application.use_cases.capacidad.configurar import configurar_mecanicos
from services.ms2_taller.application.use_cases.capacidad.validar_asignacion import validar
from services.ms2_taller.domain.rules.capacidad_mecanico import (
    CapacidadMecanicoExcedidaError as CapacidadMecanicoExcedidaError,
    CapacidadMecanicoNoConfiguradaError as CapacidadMecanicoNoConfiguradaError,
)


def configurar_capacidad_mecanicos(
    db: Session,
    *,
    max_ordenes_activas: int,
    administrador_id: int,
) -> tuple[ConfiguracionCapacidadMecanico, list[dict[str, int]]]:
    return configurar_mecanicos(CapacidadSQL(db), max_ordenes_activas, administrador_id)


def validar_capacidad_para_asignacion(
    db: Session,
    *,
    orden_id: int,
    mecanico_anterior_id: int | None,
    mecanico_id: int,
    administrador_id: int,
) -> None:
    validar(
        ValidacionCapacidadSQL(db), orden_id=orden_id, mecanico_anterior_id=mecanico_anterior_id,
        mecanico_id=mecanico_id, administrador_id=administrador_id,
    )
