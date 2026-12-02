"""Consulta por lotes las filas que respaldan los objetos de evidencias."""

from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from services.ms4_evidencias.adapters.outbound.persistence.models.evidencia import EstadoEvidencia, Evidencia
from services.ms4_evidencias.application.ports.conciliacion import FilaConfirmada

_TAMANO_LOTE = 500


class MetadatosConciliablesSQL:
    def __init__(self, db: Session):
        self.db = db

    def claves_con_fila(self, claves: list[str]) -> set[str]:
        encontradas: set[str] = set()
        for inicio in range(0, len(claves), _TAMANO_LOTE):
            lote = claves[inicio : inicio + _TAMANO_LOTE]
            encontradas.update(self.db.scalars(
                select(Evidencia.clave_objeto).where(Evidencia.clave_objeto.in_(lote))
            ))
        return encontradas

    def filas_confirmadas(self) -> Iterator[FilaConfirmada]:
        filas = self.db.execute(
            select(Evidencia.evidencia_id, Evidencia.clave_objeto, Evidencia.creada_en).where(
                Evidencia.estado == EstadoEvidencia.CONFIRMADA,
                Evidencia.eliminada_en.is_(None),
            )
        )
        for evidencia_id, clave, creada_en in filas:
            yield FilaConfirmada(evidencia_id, clave, creada_en)
