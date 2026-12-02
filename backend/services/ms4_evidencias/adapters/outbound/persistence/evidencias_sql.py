"""Metadatos de las evidencias y consultas filtradas por visibilidad."""
import uuid
from collections.abc import Mapping
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.ms4_evidencias.adapters.outbound.persistence.models.evidencia import Evidencia
from services.ms4_evidencias.domain.entities.evidencia import EstadoEvidencia


class RegistroEvidenciasSQL:
    def __init__(self, db: Session):
        self.db = db
        self.confirmada: Evidencia | None = None

    def confirmar(self, campos: Mapping[str, object]) -> None:
        evidencia = Evidencia(**campos)
        try:
            self.db.add(evidencia)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.confirmada = evidencia


def listar_por_orden(
    db: Session,
    orden_id: int,
    *,
    vista_cliente: bool,
    incluir_eliminadas: bool = False,
    limite: int | None = None,
    desde: int = 0,
) -> tuple[list[Evidencia], int]:
    """Evidencias de una orden, filtradas según quien consulta.

    Cliente: solo `visible_cliente = true`, `estado = confirmada` y no eliminadas.
    Otros roles (mecánico): todas las no eliminadas.
    Admin (`incluir_eliminadas=True`): todas, incluidas las eliminadas
    (auditoría, matriz §4.5).
    Ordena por `creada_en` y devuelve la página pedida junto con el total.
    """
    consulta = select(Evidencia).where(Evidencia.orden_id == orden_id)
    if not incluir_eliminadas:
        consulta = consulta.where(Evidencia.eliminada_en.is_(None))
    if vista_cliente:
        consulta = consulta.where(
            Evidencia.visible_cliente.is_(True),
            Evidencia.estado == EstadoEvidencia.CONFIRMADA,
        )
    total = db.scalar(
        select(func.count()).select_from(consulta.order_by(None).subquery())
    ) or 0
    consulta = consulta.order_by(Evidencia.creada_en)
    if limite is not None:
        consulta = consulta.limit(limite).offset(desde)
    return list(db.scalars(consulta)), int(total)


def buscar_por_id(db: Session, evidencia_id: uuid.UUID) -> Evidencia | None:
    """Evidencia por su UUID, o `None` si no existe."""
    return db.get(Evidencia, evidencia_id)


def presupuesto_tiene_evidencia(db: Session, presupuesto_id: int) -> bool:
    """RF18: el presupuesto tiene al menos una evidencia confirmada y vigente.

    Las eliminadas lógicamente NO cuentan (regla del modelo).
    """
    existe = (
        select(Evidencia.evidencia_id)
        .where(
            Evidencia.presupuesto_id == presupuesto_id,
            Evidencia.estado == EstadoEvidencia.CONFIRMADA,
            Evidencia.eliminada_en.is_(None),
        )
        .limit(1)
    )
    return db.scalar(existe) is not None
