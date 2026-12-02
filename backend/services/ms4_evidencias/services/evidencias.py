"""Lógica de dominio para recibir y consultar evidencias (flujo A).

Flujo A (fotos a través de MS4): el Gateway reenvía el archivo y sus metadatos;
MS4 lo sube a MinIO, guarda los metadatos en su PostgreSQL y compensa si algo
falla (no quedan archivos huérfanos ni filas sin archivo).

Las funciones NO reciben request, db.models, ni acumulan estado: reciben su
dependencia explícitamente (sesión, cliente S3, bucket) para poder ser testeadas
con SQLite y un FakeS3, y reutilizadas por los endpoints.
"""
from __future__ import annotations


from sqlalchemy.orm import Session

from services.ms4_evidencias.infrastructure.config import settings
from services.ms4_evidencias.infrastructure.politica_archivos import politica_desde_configuracion
from services.ms4_evidencias.domain.rules.clave_objeto import (
    generar_clave_objeto, es_clave_valida, nombre_limpio, PATRON_CLAVE_OBJETO,
)
from services.ms4_evidencias.adapters.outbound.persistence.models.evidencia import EstadoEvidencia, Evidencia
from services.ms4_evidencias.adapters.inbound.http.schemas.evidencia import DatosRecepcion
from services.ms4_evidencias.domain.rules.contexto import normalizar_request_id
from services.ms4_evidencias.adapters.outbound.integrations.almacenamiento_minio import ArchivosMinio
from services.ms4_evidencias.adapters.outbound.persistence.evidencias_sql import (
    RegistroEvidenciasSQL, buscar_por_id, listar_por_orden, presupuesto_tiene_evidencia,
)
from services.ms4_evidencias.application.use_cases.evidencias.registrar import GuardadoEvidenciaError, registrar_evidencia
from services.ms4_evidencias.domain.rules.validacion_archivos import (
    MENSAJE_ARCHIVO_ILEGIBLE,
    ArchivoDanadoError,
    ArchivoDemasiadoGrandeError,
    ArchivoIlegibleError,
    ContenidoNoCoincideError,
    EvidenciaInvalidaError,
    PoliticaArchivos,
    TipoArchivoNoPermitidoError,
    normalizar_content_type,
    tipo_desde_content_type,
    validar_contenido,
)

__all__ = [
    "ArchivoDanadoError",
    "ArchivoDemasiadoGrandeError",
    "ArchivoIlegibleError",
    "ContenidoNoCoincideError",
    "EvidenciaInvalidaError",
    "PoliticaArchivos",
    "TipoArchivoNoPermitidoError",
    "normalizar_content_type",
    "tipo_desde_content_type",
]


def recibir_evidencia(
    db: Session,
    s3: object,
    bucket: str,
    datos: DatosRecepcion,
    archivo,
    nombre_original: str,
    content_type: str,
    autor_usuario_id: int,
    request_id: str | None,
    *,
    politica: PoliticaArchivos | None = None,
) -> Evidencia:
    """Compone el flujo de recepción con la sesión y el bucket de la solicitud."""
    registro = RegistroEvidenciasSQL(db)
    registrar_evidencia(
        ArchivosMinio(s3, bucket), registro, archivo=archivo,
        orden_id=datos.orden_id, presupuesto_id=datos.presupuesto_id, contexto=datos.contexto,
        visible_cliente=datos.visible_cliente, nombre_original=nombre_original, content_type=content_type,
        autor_usuario_id=autor_usuario_id, request_id=request_id,
        politica=politica or politica_desde_configuracion(settings),
    )
    # La confirmación ya se completó. Un fallo de refresco no debe borrar el archivo.
    assert registro.confirmada is not None
    db.refresh(registro.confirmada)
    return registro.confirmada


def es_visible_para(
    evidencia: Evidencia, *, vista_cliente: bool, es_admin: bool
) -> bool:
    """Regla de visibilidad de detalle/descarga, espejo de `listar_por_orden`.

    - Administrador: ve todo, incluidas las eliminadas (auditoría).
    - Eliminada lógicamente: solo la ve el administrador.
    - Vista cliente: los tres filtros acumulativos (`visible_cliente = true`,
      `estado = confirmada`, `eliminada_en IS NULL`).
    - Resto (personal): todas las no eliminadas, cualquier estado.
    """
    if es_admin:
        return True
    if evidencia.eliminada_en is not None:
        return False
    if vista_cliente:
        return (
            evidencia.visible_cliente
            and evidencia.estado == EstadoEvidencia.CONFIRMADA
        )
    return True
