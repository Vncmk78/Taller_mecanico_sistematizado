import re
import uuid

from services.ms4_evidencias.domain.rules.validacion_archivos import normalizar_content_type


# Extensión de la clave según el content_type (1.4 y 2.5): la extensión sale del
# tipo de archivo, NUNCA del nombre que manda el usuario.
_EXT_POR_CONTENT_TYPE = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/heic": "heic",
    "image/heif": "heif",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/quicktime": "mov",
    "video/x-msvideo": "avi",
    "video/mpeg": "mpeg",
}

# Convención única de clave (checklist 2.5): ordenes/{orden_id positivo}/{evidencia_id hex 32}.{ext}.
PATRON_CLAVE_OBJETO = re.compile(r"^ordenes/[1-9][0-9]*/[0-9a-f]{32}\.[a-z0-9]{2,5}$")


def generar_clave_objeto(
    orden_id: int,
    content_type: str,
    evidencia_id: uuid.UUID | None = None,
) -> str:
    """Clave del objeto en MinIO: ordenes/{orden_id}/{evidencia_id}.{ext}.

    El identificador de 32 caracteres es el `evidencia_id` (hex) cuando se
    pasa; si no (compatibilidad con llamadas anteriores, pruebas y flujo C),
    se genera un `uuid4` nuevo. La extensión sale del content_type, no del
    nombre original (checklist 1.4 y 2.5).
    """
    if orden_id <= 0:
        raise ValueError("orden_id debe ser un entero positivo")
    ct = normalizar_content_type(content_type)
    # Tipos fuera del mapa quedan como .bin: nunca se copia el subtipo recibido
    # a la clave (un content_type como "image/../../x" no puede alterar la ruta).
    # La lista blanca de formatos (control 1.1) se aplica antes, en
    # PoliticaArchivos.validar_tipo; este mapa solo decide la extensión.
    extension = _EXT_POR_CONTENT_TYPE.get(ct, "bin")
    identificador = (evidencia_id or uuid.uuid4()).hex
    return f"ordenes/{orden_id}/{identificador}.{extension}"


def es_clave_valida(clave: str) -> bool:
    """True si la clave cumple la convención PATRON_CLAVE_OBJETO.

    Sirve para validar claves que llegan de afuera (búsqueda, limpieza de
    huérfanos en Semana 6) sin confiar en prefijos ni segmentos arbitrarios.
    """
    return PATRON_CLAVE_OBJETO.fullmatch(clave) is not None


def nombre_limpio(nombre: str) -> str:
    """Deja solo el nombre de archivo, sin rutas ni ``../`` (checklist 1.4).

    Es solo el nombre que se guarda como metadato para mostrar; la validación
    real del contenido (magic bytes) es del control 1.2 (Semana 6).
    """
    limpio = (nombre or "").replace("\\", "/").split("/")[-1].strip()
    if limpio in ("", ".", ".."):
        limpio = "archivo"
    return limpio[:255]
