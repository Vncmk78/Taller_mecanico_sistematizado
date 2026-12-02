"""Reglas de observaciones compartidas por las transiciones de una orden."""
from services.ms2_taller.domain.estados_orden import CANCELADO


class OrdenObservacionInvalidaError(Exception):
    """La observación está vacía o falta el motivo de una cancelación."""


def normalizar_observacion(estado_nuevo: int, observacion: str | None) -> str | None:
    if observacion is not None:
        observacion = observacion.strip()
        if not observacion:
            raise OrdenObservacionInvalidaError(
                "La observación no puede estar vacía ni contener solo espacios"
            )
    if estado_nuevo == CANCELADO and observacion is None:
        raise OrdenObservacionInvalidaError(
            "Toda transición a Cancelado requiere una observación o motivo no vacío"
        )
    return observacion
