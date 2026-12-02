"""Compone la conciliación de evidencias para el comando de mantenimiento."""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from services.ms4_evidencias.adapters.outbound.integrations.almacenamiento_minio import (
    PREFIJO_EVIDENCIAS,
    ObjetosConciliablesMinio,
)
from services.ms4_evidencias.adapters.outbound.persistence.conciliacion_sql import MetadatosConciliablesSQL
from services.ms4_evidencias.application.use_cases.evidencias.conciliar import (
    ANTIGUEDAD_MINIMA_POR_DEFECTO,
    ResultadoConciliacion,
    conciliar as conciliar_evidencias,
)

__all__ = ["ANTIGUEDAD_MINIMA_POR_DEFECTO", "PREFIJO_EVIDENCIAS", "ResultadoConciliacion", "conciliar"]


def conciliar(
    db: Session,
    s3: object,
    bucket: str,
    *,
    antiguedad_minima: timedelta = ANTIGUEDAD_MINIMA_POR_DEFECTO,
    eliminar: bool = False,
    ahora: datetime | None = None,
) -> ResultadoConciliacion:
    return conciliar_evidencias(
        MetadatosConciliablesSQL(db),
        ObjetosConciliablesMinio(s3, bucket),
        antiguedad_minima=antiguedad_minima,
        eliminar=eliminar,
        ahora=ahora,
    )
