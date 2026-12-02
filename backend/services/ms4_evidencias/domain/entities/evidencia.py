"""Catálogos de contexto, estado y formato de las evidencias."""
from enum import StrEnum


class ContextoEvidencia(StrEnum):
    """En qué etapa de la orden se adjuntó la evidencia (MER: contexto)."""

    DIAGNOSTICO = "diagnostico"
    PRESUPUESTO = "presupuesto"
    REPARACION = "reparacion"
    RESULTADO_FINAL = "resultado_final"


class TipoArchivo(StrEnum):
    """Clasificación de la evidencia (MER: tipo_archivo)."""

    FOTO = "foto"
    VIDEO = "video"


class EstadoEvidencia(StrEnum):
    """Ciclo de vida de la evidencia (flujo C, estudio de almacenamiento).

    pendiente → confirmada → eliminación lógica
    pendiente → anulada
    """

    PENDIENTE = "pendiente"
    CONFIRMADA = "confirmada"
    ANULADA = "anulada"


# Formatos cuya firma (magic bytes) MS4 sabe reconocer. La lista blanca
# configurable (TIPOS_PERMITIDOS) solo puede usar valores de aquí: habilitar un
# tipo que el servicio no sabe verificar abriría la puerta a archivos
# disfrazados (checklist 1.1 y 1.2).
FORMATOS_SOPORTADOS: frozenset[str] = frozenset(
    {"image/jpeg", "image/png", "image/webp", "video/mp4", "video/quicktime"}
)
