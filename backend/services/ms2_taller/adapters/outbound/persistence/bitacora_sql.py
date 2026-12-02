"""Consultas paginadas de bitácora y persistencia atómica de sus entradas."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from services.ms2_taller.adapters.outbound.persistence.models.bitacora_orden import BitacoraOrden, BitacoraRepuesto
from services.ms2_taller.application.use_cases.ordenes.errores import PersistenciaOrdenError
from shared.domain.identidad import PrincipalAutenticado


class BitacoraSQL:
    def __init__(self, db: Session, consultar_orden):
        self.db = db
        self.consultar_orden = consultar_orden

    def consultar_orden_visible(self, orden_id: int, principal: PrincipalAutenticado) -> int | None:
        return self.consultar_orden(self.db, principal, orden_id).mecanico_actual_id

    def listar(self, orden_id: int, limite: int | None, desde: int) -> tuple[list[BitacoraOrden], int]:
        try:
            base = select(BitacoraOrden).where(BitacoraOrden.orden_id == orden_id)
            total = self.db.scalar(
                select(func.count()).select_from(base.order_by(None).subquery())
            ) or 0
            consulta = base.order_by(
                # El id desempata filas creadas en el mismo instante.
                BitacoraOrden.creado_en,
                BitacoraOrden.bitacora_id,
            )
            if limite is not None:
                consulta = consulta.limit(limite).offset(desde)
            return list(self.db.scalars(consulta).all()), int(total)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError(
                "No fue posible consultar la bitácora de la orden"
            ) from exc


    def registrar(
        self, orden_id: int, autor_id: int, tipo: str, descripcion: str, repuestos: Sequence[tuple[str, int]],
    ) -> BitacoraOrden:
        try:
            entrada = BitacoraOrden(
                orden_id=orden_id, autor_usuario_id=autor_id, tipo=tipo, descripcion=descripcion,
                repuestos=[BitacoraRepuesto(nombre=nombre, cantidad=cantidad) for nombre, cantidad in repuestos],
            )
            self.db.add(entrada)
            self.db.flush()
            self.db.commit()
            return entrada
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise PersistenciaOrdenError("No fue posible registrar la entrada de la bitácora") from exc
