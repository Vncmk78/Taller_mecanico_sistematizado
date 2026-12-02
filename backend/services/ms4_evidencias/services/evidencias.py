"""Lógica de dominio para recibir y consultar evidencias (flujo A).

Flujo A (fotos a través de MS4): el Gateway reenvía el archivo y sus metadatos;
MS4 lo sube a MinIO, guarda los metadatos en su PostgreSQL y compensa si algo
falla (no quedan archivos huérfanos ni filas sin archivo).

Las funciones NO reciben request, db.models, ni acumulan estado: reciben su
dependencia explícitamente (sesión, cliente S3, bucket) para poder ser testeadas
con SQLite y un FakeS3, y reutilizadas por los endpoints.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.ms4_evidencias.infrastructure.config import settings
from services.ms4_evidencias.infrastructure.politica_archivos import politica_desde_configuracion
from services.ms4_evidencias.application.use_cases.evidencias.preparar_archivo import preparar_archivo
from services.ms4_evidencias.domain.rules.clave_objeto import (
    generar_clave_objeto, es_clave_valida, nombre_limpio, PATRON_CLAVE_OBJETO,
)
from services.ms4_evidencias.adapters.outbound.persistence.models.evidencia import EstadoEvidencia, Evidencia
from services.ms4_evidencias.adapters.inbound.http.schemas.evidencia import DatosRecepcion
from services.ms4_evidencias.adapters.outbound.integrations.almacenamiento_minio import (
    TamanoMaximoExcedido,
    calcular_sha256_y_tamano,
    eliminar_objeto,
    metadatos_objeto,
    subir_objeto,
)
from services.ms4_evidencias.domain.rules.contexto import normalizar_request_id
from services.ms4_evidencias.infrastructure.registro import registrar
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


class GuardadoEvidenciaError(Exception):
    """La base falló al guardar la evidencia después de subir el archivo (503).

    La subida ya se compensó (rollback + borrado del objeto). Si el borrado
    también falló, `clave_huerfana` trae la clave del objeto que quedó en el
    almacenamiento sin fila que lo respalde, para registrarlo y limpiarlo
    después; si la compensación funcionó, vale None. La causa original va
    encadenada (`__cause__`) y nunca se expone al cliente.
    """

    def __init__(
        self,
        clave_huerfana: str | None = None,
        evidencia_id: uuid.UUID | None = None,
    ) -> None:
        super().__init__("No se pudo guardar la evidencia")
        self.clave_huerfana = clave_huerfana
        self.evidencia_id = evidencia_id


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
    """Flujo A completo: valida, sube a MinIO y guarda los metadatos.

    Orden (para no dejar residuos):
    1. valida el content_type contra la lista blanca (1.1, → 415) y calcula el
       SHA-256 + tamaño en bloques de 1 MiB, cortando la lectura si supera el
       máximo de su tipo (1.3, → 413); un archivo de 0 bytes se rechaza (422);
       luego valida el contenido por su firma (1.2, → 415) y su estructura
       (1.6, → 422). El content_type que se guarda es el detectado, no el
       declarado. Todo esto ocurre ANTES de subir nada a MinIO;
    2. genera el evidencia_id y, a partir de él, la clave del objeto
       (filas y objetos comparten el mismo UUID: trazabilidad y, en Semana 6,
       limpieza de huérfanos por prefijo);
    3. sube el archivo a MinIO con los metadatos en x-amz-meta-* — si falla,
       NO se crea ninguna fila, se intenta borrar la clave (la transferencia
       pudo completarse en MinIO aunque la respuesta se perdiera, Semana 10)
       y se propaga la excepción original;
    4. inserta la fila con estado `confirmada`, `confirmada_en` y `sha256` y hace
       commit;
    5. compensación: si la base falla, rollback y borra el objeto recién subido;
       se lanza `GuardadoEvidenciaError` (503) con la clave si el borrado
       también falló.

    Si el archivo recibido no se puede leer (OSError o archivo cerrado), se
    lanza `ArchivoIlegibleError` (400) antes de subir nada.
    """
    politica = politica or politica_desde_configuracion(settings)
    content_type, tipo, sha256, tamano = preparar_archivo(archivo, content_type, politica)

    evidencia_id = uuid.uuid4()
    clave = generar_clave_objeto(
        datos.orden_id, content_type, evidencia_id=evidencia_id
    )

    try:
        subir_objeto(
            s3,
            bucket,
            clave,
            archivo,
            content_type,
            metadatos=metadatos_objeto(
                evidencia_id,
                datos.orden_id,
                sha256,
                autor_usuario_id,
            ),
        )
    except Exception:
        _compensar_subida_fallida(s3, bucket, clave, evidencia_id, datos.orden_id)
        raise

    campos: dict = {
        "evidencia_id": evidencia_id,
        "orden_id": datos.orden_id,
        "presupuesto_id": datos.presupuesto_id,
        "autor_usuario_id": autor_usuario_id,
        "contexto": datos.contexto,
        "tipo_archivo": tipo,
        "estado": EstadoEvidencia.CONFIRMADA,
        "clave_objeto": clave,
        "nombre_original": nombre_limpio(nombre_original),
        "content_type": content_type,
        "tamano_bytes": tamano,
        "sha256": sha256,
        "request_id": normalizar_request_id(request_id),
        "confirmada_en": datetime.now(timezone.utc),
    }
    # visible_cliente: si no viene, rige el default por contexto del modelo.
    if datos.visible_cliente is not None:
        campos["visible_cliente"] = datos.visible_cliente

    evidencia = Evidencia(**campos)
    try:
        db.add(evidencia)
        db.commit()
    except Exception as exc:
        db.rollback()
        # Compensación: no dejar un archivo huérfano si la base falló.
        clave_huerfana: str | None = None
        try:
            eliminar_objeto(s3, bucket, clave)
        except Exception:  # noqa: BLE001  (la base ya falló; borrado best-effort)
            clave_huerfana = clave
        raise GuardadoEvidenciaError(clave_huerfana, evidencia_id) from exc
    db.refresh(evidencia)
    return evidencia


def _compensar_subida_fallida(
    s3: object, bucket: str, clave: str, evidencia_id: uuid.UUID, orden_id: int
) -> None:
    """Borra la clave tras una transferencia fallida (Semana 10, SCRUM-584).

    Una subida puede fallar **después** de que MinIO guardó el objeto: se corta
    la conexión o vence el timeout de lectura esperando la confirmación del
    `PutObject`/`CompleteMultipartUpload`. Sin fila en la base ese objeto sería
    un huérfano. Borrar una clave inexistente no falla en S3, así que el borrado
    es seguro siempre. Si el borrado también falla, se registra
    `pendiente_limpieza=true` (sin la clave: checklist 5.5) para que la
    conciliación (`scripts/limpiar_huerfanos_ms4.py`) lo recoja.

    Nunca lanza: el error que se informa al cliente es el de la subida.
    """
    try:
        eliminar_objeto(s3, bucket, clave)
    except Exception as exc:  # noqa: BLE001  (best-effort; la subida ya falló)
        registrar(
            "compensacion_fallida",
            logging.ERROR,
            motivo="subida_interrumpida",
            servicio="s3",
            error=type(exc).__name__,
            evidencia_id=evidencia_id,
            orden_id=orden_id,
            pendiente_limpieza=True,
        )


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
