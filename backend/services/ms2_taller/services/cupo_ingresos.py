"""Compone la administración y validación del cupo de ingreso."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.cupo_ingresos_sql import (
    CupoIngresosSQL, LecturaCupoSQL, contar_ingresos_entre,
    _consulta_configuracion_para_actualizacion as _consulta_configuracion_para_actualizacion,
    PersistenciaCupoIngresosError as PersistenciaCupoIngresosError,
    obtener_cupo_diario_ingresos as consultar_configuracion,
    registrar_rechazo_cupo as registrar_rechazo_cupo,
    registrar_validacion_cupo_aceptada as registrar_validacion_cupo_aceptada,
)
from services.ms2_taller.adapters.outbound.persistence.models.configuracion_cupo_ingresos import ConfiguracionCupoIngresos
from services.ms2_taller.application.use_cases.capacidad.configurar import configurar_ingresos
from services.ms2_taller.application.use_cases.capacidad.validar_ingreso import validar
from services.ms2_taller.domain.rules.cupo_ingresos import (
    CupoDiarioExcedidoError as CupoDiarioExcedidoError,
    CupoDiarioNoConfiguradoError as CupoDiarioNoConfiguradoError,
    RechazoCupoIngreso as RechazoCupoIngreso,
    ValidacionCupoIngreso as ValidacionCupoIngreso,
)
from services.ms2_taller.infrastructure.config import settings


def _zona_taller() -> ZoneInfo:
    return ZoneInfo(settings.TIMEZONE)


def _jornada_actual(ahora: datetime | None = None) -> date:
    instante = ahora or datetime.now(timezone.utc)
    return instante.astimezone(_zona_taller()).date()


def _rango_jornada_utc(jornada_local: date) -> tuple[datetime, datetime]:
    zona = _zona_taller()
    inicio = datetime.combine(jornada_local, time.min, tzinfo=zona)
    siguiente = datetime.combine(jornada_local + timedelta(days=1), time.min, tzinfo=zona)
    return inicio.astimezone(timezone.utc), siguiente.astimezone(timezone.utc)


def _contar_ingresos_jornada(db: Session, jornada_local: date) -> int:
    inicio_utc, fin_utc = _rango_jornada_utc(jornada_local)
    return contar_ingresos_entre(db, inicio_utc, fin_utc)


def obtener_cupo_diario_ingresos(db: Session) -> tuple[ConfiguracionCupoIngresos, date, int, bool]:
    return consultar_configuracion(db, _jornada_actual, _contar_ingresos_jornada)


def configurar_cupo_diario_ingresos(
    db: Session,
    *,
    max_ingresos_diarios: int,
    administrador_id: int,
) -> tuple[ConfiguracionCupoIngresos, date, int, bool]:
    return configurar_ingresos(CupoIngresosSQL(db, _jornada_actual, _contar_ingresos_jornada), max_ingresos_diarios, administrador_id)


def validar_cupo_para_nuevo_ingreso(
    db: Session, *, vehiculo_id: int, administrador_id: int,
) -> ValidacionCupoIngreso:
    return validar(
        LecturaCupoSQL(db, _jornada_actual, _contar_ingresos_jornada),
        vehiculo_id=vehiculo_id, administrador_id=administrador_id,
    )
