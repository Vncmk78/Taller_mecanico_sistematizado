"""Acceso transaccional al límite del taller y su historial."""

from contextlib import contextmanager
from collections.abc import Callable
from datetime import date
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.configuracion_cupo_ingresos import ConfiguracionCupoIngresos, HistorialConfiguracionCupoIngresos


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



