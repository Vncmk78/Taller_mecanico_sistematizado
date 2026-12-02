"""Cliente S3 y operaciones de almacenamiento para MS4.

El archivo de la evidencia vive en MinIO/S3; este módulo construye el cliente
con la configuración MS4_S3_* (settings) y provee las operaciones de subida,
cálculo de integridad y borrado. La firma es s3v4 y el direccionamiento es por
path (misma configuración que ya probó scripts/prueba_minio.py contra MinIO).
"""
from __future__ import annotations

from services.ms4_evidencias.domain.rules.huella_archivo import (
    calcular_sha256_y_tamano, TamanoMaximoExcedido, TAMANO_BLOQUE,
)
from collections.abc import Iterator
import unicodedata
import logging
import uuid
from urllib.parse import quote

import boto3
from services.ms4_evidencias.infrastructure.registro import registrar
from botocore.config import Config
from boto3.s3.transfer import TransferConfig

from services.ms4_evidencias.application.ports.conciliacion import ObjetoEnBucket
from services.ms4_evidencias.infrastructure.config import Settings

# Lectura del archivo en bloques de 1 MiB para no cargarlo entero en memoria.

# Multipart desde 8 MiB (decisión 3 del estudio de almacenamiento).
UPLOAD_TRANSFER = TransferConfig(multipart_threshold=8 * 1024 * 1024)


def _config_boto() -> Config:
    """Configuración boto3 compartida (firma v4, path-style, timeouts cortos)."""
    return Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
        connect_timeout=5,
        read_timeout=15,
        retries={"max_attempts": 1},
    )


def crear_cliente_s3(settings: Settings) -> object:
    """Cliente boto3 de S3 con el endpoint interno de MS4 (firma v4, path-style).

    Se usa para subir, borrar y verificar el bucket dentro de la red del
    servicio. Para firmar URLs de descarga, usar `crear_cliente_s3_publico`.
    """
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name=settings.S3_REGION,
        use_ssl=settings.S3_SECURE,
        config=_config_boto(),
    )


def crear_cliente_s3_publico(settings: Settings) -> object:
    """Cliente boto3 que firma URLs con el endpoint que ve el cliente.

    La firma SigV4 incluye el Host (X-Amz-SignedHeaders): una URL generada con
    el endpoint interno (por ejemplo http://minio:9000) no sirve fuera de esa
    red. Si `S3_PUBLIC_ENDPOINT` está definido se usa ese; si no, se cae en
    `S3_ENDPOINT` (válido en desarrollo local, donde ambos hosts coinciden).
    """
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_PUBLIC_ENDPOINT or settings.S3_ENDPOINT,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name=settings.S3_REGION,
        use_ssl=settings.S3_SECURE,
        config=_config_boto(),
    )


def verificar_bucket(cliente: object, bucket: str) -> bool:
    """Devuelve True si el bucket existe y responde al usuario de MS4.

    Nunca expone detalles del error ni del bucket: el healthcheck responde 503
    con un mensaje genérico cuando esto devuelve False.
    """
    try:
        cliente.head_bucket(Bucket=bucket)
    except Exception:  # noqa: BLE001  (cualquier fallo = almacenamiento caído)
        return False
    return True


def metadatos_objeto(
    evidencia_id: uuid.UUID,
    orden_id: int,
    sha256: str,
    autor_usuario_id: int,
) -> dict[str, str]:
    """Metadatos ASCII que viajan en `x-amz-meta-*` del objeto.

    Solo datos que ayudan a soportar/auditar sin abrir la BD: el id de la
    evidencia, la orden, el SHA-256 y el autor. NUNCA se incluye el nombre
    original, correo ni datos personales (S3 expone estos metadatos a quien
    tenga la clave); los datos íntegros solo viven en la BD (tabla Metadatos).
    """
    return {
        "evidencia-id": evidencia_id.hex,
        "orden-id": str(orden_id),
        "sha256": sha256,
        "autor-id": str(autor_usuario_id),
    }


