"""Consultas SQL de órdenes con filtros por recurso y paginación."""
from sqlalchemy import false, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from services.ms2_taller.application.use_cases.ordenes.consultar_ordenes import AlcanceOrdenes
from services.ms2_taller.application.use_cases.ordenes.errores import PersistenciaOrdenError
from services.ms2_taller.adapters.outbound.persistence.models.cliente import Cliente
from services.ms2_taller.adapters.outbound.persistence.models.historial_estado import HistorialEstado
from services.ms2_taller.adapters.outbound.persistence.models.orden_trabajo import OrdenTrabajo
from services.ms2_taller.adapters.outbound.persistence.models.vehiculo import Vehiculo


class ConsultasOrdenesSQL:
    def __init__(self, db: Session) -> None:
        self.db = db

    def listar(
        self, alcance: AlcanceOrdenes, *, limite: int | None, desde: int,
    ) -> tuple[list[OrdenTrabajo], int]:
        try:
            consulta = select(OrdenTrabajo).order_by(OrdenTrabajo.orden_id)
            filtro = _filtro_visibilidad(alcance)
            if filtro is not None:
                consulta = consulta.where(filtro)
            total = self.db.scalar(
                select(func.count()).select_from(consulta.order_by(None).subquery())
            ) or 0
            if limite is not None:
                consulta = consulta.limit(limite).offset(desde)
            return list(self.db.scalars(consulta).unique().all()), int(total)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError("No fue posible consultar las órdenes") from exc

    def vehiculo_visible(self, alcance: AlcanceOrdenes, vehiculo_id: int) -> bool:
        try:
            visible = select(Vehiculo.vehiculo_id).where(
                Vehiculo.vehiculo_id == vehiculo_id
            )
            if not alcance.administrador:
                alcances_vehiculo = []
                if alcance.cliente_usuario_id is not None:
                    alcances_vehiculo.append(
                        Vehiculo.cliente.has(
                            Cliente.usuario_id == alcance.cliente_usuario_id
                        )
                    )
                if alcance.mecanico_usuario_id is not None:
                    orden_asignada = (
                        select(OrdenTrabajo.orden_id)
                        .where(
                            OrdenTrabajo.vehiculo_id == Vehiculo.vehiculo_id,
                            OrdenTrabajo.mecanico_actual_id == alcance.mecanico_usuario_id,
                        )
                        .exists()
                    )
                    alcances_vehiculo.append(orden_asignada)
                visible = visible.where(
                    or_(*alcances_vehiculo) if alcances_vehiculo else false()
                )

            return self.db.scalar(visible) is not None
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError(
                "No fue posible consultar el historial del vehículo"
            ) from exc

    def listar_por_vehiculo(
        self, alcance: AlcanceOrdenes, vehiculo_id: int, *, limit: int, offset: int,
    ) -> tuple[list[OrdenTrabajo], int]:
        try:
            consulta = select(OrdenTrabajo).where(
                OrdenTrabajo.vehiculo_id == vehiculo_id
            )
            filtro = _filtro_visibilidad(alcance)
            if filtro is not None:
                consulta = consulta.where(filtro)

            total = self.db.scalar(
                select(func.count()).select_from(consulta.order_by(None).subquery())
            ) or 0
            pagina = (
                consulta.order_by(
                    OrdenTrabajo.creado_en.desc(),
                    OrdenTrabajo.orden_id.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
            return list(self.db.scalars(pagina).unique().all()), total
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError(
                "No fue posible consultar el historial del vehículo"
            ) from exc

    def buscar(self, alcance: AlcanceOrdenes, orden_id: int) -> OrdenTrabajo | None:
        try:
            consulta = select(OrdenTrabajo).where(OrdenTrabajo.orden_id == orden_id)
            filtro = _filtro_visibilidad(alcance)
            if filtro is not None:
                consulta = consulta.where(filtro)
            return self.db.scalar(consulta)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError("No fue posible consultar la orden") from exc

    def listar_historial(
        self, orden_id: int, *, limite: int | None, desde: int,
    ) -> tuple[list[HistorialEstado], int]:
        try:
            base = select(HistorialEstado).where(HistorialEstado.orden_id == orden_id)
            total = self.db.scalar(
                select(func.count()).select_from(base.order_by(None).subquery())
            ) or 0
            consulta = base.order_by(
                # El orden por id desempata filas con la misma fecha_hora.
                HistorialEstado.fecha_hora,
                HistorialEstado.historial_id,
            )
            if limite is not None:
                consulta = consulta.limit(limite).offset(desde)
            return list(self.db.scalars(consulta).all()), int(total)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError(
                "No fue posible consultar el historial de la orden"
            ) from exc


def _filtro_visibilidad(
    alcance: AlcanceOrdenes,
) -> ColumnElement[bool] | None:
    """Construye la autorización por recurso específica del dominio órdenes."""

    if alcance.administrador:
        return None

    alcances = []
    if alcance.cliente_usuario_id is not None:
        alcances.append(
            OrdenTrabajo.vehiculo.has(
                Vehiculo.cliente.has(Cliente.usuario_id == alcance.cliente_usuario_id)
            )
        )
    if alcance.mecanico_usuario_id is not None:
        alcances.append(OrdenTrabajo.mecanico_actual_id == alcance.mecanico_usuario_id)

    return or_(*alcances) if alcances else false()
