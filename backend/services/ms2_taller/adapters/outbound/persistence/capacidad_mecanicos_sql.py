"""Acceso transaccional al límite del taller y su historial."""

from contextlib import contextmanager
from shared.domain.estados_orden import CANCELADO, ENTREGADO
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from sqlalchemy import func, select
from services.ms2_taller.application.ports.configuracion_taller import EvaluacionAsignacion
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.configuracion_capacidad_mecanico import ConfiguracionCapacidadMecanico, HistorialConfiguracionCapacidadMecanico, HistorialValidacionCapacidadMecanico


class PersistenciaCapacidadError(Exception):
    """No fue posible consultar o guardar la configuración de capacidad."""


class CapacidadSQL:
    def __init__(self, db: Session):
        self.db = db

    @contextmanager
    def transaccion(self):
        try:
            yield
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaCapacidadError(
                "No fue posible configurar la capacidad de los mecánicos"
            ) from exc

    def bloquear_limite(self) -> int | None:
        configuracion = self.db.scalar(
            select(ConfiguracionCapacidadMecanico)
            .where(ConfiguracionCapacidadMecanico.configuracion_id == 1)
            .with_for_update()
        )
        if configuracion is None:
            configuracion = ConfiguracionCapacidadMecanico(configuracion_id=1)
            self.db.add(configuracion)
            self.db.flush()
        self.configuracion = configuracion
        return configuracion.max_ordenes_activas

    def cambiar_limite(self, nuevo: int, administrador_id: int) -> None:
        configuracion = self.configuracion
        valor_anterior = configuracion.max_ordenes_activas
        self.db.add(
            HistorialConfiguracionCapacidadMecanico(
                valor_anterior=valor_anterior,
                valor_nuevo=nuevo,
                administrador_id=administrador_id,
            )
        )
        configuracion.max_ordenes_activas = nuevo
        configuracion.actualizado_por_id = administrador_id

    def confirmar_configuracion(self) -> ConfiguracionCapacidadMecanico:
        self.db.flush()
        self.db.refresh(self.configuracion)
        return self.configuracion

    def sobre_limite(self, limite: int) -> list[dict[str, int]]:
        return _mecanicos_sobre_limite(self.db, limite)


def _mecanicos_sobre_limite(
    db: Session,
    maximo: int | None,
) -> list[dict[str, int]]:
    if maximo is None:
        return []
    consulta = (
        select(
            OrdenTrabajo.mecanico_actual_id,
            func.count().label("ordenes_activas"),
        )
        .where(
            OrdenTrabajo.mecanico_actual_id.is_not(None),
            OrdenTrabajo.estado_codigo.not_in((ENTREGADO, CANCELADO)),
        )
        .group_by(OrdenTrabajo.mecanico_actual_id)
        .having(func.count() > maximo)
        .order_by(OrdenTrabajo.mecanico_actual_id)
    )
    return [
        {"mecanico_id": int(mecanico_id), "ordenes_activas": int(cantidad)}
        for mecanico_id, cantidad in db.execute(consulta)
    ]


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


class ValidacionCapacidadSQL:
    def __init__(self, db: Session):
        self.db = db

    def bloquear_limite(self) -> int | None:
        configuracion = self.db.scalar(
            select(ConfiguracionCapacidadMecanico)
            .where(ConfiguracionCapacidadMecanico.configuracion_id == 1)
            .with_for_update()
        )
        return configuracion.max_ordenes_activas if configuracion else None

    def contar_activas(self, mecanico_id: int) -> int:
        return _contar_ordenes_activas(self.db, mecanico_id)

    def registrar(self, validacion: EvaluacionAsignacion) -> None:
        self.db.add(HistorialValidacionCapacidadMecanico(
            orden_id=validacion.orden_id, mecanico_anterior_id=validacion.mecanico_anterior_id,
            mecanico_id=validacion.mecanico_id, administrador_id=validacion.administrador_id,
            ordenes_activas=validacion.ordenes_activas, max_ordenes_activas=validacion.maximo,
            aceptada=validacion.aceptada, resultado=validacion.resultado,
        ))
        if not validacion.aceptada:
            self.db.commit()