def subir_objeto(
    cliente: object,
    bucket: str,
    clave: str,
    archivo,
    content_type: str,
    metadatos: dict[str, str] | None = None,
) -> None:
    """Sube el archivo a MinIO/S3 con multipart desde 8 MiB (decisión 3).

    Si `metadatos` se entrega, se guardan como `x-amz-meta-*` junto al objeto
    (atributo "Metadata" de ExtraArgs). Parámetro opcional al final para no
    romper llamadas existentes.
    """
    extra_args: dict = {"ContentType": content_type}
    if metadatos:
        extra_args["Metadata"] = dict(metadatos)
    cliente.upload_fileobj(
        archivo,
        bucket,
        clave,
        ExtraArgs=extra_args,
        Config=UPLOAD_TRANSFER,
    )


def eliminar_objeto(cliente: object, bucket: str, clave: str) -> None:
    """Borra el objeto; se usa para deshacer la subida si la base falla."""
    cliente.delete_object(Bucket=bucket, Key=clave)


def content_disposition_attachment(nombre: str) -> str:
    """Valor seguro de ``Content-Disposition`` para forzar la descarga.

    Devuelve las dos formas del RFC 6266/5987: ``filename=`` solo con ASCII
    (compatibilidad) y ``filename*=UTF-8''...`` percent-encoded (conserva
    tildes y ñ). Se neutralizan comillas, punto y coma y saltos de línea para
    no romper la cabecera, y solo se deja el nombre de archivo (sin rutas).
    Antes de quedarse solo con ASCII, se aplica ``NFKD`` para que tildes y
    eñes pasen a su forma descompuesta y la forma ``filename=`` quede como
    ``Fotografia_dano.jpg``; el ``filename*`` usa el nombre original.
    """
    base = (nombre or "").replace("\\", "/").split("/")[-1]
    base = "".join(caracter for caracter in base if caracter not in '\r\n";').strip()
    if base in ("", ".", ".."):
        base = "archivo"

    ascii_nombre = (
        unicodedata.normalize("NFKD", base)
        .encode("ascii", "ignore")
        .decode("ascii")
        .strip(" .")
    )
    if not ascii_nombre:
        ascii_nombre = "archivo"
    nombre_codificado = quote(base, safe="")
    return (
        f'attachment; filename="{ascii_nombre}"; '
        f"filename*=UTF-8''{nombre_codificado}"
    )


def generar_url_descarga(
    cliente: object,
    bucket: str,
    clave: str,
    *,
    content_type: str,
    nombre_descarga: str,
    expira_en: int,
) -> str:
    """URL GET prefirmada que fuerza el tipo validado y la descarga (3.3 y 3.4).

    ``ResponseContentType`` y ``ResponseContentDisposition`` viajan dentro de la
    firma: MinIO/S3 los aplica al servir el objeto, así el navegador no adivina
    el tipo ni renderiza el archivo. ``expira_en`` son segundos.
    """
    return cliente.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": clave,
            "ResponseContentType": content_type,
            "ResponseContentDisposition": content_disposition_attachment(nombre_descarga),
        },
        ExpiresIn=expira_en,
    )


class ArchivosMinio:
    def __init__(self, cliente: object, bucket: str):
        self.cliente = cliente
        self.bucket = bucket

    def subir(self, clave, archivo, tipo, evidencia_id, orden_id, sha256, autor_id):
        subir_objeto(self.cliente, self.bucket, clave, archivo, tipo,
                     metadatos=metadatos_objeto(evidencia_id, orden_id, sha256, autor_id))

    def eliminar(self, clave: str) -> None:
        eliminar_objeto(self.cliente, self.bucket, clave)

    def compensar_transferencia(self, clave: str, evidencia_id: uuid.UUID, orden_id: int) -> None:
        _compensar_subida_fallida(self.cliente, self.bucket, clave, evidencia_id, orden_id)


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


PREFIJO_EVIDENCIAS = "ordenes/"


class ObjetosConciliablesMinio:
    def __init__(self, cliente: object, bucket: str):
        self.cliente = cliente
        self.bucket = bucket

    def listar(self) -> Iterator[ObjetoEnBucket]:
        argumentos = {"Bucket": self.bucket, "Prefix": PREFIJO_EVIDENCIAS}
        while True:
            pagina = self.cliente.list_objects_v2(**argumentos)
            for objeto in pagina.get("Contents", []):
                yield ObjetoEnBucket(objeto["Key"], objeto["LastModified"])
            if not pagina.get("IsTruncated"):
                return
            argumentos["ContinuationToken"] = pagina["NextContinuationToken"]

    def eliminar(self, clave: str) -> None:
        eliminar_objeto(self.cliente, self.bucket, clave)
