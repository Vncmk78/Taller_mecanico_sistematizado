"""Casos de uso para configurar y consultar la capacidad de mecánicos en MS2."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.capacidad_mecanicos_sql import (
    CapacidadSQL, PersistenciaCapacidadError, _mecanicos_sobre_limite,
)
from services.ms2_taller.application.use_cases.capacidad.configurar import configurar_mecanicos
from services.ms2_taller.domain.rules.capacidad_mecanico import (
    CapacidadMecanicoExcedidaError, CapacidadMecanicoNoConfiguradaError, evaluar_capacidad,
)
from services.ms2_taller.adapters.outbound.persistence.models.configuracion_capacidad_mecanico import (
    ConfiguracionCapacidadMecanico,
    HistorialValidacionCapacidadMecanico,
)
from services.ms2_taller.adapters.outbound.persistence.models.estado_orden import CANCELADO, ENTREGADO
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo


def _contar_ordenes_activas(db: Session, mecanico_id: int) -> int:
    consulta = (
        select(func.count())
        .select_from(OrdenTrabajo)
        .where(
            OrdenTrabajo.mecanico_actual_id == mecanico_id,
            OrdenTrabajo.estado_codigo.not_in((ENTREGADO, CANCELADO)),
        )
    )
    return int(db.scalar(consulta) or 0)


def obtener_configuracion_capacidad_mecanicos(
    db: Session,
) -> tuple[ConfiguracionCapacidadMecanico, list[dict[str, int]]]:
    """Devuelve el límite y los mecánicos que superan ese valor, si los hay."""

    try:
        configuracion = db.get(ConfiguracionCapacidadMecanico, 1)
        if configuracion is None:
            # Facilita la ejecución en bases creadas desde metadata; producción
            # inserta la misma fila singleton mediante la migración.
            configuracion = ConfiguracionCapacidadMecanico(configuracion_id=1)
            db.add(configuracion)
            db.flush()
            db.commit()
        sobre_limite = _mecanicos_sobre_limite(
            db, configuracion.max_ordenes_activas
        )
        return configuracion, sobre_limite
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaCapacidadError(
            "No fue posible consultar la capacidad de los mecánicos"
        ) from exc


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
    """Bloquea la configuración mientras cuenta y registra la validación.

    La fila singleton serializa las asignaciones entre transacciones de MS2.
    El conteo posterior al bloqueo impide que dos solicitudes simultáneas
    ocupen el último cupo del mismo mecánico.
    """

    configuracion = db.scalar(
        select(ConfiguracionCapacidadMecanico)
        .where(ConfiguracionCapacidadMecanico.configuracion_id == 1)
        .with_for_update()
    )
    maximo = configuracion.max_ordenes_activas if configuracion else None
    ordenes_activas = _contar_ordenes_activas(db, mecanico_id)

    def registrar(aceptada: bool, resultado: str) -> None:
        db.add(HistorialValidacionCapacidadMecanico(
            orden_id=orden_id, mecanico_anterior_id=mecanico_anterior_id,
            mecanico_id=mecanico_id, administrador_id=administrador_id,
            ordenes_activas=ordenes_activas, max_ordenes_activas=maximo,
            aceptada=aceptada, resultado=resultado,
        ))

    try:
        evaluar_capacidad(ordenes_activas, maximo)
    except CapacidadMecanicoNoConfiguradaError:
        registrar(False, "capacidad_no_configurada")
        db.commit()
        raise
    except CapacidadMecanicoExcedidaError:
        registrar(False, "capacidad_excedida")
        db.commit()
        raise
    registrar(True, "capacidad_disponible")
