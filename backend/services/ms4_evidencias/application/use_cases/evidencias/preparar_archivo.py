"""Comprueba el archivo completo antes de iniciar la transferencia al almacenamiento."""
from typing import BinaryIO

from services.ms4_evidencias.domain.entities.evidencia import TipoArchivo
from services.ms4_evidencias.domain.rules.huella_archivo import TamanoMaximoExcedido, calcular_sha256_y_tamano
from services.ms4_evidencias.domain.rules.validacion_archivos import (
    ArchivoIlegibleError, EvidenciaInvalidaError, MENSAJE_ARCHIVO_ILEGIBLE,
    PoliticaArchivos, validar_contenido,
)


def preparar_archivo(
    archivo: BinaryIO, content_type: str, politica: PoliticaArchivos,
) -> tuple[str, TipoArchivo, str, int]:
    content_type, tipo = politica.validar_tipo(content_type)

    try:
        sha256, tamano = calcular_sha256_y_tamano(
            archivo, maximo=politica.limite_para(tipo)
        )
    except TamanoMaximoExcedido as exc:
        raise politica.error_tamano(tipo) from exc
    except (OSError, ValueError) as exc:
        raise ArchivoIlegibleError(MENSAJE_ARCHIVO_ILEGIBLE) from exc
    if tamano == 0:
        raise EvidenciaInvalidaError("El archivo no puede estar vacío")
    try:
        content_type = validar_contenido(archivo, content_type, tamano, politica)
    except EvidenciaInvalidaError:
        raise
    except (OSError, ValueError) as exc:
        raise ArchivoIlegibleError(MENSAJE_ARCHIVO_ILEGIBLE) from exc
    return content_type, tipo, sha256, tamano
