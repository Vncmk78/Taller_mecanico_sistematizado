"""Acceso transaccional al límite del taller y su historial."""

from contextlib import contextmanager
from collections.abc import Callable
from datetime import date, datetime
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.configuracion_cupo_ingresos import (
    ConfiguracionCupoIngresos, HistorialConfiguracionCupoIngresos, HistorialValidacionCupoIngreso,
)
from services.ms2_taller.adapters.outbound.persistence.models.ingreso_vehiculo import IngresoVehiculo
from services.ms2_taller.domain.rules.cupo_ingresos import RechazoCupoIngreso, ValidacionCupoIngreso


class PersistenciaCupoIngresosError(Exception):
    """No fue posible consultar o guardar el cupo diario de ingresos."""


class CupoIngresosSQL:
    def __init__(self, db: Session, jornada: Callable[[], date], contar: Callable[[Session, date], int]):
        self.db = db
        self.jornada_actual = jornada
        self.contar = contar

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaCupoIngresosError(
                "No fue posible guardar el cupo diario de ingresos"
            ) from exc

    def bloquear_limite(self) -> int | None:
        configuracion = self.db.scalar(
            _consulta_configuracion_para_actualizacion()
        )
        if configuracion is None:
            configuracion = ConfiguracionCupoIngresos(configuracion_id=1)
            self.db.add(configuracion)
            self.db.flush()
        self.configuracion = configuracion
        return configuracion.max_ingresos_diarios

    def cambiar_limite(self, nuevo: int, administrador_id: int) -> None:
        configuracion = self.configuracion
        anterior = configuracion.max_ingresos_diarios
        self.db.add(
            HistorialConfiguracionCupoIngresos(
                valor_anterior=anterior,
                valor_nuevo=nuevo,
                administrador_id=administrador_id,
            )
        )
        configuracion.max_ingresos_diarios = nuevo
        configuracion.actualizado_por_id = administrador_id

    def confirmar_configuracion(self) -> ConfiguracionCupoIngresos:
        self.db.flush()
        self.db.refresh(self.configuracion)
        return self.configuracion

    def contar_ingresos(self, jornada: date) -> int:
        return self.contar(self.db, jornada)


def _consulta_configuracion_para_actualizacion():
    """Bloquea el singleton para serializar configuración y altas concurrentes."""

    return (
        select(ConfiguracionCupoIngresos)
        .where(ConfiguracionCupoIngresos.configuracion_id == 1)
        .with_for_update()
    )


def contar_ingresos_entre(db: Session, inicio_utc: datetime, fin_utc: datetime) -> int:
    consulta = (
        select(func.count())
        .select_from(IngresoVehiculo)
        .where(
            IngresoVehiculo.fecha_hora >= inicio_utc,
            IngresoVehiculo.fecha_hora < fin_utc,
        )
    )
    return int(db.scalar(consulta) or 0)


def obtener_cupo_diario_ingresos(
    db: Session, jornada_actual: Callable[[], date], contar: Callable[[Session, date], int],
) -> tuple[ConfiguracionCupoIngresos, date, int, bool]:
    """Devuelve el límite, la jornada local, el uso de hoy y si está excedido."""

    try:
        configuracion = db.get(ConfiguracionCupoIngresos, 1)
        if configuracion is None:
            configuracion = ConfiguracionCupoIngresos(configuracion_id=1)
            db.add(configuracion)
            db.flush()
            db.commit()
        jornada = jornada_actual()
        cantidad = contar(db, jornada)
        excedido = (
            configuracion.max_ingresos_diarios is not None
            and cantidad > configuracion.max_ingresos_diarios
        )
        return configuracion, jornada, cantidad, excedido
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaCupoIngresosError(
            "No fue posible consultar el cupo diario de ingresos"
        ) from exc


def registrar_rechazo_cupo(db: Session, rechazo: RechazoCupoIngreso) -> None:
    """Guarda, en su propia transacción, la auditoría de un rechazo de cupo.

    Se llama después de deshacer la operación rechazada, de modo que no se
    confirma ningún ingreso, orden ni dato parcial junto con la auditoría.
    """

    try:
        db.add(
            HistorialValidacionCupoIngreso(
                vehiculo_id=rechazo.vehiculo_id,
                jornada_local=rechazo.jornada_local,
                ingresos_registrados=rechazo.ingresos_registrados,
                max_ingresos_diarios=rechazo.max_ingresos_diarios,
                administrador_id=rechazo.administrador_id,
                aceptada=False,
                resultado=rechazo.resultado,
            )
        )
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise PersistenciaCupoIngresosError(
            "No fue posible registrar la auditoría del cupo diario"
        ) from exc


def registrar_validacion_cupo_aceptada(
    db: Session,
    *,
    validacion: ValidacionCupoIngreso,
    ingreso_id: int,
) -> None:
    """Agrega al commit local la validación aceptada y su ingreso físico."""

    db.add(
        HistorialValidacionCupoIngreso(
            vehiculo_id=validacion.vehiculo_id,
            ingreso_id=ingreso_id,
            jornada_local=validacion.jornada_local,
            ingresos_registrados=validacion.ingresos_registrados,
            max_ingresos_diarios=validacion.max_ingresos_diarios,
            administrador_id=validacion.administrador_id,
            aceptada=True,
            resultado="cupo_disponible",
        )
    )


class LecturaCupoSQL:
    def __init__(self, db: Session, jornada: Callable[[], date], contar: Callable[[Session, date], int]):
        self.db = db
        self.jornada = jornada
        self.contar = contar

    def leer_cupo_bloqueado(self) -> tuple[date, int, int | None]:
        try:
            configuracion = self.db.scalar(_consulta_configuracion_para_actualizacion())
            jornada = self.jornada()
            cantidad = self.contar(self.db, jornada)
            maximo = configuracion.max_ingresos_diarios if configuracion else None
            return jornada, cantidad, maximo
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaCupoIngresosError(
                "No fue posible validar el cupo diario de ingresos"
            ) from exc
