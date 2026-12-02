"""Audita la decisión de capacidad al asignar un mecánico."""

from services.ms2_taller.application.ports.configuracion_taller import CapacidadAsignacion, EvaluacionAsignacion
from services.ms2_taller.domain.rules.capacidad_mecanico import (
    CapacidadMecanicoExcedidaError, CapacidadMecanicoNoConfiguradaError, evaluar_capacidad,
)


def validar(
    capacidad: CapacidadAsignacion, *, orden_id: int, mecanico_anterior_id: int | None,
    mecanico_id: int, administrador_id: int,
) -> None:
    maximo = capacidad.bloquear_limite()
    ordenes_activas = capacidad.contar_activas(mecanico_id)

    def registrar(aceptada: bool, resultado: str) -> None:
        capacidad.registrar(EvaluacionAsignacion(
            orden_id, mecanico_anterior_id, mecanico_id, administrador_id,
            ordenes_activas, maximo, aceptada, resultado,
        ))

    try:
        evaluar_capacidad(ordenes_activas, maximo)
    except CapacidadMecanicoNoConfiguradaError:
        registrar(False, "capacidad_no_configurada")
        raise
    except CapacidadMecanicoExcedidaError:
        registrar(False, "capacidad_excedida")
        raise
    registrar(True, "capacidad_disponible")
