"""Acceso transaccional al límite del taller y su historial."""

from contextlib import contextmanager
from shared.domain.estados_orden import CANCELADO, ENTREGADO
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.configuracion_capacidad_mecanico import ConfiguracionCapacidadMecanico, HistorialConfiguracionCapacidadMecanico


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
