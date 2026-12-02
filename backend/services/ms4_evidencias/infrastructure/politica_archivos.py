from services.ms4_evidencias.domain.rules.validacion_archivos import PoliticaArchivos
from services.ms4_evidencias.infrastructure.config import Settings


def politica_desde_configuracion(config: Settings) -> PoliticaArchivos:
    return PoliticaArchivos(
        tipos_permitidos=frozenset(config.TIPOS_PERMITIDOS),
        max_bytes_foto=config.MAX_BYTES_FOTO,
        max_bytes_video=config.MAX_BYTES_VIDEO,
    )
